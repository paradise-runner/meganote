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
        text_extraction, "extract_text_from_image", lambda **kwargs: "text"
    )
    settings = Settings(
        data_folder=str(data),
        images_folder=str(images),
        notes_folder=str(tmp_path / "notes"),
    )
    written = text_extraction.extract_text_from_images(settings)

    names = sorted(Path(p).relative_to(tmp_path / "notes").as_posix() for p in written)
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
        "extract_text_from_image",
        lambda **kwargs: pytest.fail("should not call model"),
    )
    settings = Settings(
        data_folder=str(data),
        images_folder=str(images),
        notes_folder=str(tmp_path / "notes"),
    )
    assert text_extraction.extract_text_from_images(settings, synced_files=[]) == []


def test_test_llm_image_eval_accepts_test_image_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    custom_image = tmp_path / "custom.png"
    custom_image.write_bytes(b"png")
    expected_file = tmp_path / "expected.txt"
    expected_file.write_text("hello")
    monkeypatch.setattr(
        text_extraction, "extract_text_from_image", lambda model_id, image_path: "hello"
    )
    settings = Settings(
        test_images_folder=str(tmp_path / "missing_dir"),
        eval_folder=str(tmp_path / "eval"),
        test_text_file=str(expected_file),
    )
    results = text_extraction.test_llm_image_eval(
        settings, image_eval_llms=["deepseek-flash"], test_image=str(custom_image)
    )
    assert results[0].passed is True


def test_validate_llm_image_eval_reports_missing_output(tmp_path: Path) -> None:
    expected_file = tmp_path / "expected.txt"
    expected_file.write_text("hello")
    with pytest.raises(FileNotFoundError):
        text_extraction.validate_llm_image_eval(
            ["deepseek-flash"],
            test_text_file=str(expected_file),
            eval_folder=str(tmp_path / "eval"),
        )
