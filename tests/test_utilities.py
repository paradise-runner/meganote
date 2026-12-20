from pathlib import Path

from meganote.utilities import (
    clean_text,
    similarity_percent,
    filter_out_unsynced_files,
    normalize_file_name,
)


def test_clean_text_lowercases_and_flattens_newlines() -> None:
    assert clean_text("  Hello\nWORLD\t ") == "hello world"


def test_clean_text_strips_code_fence_and_quotes() -> None:
    assert clean_text("```text\nHello\n```") == "hello"
    assert clean_text('"hello"') == "hello"


def test_clean_text_removes_leading_extract_line() -> None:
    assert clean_text("extract text from image\nActual text") == "actual text"


def test_clean_text_can_keep_newlines() -> None:
    assert clean_text("Hello\nWorld", newline_replacement=False) == "hello\nworld"


def test_normalize_file_name_strips_extension_and_page_number() -> None:
    assert normalize_file_name("images/Folder/20250325_174628_0.png") == (
        "20250325_174628"
    )
    assert normalize_file_name("data/Folder/20250325_174628.note") == (
        "20250325_174628"
    )


def test_filter_out_unsynced_files_matches_page_and_folder(tmp_path: Path) -> None:
    images = tmp_path / "images"
    (images / "Sub").mkdir(parents=True)
    (images / "Sub" / "page_0.png").write_bytes(b"0")
    (images / "Sub" / "page_1.png").write_bytes(b"1")
    (images / "other.png").write_bytes(b"x")

    synced = filter_out_unsynced_files(str(images), synced_files=["data/Sub/page.note"])
    assert {Path(p).name for p in synced} == {"page_0.png", "page_1.png"}

    all_files = filter_out_unsynced_files(str(images), synced_files=None)
    assert {Path(p).name for p in all_files} == {
        "page_0.png",
        "page_1.png",
        "other.png",
    }


def test_similarity_percent_returns_similarity() -> None:
    assert similarity_percent("abc", "abc") == 100.0
    assert similarity_percent("abc", "xyz") < 100.0


def test_filter_out_unsynced_files_empty_list_matches_nothing(tmp_path: Path) -> None:
    images = tmp_path / "images"
    images.mkdir()
    (images / "page_0.png").write_bytes(b"0")
    assert filter_out_unsynced_files(str(images), synced_files=[]) == []
    assert len(filter_out_unsynced_files(str(images), synced_files=None)) == 1


def test_filter_out_unsynced_files_preserves_folders_with_root(tmp_path: Path) -> None:
    images = tmp_path / "images"
    data = tmp_path / "data"
    for folder in ("A", "B"):
        (images / folder).mkdir(parents=True)
        (data / folder).mkdir(parents=True)
        (images / folder / "note_0.png").write_bytes(b"png")
        (data / folder / "note.note").write_bytes(b"note")

    synced = filter_out_unsynced_files(
        str(images),
        synced_files=[str(data / "B" / "note.note")],
        synced_root=str(data),
    )
    assert [Path(p).relative_to(images).as_posix() for p in synced] == ["B/note_0.png"]


def test_clean_text_maps_blank_page_responses_to_empty() -> None:
    assert clean_text("No text found — the image appears to be blank.") == ""
