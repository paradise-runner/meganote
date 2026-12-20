from pathlib import Path

import pytest

from src.obsidian import (
    collect_note_files,
    convert_txt_to_markdown,
    sync_to_obsidian,
)


def test_collect_note_files_matches_page_numbered_nested_output(tmp_path: Path) -> None:
    notes = tmp_path / "notes"
    (notes / "Sub").mkdir(parents=True)
    (notes / "Sub" / "20250325_174628_0.txt").write_text("hello")
    (notes / "Sub" / "other.txt").write_text("other")

    markdown_files, txt_files = collect_note_files(
        str(notes), synced_files=["data/Sub/20250325_174628.note"]
    )
    assert markdown_files == []
    assert [Path(p).name for p in txt_files] == ["20250325_174628_0.txt"]


def test_sync_to_obsidian_converts_synced_nested_note(tmp_path: Path) -> None:
    notes = tmp_path / "notes"
    (notes / "Sub").mkdir(parents=True)
    (notes / "Sub" / "20250325_174628_0.txt").write_text("hello")
    vault = tmp_path / "vault"
    vault.mkdir()

    result = sync_to_obsidian(
        notes_folder=str(notes),
        obsidian_path=str(vault),
        synced_files=["data/Sub/20250325_174628.note"],
    )

    assert result.files_synced == 1
    assert result.txt_converted == 1
    target = vault / "Supernote" / "Sub" / "20250325_174628_0.md"
    assert target.read_text() == "hello"
    assert not (tmp_path / "temp_markdown").exists()


def test_full_sync_prefers_existing_markdown(tmp_path: Path) -> None:
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "a.md").write_text("markdown wins")
    (notes / "a.txt").write_text("text loses")
    vault = tmp_path / "vault"
    vault.mkdir()

    result = sync_to_obsidian(notes_folder=str(notes), obsidian_path=str(vault))

    assert result.files_synced == 1
    assert result.txt_converted == 0
    assert (vault / "Supernote" / "a.md").read_text() == "markdown wins"


def test_convert_txt_to_markdown_copies_content(tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("content")
    target = tmp_path / "note.md"
    assert convert_txt_to_markdown(str(source), str(target)) == str(target)
    assert target.read_text() == "content"


def test_sync_to_obsidian_requires_existing_notes_folder(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    with pytest.raises(FileNotFoundError):
        sync_to_obsidian(str(tmp_path / "missing"), str(vault))


def test_sync_to_obsidian_preserves_folders_when_root_given(tmp_path: Path) -> None:
    notes = tmp_path / "notes"
    data = tmp_path / "data"
    for folder in ("A", "B"):
        (notes / folder).mkdir(parents=True)
        (data / folder).mkdir(parents=True)
        (notes / folder / "note_0.txt").write_text(folder)
        (data / folder / "note.note").write_bytes(b"note")
    vault = tmp_path / "vault"
    vault.mkdir()

    result = sync_to_obsidian(
        notes_folder=str(notes),
        obsidian_path=str(vault),
        synced_files=[str(data / "B" / "note.note")],
        synced_root=str(data),
    )

    assert result.files_synced == 1
    assert (vault / "Supernote" / "B" / "note_0.md").read_text() == "B"
    assert not (vault / "Supernote" / "A").exists()
