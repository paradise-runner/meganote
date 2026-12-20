import logging
import os
import time
from dataclasses import dataclass
from typing import Optional, Sequence

from src.config import Settings
from src.llm_utils import (
    extract_text_from_image,
    get_llm_model,
    model_rate_limit_delay,
)
from src.supernote import refresh_local_from_supernote
from src.utilities import (
    clean_text,
    filter_out_unsynced_files,
    normalize_file_name,
    relative_match_key,
    similarity_percent,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ModelEvalResult:
    model_id: str
    passed: bool
    similarity: float
    expected: str
    actual: str


def round_robbin_image_eval_llms(
    image_eval_llms: Sequence[str],
    settings: Settings,
    test_image: Optional[str] = None,
) -> None:
    """Run the test image through each model and save cleaned output."""
    if test_image is None:
        files = sorted(
            f for f in os.listdir(settings.test_images_folder) if f.endswith(".png")
        )
        if not files:
            raise FileNotFoundError(
                f"No PNG files found in {settings.test_images_folder}"
            )
        test_image = os.path.join(settings.test_images_folder, files[0])

    for model_id in image_eval_llms:
        logger.info("Extracting text from %s using %s", test_image, model_id)
        text = extract_text_from_image(
            model_id=model_id,
            image_path=test_image,
        )
        output_file = os.path.join(settings.eval_folder, f"{model_id}.txt")
        os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)
        with open(output_file, "w") as file:
            file.write(clean_text(text))


def validate_llm_image_eval(
    image_eval_llms: Sequence[str],
    test_text_file: str = "test_text_file.txt",
    eval_folder: str = "llm_roundtable",
) -> list[ModelEvalResult]:
    """Compare each model's saved output against the expected text."""
    with open(test_text_file, "r") as file:
        expected = clean_text(file.read())

    results: list[ModelEvalResult] = []
    for model_id in image_eval_llms:
        output_file = os.path.join(eval_folder, f"{model_id}.txt")
        if not os.path.exists(output_file):
            raise FileNotFoundError(
                f"Missing evaluation output for {model_id}: {output_file}. "
                "Run with fresh_llm_data_fetch=True to regenerate it."
            )
        with open(output_file, "r") as file:
            actual = clean_text(file.read())
        passed = actual == expected
        results.append(
            ModelEvalResult(
                model_id=model_id,
                passed=passed,
                similarity=similarity_percent(expected, actual),
                expected=expected,
                actual=actual,
            )
        )
    return results


def test_llm_image_eval(
    settings: Settings,
    image_eval_llms: Optional[Sequence[str]] = None,
    fresh_sn_data_fetch: bool = False,
    fresh_llm_data_fetch: bool = True,
    test_image: Optional[str] = None,
) -> list[ModelEvalResult]:
    """Run the image extraction evaluation and return the results."""
    if fresh_sn_data_fetch:
        refresh_local_from_supernote(settings)

    models = list(image_eval_llms or [settings.image_llm_model])

    if fresh_llm_data_fetch:
        round_robbin_image_eval_llms(models, settings, test_image=test_image)

    return validate_llm_image_eval(
        models,
        test_text_file=settings.test_text_file,
        eval_folder=settings.eval_folder,
    )


def extract_text_from_images(
    settings: Settings,
    synced_files: Optional[Sequence[str]] = None,
) -> list[str]:
    """Extract text from images into the notes folder, returning written paths."""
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

    model = get_llm_model(settings.image_llm_model)
    delay = model_rate_limit_delay(model)
    written: list[str] = []

    for file in files:
        file_name = os.path.basename(file)
        logger.info(
            "Extracting text from %s using %s", file_name, settings.image_llm_model
        )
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
            settings.notes_folder, rel_dir, f"{file_name[:-4]}.txt"
        )
        os.makedirs(os.path.dirname(output_file), exist_ok=True)

        if delay:
            time.sleep(delay)

        response = extract_text_from_image(
            model_id=settings.image_llm_model,
            image_path=file,
        )
        text = clean_text(response, newline_replacement=False)
        with open(output_file, "w") as output:
            output.write(text)
        written.append(output_file)

    return written
