import concurrent.futures
import logging
import os
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Sequence

from llm.models import Model

from meganote.config import (
    EXTRACTION_PROMPT,
    Settings,
    estimate_cost,
)
from meganote.errors import MeganoteError
from meganote.llm_utils import (
    LLMResult,
    ProviderRateLimiter,
    extract_text_with_usage,
    get_llm_model,
    model_rate_limit_delay,
)
from meganote.state import Manifest, load_manifest, sha256_file
from meganote.utilities import (
    clean_text,
    filter_out_unsynced_files,
    normalize_file_name,
    relative_match_key,
)

logger = logging.getLogger(__name__)


@dataclass
class ExtractionStats:
    notes: int = 0
    pages: int = 0
    extracted: int = 0
    skipped: int = 0
    failed: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Optional[float] = 0.0


@dataclass(frozen=True)
class ExtractionFailure:
    image: str
    error: str


@dataclass
class ExtractionResult:
    written: list[str] = field(default_factory=list)
    failures: list[ExtractionFailure] = field(default_factory=list)
    stats: ExtractionStats = field(default_factory=ExtractionStats)


@dataclass(frozen=True)
class _ExtractionTask:
    image_path: str
    output_file: str
    cache_key: str
    image_hash: str
    rel_dir: str


@dataclass
class _TaskOutcome:
    task: _ExtractionTask
    text: str = ""
    llm_result: Optional[LLMResult] = None
    error: str = ""


def _atomic_write_text(path: str, content: str) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    temp_path = path + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as file:
        file.write(content)
    os.replace(temp_path, path)


def _run_task(
    model: Model,
    task: _ExtractionTask,
    limiter: ProviderRateLimiter,
    provider_key: str,
    interval: float,
    stop_event: threading.Event,
) -> _TaskOutcome:
    if stop_event.is_set():
        return _TaskOutcome(task=task, error="stopped before call")
    limiter.wait(provider_key, interval)
    if stop_event.is_set():
        return _TaskOutcome(task=task, error="stopped before call")
    try:
        llm_result = extract_text_with_usage(
            model, task.image_path, prompt=EXTRACTION_PROMPT
        )
        text = clean_text(llm_result.text, newline_replacement=False)
        _atomic_write_text(task.output_file, text)
        return _TaskOutcome(task=task, text=text, llm_result=llm_result)
    except Exception as e:
        logger.exception("Extraction failed for %s", task.image_path)
        return _TaskOutcome(task=task, error=str(e))


def _record_success(
    outcome: _TaskOutcome,
    settings: Settings,
    manifest: Manifest,
    stats: ExtractionStats,
    written: list[str],
) -> None:
    task = outcome.task
    stats.extracted += 1
    written.append(task.output_file)
    llm_result = outcome.llm_result
    if llm_result is not None:
        stats.input_tokens += llm_result.input_tokens
        stats.output_tokens += llm_result.output_tokens
        cost = estimate_cost(
            settings.image_llm_model,
            llm_result.input_tokens,
            llm_result.output_tokens,
        )
        if cost is None:
            stats.cost_usd = None
        elif stats.cost_usd is not None:
            stats.cost_usd += cost
    manifest.extractions[task.cache_key] = {
        "image_hash": task.image_hash,
        "model": settings.image_llm_model,
        "prompt": EXTRACTION_PROMPT,
        "output": os.path.relpath(task.output_file, settings.notes_folder).replace(
            os.sep, "/"
        ),
        "extracted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def extract_text_from_images(
    settings: Settings,
    synced_files: Optional[Sequence[str]] = None,
) -> ExtractionResult:
    """Extract text from images into the notes folder with caching and concurrency."""
    manifest = load_manifest(settings)
    files = filter_out_unsynced_files(
        folder=settings.images_folder,
        synced_files=synced_files,
        synced_root=settings.data_folder,
    )

    os.makedirs(settings.notes_folder, exist_ok=True)

    note_dirs_by_key: dict[str, str] = {}
    note_dirs_by_name: dict[str, list[str]] = {}
    if os.path.isdir(settings.data_folder):
        for root, _, data_files in os.walk(settings.data_folder):
            data_rel_dir = os.path.relpath(root, settings.data_folder)
            for data_file in data_files:
                data_path = os.path.join(root, data_file)
                key = relative_match_key(data_path, settings.data_folder)
                note_dirs_by_key.setdefault(key, data_rel_dir)
                note_dirs_by_name.setdefault(normalize_file_name(data_file), []).append(
                    data_rel_dir
                )

    result = ExtractionResult()
    if not files:
        manifest.save()
        return result

    tasks: list[_ExtractionTask] = []
    note_keys: set[str] = set()
    for file in files:
        file_name = os.path.basename(file)
        key = relative_match_key(file, settings.images_folder)
        rel_dir = note_dirs_by_key.get(key)
        if rel_dir is None:
            candidates = note_dirs_by_name.get(normalize_file_name(file_name), [])
            if len(candidates) != 1:
                raise FileNotFoundError(
                    f"File {file_name} has no unique matching note "
                    f"in {settings.data_folder} folder."
                )
            rel_dir = candidates[0]

        output_file = os.path.join(
            settings.notes_folder, rel_dir, f"{os.path.splitext(file_name)[0]}.txt"
        )
        cache_key = os.path.relpath(file, settings.images_folder).replace(os.sep, "/")
        image_hash = sha256_file(file)
        existing = manifest.extractions.get(cache_key)

        note_keys.add(normalize_file_name(file_name))
        result.stats.pages += 1

        cache_hit = (
            not settings.force
            and existing is not None
            and existing.get("image_hash") == image_hash
            and existing.get("model") == settings.image_llm_model
            and existing.get("prompt") == EXTRACTION_PROMPT
            and os.path.exists(output_file)
        )
        if cache_hit:
            result.stats.skipped += 1
            logger.info("Skipping unchanged extraction: %s", output_file)
            continue

        if settings.dry_run:
            logger.info("Dry run: would extract %s -> %s", file, output_file)
            continue

        tasks.append(
            _ExtractionTask(
                image_path=file,
                output_file=output_file,
                cache_key=cache_key,
                image_hash=image_hash,
                rel_dir=rel_dir,
            )
        )

    result.stats.notes = len(note_keys)
    if not tasks:
        manifest.save()
        return result

    if (
        settings.max_cost is not None
        and estimate_cost(settings.image_llm_model, 1, 0) is None
    ):
        raise MeganoteError(
            f"--max-cost requires known pricing for model '{settings.image_llm_model}'"
        )

    model = get_llm_model(settings.image_llm_model)
    delay = model_rate_limit_delay(model)
    limiter = ProviderRateLimiter()
    provider_key = type(model).__name__
    stop_event = threading.Event()

    def handle(outcome: _TaskOutcome) -> bool:
        if outcome.error:
            result.stats.failed += 1
            result.failures.append(
                ExtractionFailure(image=outcome.task.image_path, error=outcome.error)
            )
            return False
        _record_success(outcome, settings, manifest, result.stats, result.written)
        if (
            settings.max_cost is not None
            and result.stats.cost_usd is not None
            and result.stats.cost_usd >= settings.max_cost
        ):
            result.failures.append(
                ExtractionFailure(
                    image=outcome.task.image_path,
                    error=(
                        f"cost limit reached: ${result.stats.cost_usd:.4f} "
                        f">= ${settings.max_cost:.4f}"
                    ),
                )
            )
            return True
        return False

    if settings.max_cost is not None:
        stopped = False
        for task in tasks:
            if stopped:
                result.stats.failed += 1
                result.failures.append(
                    ExtractionFailure(
                        image=task.image_path,
                        error="skipped after cost limit was reached",
                    )
                )
                continue
            outcome = _run_task(model, task, limiter, provider_key, delay, stop_event)
            stopped = handle(outcome)
            if stopped:
                stop_event.set()
    else:
        workers = max(1, min(settings.max_workers, len(tasks)))
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(
                    _run_task, model, task, limiter, provider_key, delay, stop_event
                )
                for task in tasks
            ]
            for future in concurrent.futures.as_completed(futures):
                handle(future.result())

    manifest.save()
    return result
