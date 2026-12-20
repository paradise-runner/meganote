import json
import logging
import os
from dataclasses import dataclass
from typing import Sequence

from meganote.config import Settings
from meganote.llm_utils import extract_text_from_image
from meganote.utilities import clean_text, similarity_percent

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EvalCase:
    name: str
    images: tuple[str, ...]
    expected: str


@dataclass(frozen=True)
class ModelEvalResult:
    model_id: str
    case_name: str
    cer: float
    wer: float
    similarity: float
    passed: bool
    expected: str
    actual: str


def _levenshtein(a: Sequence[str], b: Sequence[str]) -> int:
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, a_item in enumerate(a, start=1):
        current = [i]
        for j, b_item in enumerate(b, start=1):
            insert_cost = current[j - 1] + 1
            delete_cost = previous[j] + 1
            replace_cost = previous[j - 1] + (0 if a_item == b_item else 1)
            current.append(min(insert_cost, delete_cost, replace_cost))
        previous = current
    return previous[-1]


def character_error_rate(expected: str, actual: str) -> float:
    if not expected:
        return 0.0 if not actual else 1.0
    return _levenshtein(list(expected), list(actual)) / len(expected)


def word_error_rate(expected: str, actual: str) -> float:
    expected_words = expected.split()
    actual_words = actual.split()
    if not expected_words:
        return 0.0 if not actual_words else 1.0
    return _levenshtein(expected_words, actual_words) / len(expected_words)


def safe_model_dir(golden_dir: str, model_id: str) -> str:
    safe_id = model_id.replace("/", "__")
    return os.path.join(golden_dir, "baselines", safe_id)


def load_golden_cases(golden_dir: str) -> list[EvalCase]:
    manifest_path = os.path.join(golden_dir, "cases.json")
    with open(manifest_path, "r", encoding="utf-8") as file:
        document = json.load(file)
    entries = document.get("cases", []) if isinstance(document, dict) else []
    cases: list[EvalCase] = []
    for entry in entries:
        name = entry["name"]
        images = tuple(os.path.join(golden_dir, img) for img in entry["images"])
        for image in images:
            if not os.path.exists(image):
                raise FileNotFoundError(f"Golden image not found: {image}")
        expected_path = os.path.join(golden_dir, entry["expected"])
        with open(expected_path, "r", encoding="utf-8") as file:
            expected = file.read()
        cases.append(EvalCase(name=name, images=images, expected=expected))
    return cases


def load_baseline_output(golden_dir: str, model_id: str, case_name: str) -> str:
    path = os.path.join(safe_model_dir(golden_dir, model_id), f"{case_name}.txt")
    with open(path, "r", encoding="utf-8") as file:
        return file.read()


def save_output(path: str, text: str) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    temp_path = path + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as file:
        file.write(text)
    os.replace(temp_path, path)


def score_case(
    settings: Settings,
    model_id: str,
    case: EvalCase,
    actual_raw: str,
) -> ModelEvalResult:
    expected = clean_text(case.expected)
    actual = clean_text(actual_raw)
    cer = character_error_rate(expected, actual)
    wer = word_error_rate(expected, actual)
    return ModelEvalResult(
        model_id=model_id,
        case_name=case.name,
        cer=cer,
        wer=wer,
        similarity=similarity_percent(expected, actual),
        passed=cer <= settings.max_cer and wer <= settings.max_wer,
        expected=expected,
        actual=actual,
    )


def run_eval(
    settings: Settings,
    model_ids: Sequence[str],
    offline: bool = False,
    save_baseline: bool = False,
) -> list[ModelEvalResult]:
    """Score models on the golden dataset, live or from committed baseline outputs."""
    cases = load_golden_cases(settings.golden_dir)
    results: list[ModelEvalResult] = []
    for model_id in model_ids:
        safe_id = model_id.replace("/", "__")
        for case in cases:
            if offline:
                actual_raw = load_baseline_output(
                    settings.golden_dir, model_id, case.name
                )
            else:
                outputs = [
                    extract_text_from_image(model_id, image_path)
                    for image_path in case.images
                ]
                actual_raw = "\n".join(outputs)
                output_path = os.path.join(
                    settings.eval_folder, safe_id, f"{case.name}.txt"
                )
                save_output(output_path, actual_raw)
                if save_baseline:
                    baseline_path = os.path.join(
                        safe_model_dir(settings.golden_dir, model_id),
                        f"{case.name}.txt",
                    )
                    save_output(baseline_path, actual_raw)
            results.append(score_case(settings, model_id, case, actual_raw))
    return results
