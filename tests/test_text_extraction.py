from pathlib import Path

import pytest

from src import text_extraction
from src.config import Settings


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

    def fake_extract(model_id: str, image_path: str, prompt: str = "") -> str:
        assert model_id == "deepseek-flash"
        assert Path(image_path).name == "note_0.png"
        return "Hello\nWorld"

    monkeypatch.setattr(text_extraction, "extract_text_from_image", fake_extract)
    monkeypatch.setattr(
        text_extraction.time, "sleep", lambda _seconds: pytest.fail("slept")
    )

    settings = Settings(
        data_folder=str(tmp_path / "data"),
        images_folder=str(tmp_path / "images"),
        notes_folder=str(notes),
        image_llm_model="deepseek-flash",
    )
    written = text_extraction.extract_text_from_images(settings)

    expected = notes / "Sub" / "note_0.txt"
    assert written == [str(expected)]
    assert expected.read_text() == "hello\nworld"


def test_extract_text_from_images_raises_for_missing_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    images = tmp_path / "images"
    images.mkdir()
    (images / "orphan_0.png").write_bytes(b"png")

    monkeypatch.setattr(
        text_extraction,
        "extract_text_from_image",
        lambda **kwargs: "unused",
    )
    settings = Settings(
        data_folder=str(data),
        images_folder=str(images),
        notes_folder=str(tmp_path / "notes"),
    )
    with pytest.raises(FileNotFoundError):
        text_extraction.extract_text_from_images(settings)


def test_test_llm_image_eval_passes_with_matching_extraction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    test_images = tmp_path / "test_images"
    test_images.mkdir()
    (test_images / "test_0.png").write_bytes(b"png")
    expected_file = tmp_path / "expected.txt"
    expected_file.write_text("Hello World")
    eval_folder = tmp_path / "eval"

    monkeypatch.setattr(
        text_extraction,
        "extract_text_from_image",
        lambda model_id, image_path: "Hello World",
    )

    settings = Settings(
        test_images_folder=str(test_images),
        eval_folder=str(eval_folder),
        test_text_file=str(expected_file),
        image_llm_model="deepseek-flash",
    )
    results = text_extraction.test_llm_image_eval(settings)

    assert len(results) == 1
    assert results[0].model_id == "deepseek-flash"
    assert results[0].passed is True
    assert results[0].similarity == 100.0
