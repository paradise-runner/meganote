import json
from pathlib import Path
from typing import Any

import pytest

from meganote import eval as eval_module
from meganote.config import Settings
from meganote.eval import (
    character_error_rate,
    load_golden_cases,
    run_eval,
    word_error_rate,
)


def test_character_and_word_error_rates() -> None:
    assert character_error_rate("abc", "abc") == 0.0
    assert character_error_rate("abc", "abd") == pytest.approx(1 / 3)
    assert character_error_rate("", "") == 0.0
    assert character_error_rate("", "noise") == 1.0
    assert word_error_rate("one two three", "one two") == pytest.approx(1 / 3)


def test_load_golden_cases_reads_repo_dataset() -> None:
    cases = load_golden_cases("golden")
    names = {case.name for case in cases}
    assert {"first_note", "blank_page", "multi_page"} <= names
    multi = next(case for case in cases if case.name == "multi_page")
    assert len(multi.images) == 2


def test_offline_eval_uses_committed_baselines() -> None:
    settings = Settings(golden_dir="golden")
    results = run_eval(settings, ["deepseek-flash"], offline=True)
    assert len(results) == 3
    assert all(result.passed for result in results)


def test_live_eval_scores_and_saves_baseline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    golden = tmp_path / "golden"
    case_dir = golden / "case1"
    case_dir.mkdir(parents=True)
    (case_dir / "image.png").write_bytes(b"png")
    (case_dir / "expected.txt").write_text("hello world")
    (golden / "cases.json").write_text(
        json.dumps(
            {
                "cases": [
                    {
                        "name": "case1",
                        "images": ["case1/image.png"],
                        "expected": "case1/expected.txt",
                    }
                ]
            }
        )
    )

    def fake_extract(model_id: str, image_path: str) -> str:
        assert Path(image_path).name == "image.png"
        return "Hello World"

    monkeypatch.setattr(eval_module, "extract_text_from_image", fake_extract)
    settings = Settings(
        golden_dir=str(golden),
        eval_folder=str(tmp_path / "eval"),
        max_cer=0.0,
        max_wer=0.0,
    )
    results = run_eval(settings, ["deepseek-flash"], save_baseline=True)
    assert len(results) == 1
    assert results[0].passed
    assert results[0].cer == 0.0
    baseline = golden / "baselines" / "deepseek-flash" / "case1.txt"
    assert baseline.read_text() == "Hello World"


def test_offline_eval_raises_for_missing_baseline(tmp_path: Any) -> None:
    settings = Settings(golden_dir=str(tmp_path))
    with pytest.raises(FileNotFoundError):
        run_eval(settings, ["deepseek-flash"], offline=True)
