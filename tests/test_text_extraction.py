from pathlib import Path
from typing import Any

import pytest

from meganote import text_extraction
from meganote.config import Settings
from meganote.llm_utils import LLMResult


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "data_folder": str(tmp_path / "data"),
        "images_folder": str(tmp_path / "images"),
        "notes_folder": str(tmp_path / "notes"),
        "state_file": str(tmp_path / "state.json"),
        "image_llm_model": "deepseek-flash",
        "max_workers": 1,
    }
    values.update(overrides)
    return Settings(**values)


def test_extract_text_from_images_writes_note_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data" / "Sub"
    data.mkdir(parents=True)
    (data / "note.note").write_bytes(b"note")
    images = tmp_path / "images" / "Sub"
    images.mkdir(parents=True)
    (images / "note_0.png").write_bytes(b"png")
    notes = tmp_path / "notes"
    seen: list[str] = []

    def fake_extract(model: Any, image_path: str, prompt: str = "") -> LLMResult:
        seen.append(image_path)
        assert Path(image_path).name == "note_0.png"
        return LLMResult(text="Hello\nWorld", input_tokens=10, output_tokens=5)

    monkeypatch.setattr(text_extraction, "extract_text_with_usage", fake_extract)

    settings = make_settings(tmp_path)
    result = text_extraction.extract_text_from_images(settings)

    expected = notes / "Sub" / "note_0.txt"
    assert result.written == [str(expected)]
    assert expected.read_text() == "hello\nworld"
    assert result.stats.extracted == 1
    assert result.stats.input_tokens == 10
    assert result.stats.output_tokens == 5
    assert seen


def test_extract_text_from_images_raises_for_missing_note(
    tmp_path: Path,
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    images = tmp_path / "images"
    images.mkdir()
    (images / "orphan_0.png").write_bytes(b"png")
    settings = make_settings(tmp_path)
    with pytest.raises(FileNotFoundError):
        text_extraction.extract_text_from_images(settings)


def test_extract_text_from_images_preserves_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    images = tmp_path / "images"
    for folder in ("A", "B"):
        (data / folder).mkdir(parents=True)
        (images / folder).mkdir(parents=True)
        (data / folder / "note.note").write_bytes(b"note")
        (images / folder / "note_0.png").write_bytes(b"png")

    monkeypatch.setattr(
        text_extraction,
        "extract_text_with_usage",
        lambda model, image_path, prompt="": LLMResult(text="text"),
    )
    settings = make_settings(tmp_path)
    result = text_extraction.extract_text_from_images(settings)

    names = sorted(
        Path(p).relative_to(tmp_path / "notes").as_posix() for p in result.written
    )
    assert names == ["A/note_0.txt", "B/note_0.txt"]


def test_extract_text_from_images_empty_synced_list_does_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    images = tmp_path / "images"
    data.mkdir()
    images.mkdir()
    (images / "note_0.png").write_bytes(b"png")
    monkeypatch.setattr(
        text_extraction,
        "extract_text_with_usage",
        lambda *args, **kwargs: pytest.fail("should not call model"),
    )
    settings = make_settings(tmp_path)
    result = text_extraction.extract_text_from_images(settings, synced_files=[])
    assert result.written == []
    assert result.stats.pages == 0


def test_extraction_cache_skips_unchanged_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    images = tmp_path / "images"
    data.mkdir()
    images.mkdir()
    (data / "note.note").write_bytes(b"note")
    (images / "note_0.png").write_bytes(b"png")
    calls = {"count": 0}

    def fake_extract(model: Any, image_path: str, prompt: str = "") -> LLMResult:
        calls["count"] += 1
        return LLMResult(text="hello", input_tokens=1, output_tokens=1)

    monkeypatch.setattr(text_extraction, "extract_text_with_usage", fake_extract)
    settings = make_settings(tmp_path)

    first = text_extraction.extract_text_from_images(settings)
    assert first.stats.extracted == 1
    assert calls["count"] == 1

    second = text_extraction.extract_text_from_images(settings)
    assert second.stats.extracted == 0
    assert second.stats.skipped == 1
    assert second.written == []
    assert calls["count"] == 1


def test_extraction_records_cost_and_tokens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    images = tmp_path / "images"
    data.mkdir()
    images.mkdir()
    (data / "note.note").write_bytes(b"note")
    (images / "note_0.png").write_bytes(b"png")
    monkeypatch.setattr(
        text_extraction,
        "extract_text_with_usage",
        lambda model, image_path, prompt="": LLMResult(
            text="hello", input_tokens=1_000_000, output_tokens=0
        ),
    )
    result = text_extraction.extract_text_from_images(make_settings(tmp_path))
    assert result.stats.input_tokens == 1_000_000
    assert result.stats.cost_usd == pytest.approx(0.3)


def test_max_cost_stops_further_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    images = tmp_path / "images"
    data.mkdir()
    images.mkdir()
    for name in ("a", "b"):
        (data / f"{name}.note").write_bytes(b"note")
        (images / f"{name}_0.png").write_bytes(b"png")
    calls: list[str] = []

    def fake_extract(model: Any, image_path: str, prompt: str = "") -> LLMResult:
        calls.append(image_path)
        return LLMResult(text="hello", input_tokens=1_000_000, output_tokens=0)

    monkeypatch.setattr(text_extraction, "extract_text_with_usage", fake_extract)
    settings = make_settings(tmp_path, max_cost=0.000001)
    result = text_extraction.extract_text_from_images(settings)
    assert len(calls) == 1
    assert result.stats.extracted == 1
    assert result.failures


def test_dry_run_does_not_call_model_or_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    images = tmp_path / "images"
    data.mkdir()
    images.mkdir()
    (data / "note.note").write_bytes(b"note")
    (images / "note_0.png").write_bytes(b"png")
    monkeypatch.setattr(
        text_extraction,
        "extract_text_with_usage",
        lambda *args, **kwargs: pytest.fail("should not call model"),
    )
    result = text_extraction.extract_text_from_images(
        make_settings(tmp_path, dry_run=True)
    )
    assert result.written == []
    assert not (tmp_path / "notes" / "note_0.txt").exists()
