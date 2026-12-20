from pathlib import Path

import pytest

from meganote.obsidian import (
    collect_note_files,
    convert_txt_to_markdown,
    sync_to_obsidian,
)
from meganote.state import Manifest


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


def test_sync_to_obsidian_converts_with_front_matter(tmp_path: Path) -> None:
    notes = tmp_path / "notes"
    (notes / "Sub").mkdir(parents=True)
    (notes / "Sub" / "20250325_174628_0.txt").write_text("hello")
    vault = tmp_path / "vault"
    vault.mkdir()

    result = sync_to_obsidian(
        notes_folder=str(notes),
        obsidian_path=str(vault),
        synced_files=["data/Sub/20250325_174628.note"],
        model_id="deepseek-flash",
    )

    assert result.files_synced == 1
    assert result.txt_converted == 1
    target = vault / "Supernote" / "Sub" / "20250325_174628_0.md"
    content = target.read_text()
    assert "source: Sub/20250325_174628.note" in content
    assert "page: 0" in content
    assert "model: deepseek-flash" in content
    assert content.endswith("hello")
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
    content = (vault / "Supernote" / "a.md").read_text()
    assert "markdown wins" in content
    assert "text loses" not in content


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
    assert (vault / "Supernote" / "B" / "note_0.md").exists()
    assert not (vault / "Supernote" / "A").exists()


def test_obsidian_unchanged_and_manifest_metadata(tmp_path: Path) -> None:
    notes = tmp_path / "notes"
    (notes / "Sub").mkdir(parents=True)
    (notes / "Sub" / "note_0.txt").write_text("hello")
    vault = tmp_path / "vault"
    vault.mkdir()
    manifest = Manifest(str(tmp_path / "state.json"))
    manifest.extractions["Sub/note_0.png"] = {
        "model": "deepseek-flash",
        "extracted_at": "2026-01-02T03:04:05+00:00",
    }
    manifest.save()

    first = sync_to_obsidian(
        notes_folder=str(notes),
        obsidian_path=str(vault),
        manifest=manifest,
        model_id="fallback",
    )
    assert first.files_synced == 1
    target = vault / "Supernote" / "Sub" / "note_0.md"
    content = target.read_text()
    assert "model: deepseek-flash" in content
    assert "extracted: 2026-01-02T03:04:05+00:00" in content

    second = sync_to_obsidian(
        notes_folder=str(notes),
        obsidian_path=str(vault),
        manifest=manifest,
        model_id="fallback",
    )
    assert second.files_synced == 0
    assert second.files_unchanged == 1


def test_obsidian_writes_conflict_copy_when_user_modified(tmp_path: Path) -> None:
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "note_0.txt").write_text("generated")
    vault = tmp_path / "vault"
    vault.mkdir()
    manifest = Manifest(str(tmp_path / "state.json"))

    first = sync_to_obsidian(
        notes_folder=str(notes),
        obsidian_path=str(vault),
        manifest=manifest,
    )
    assert first.files_synced == 1
    target = vault / "Supernote" / "note_0.md"
    target.write_text("my manual edit")

    second = sync_to_obsidian(
        notes_folder=str(notes),
        obsidian_path=str(vault),
        manifest=manifest,
    )
    assert second.conflicts == 1
    assert second.files_synced == 0
    assert target.read_text() == "my manual edit"
    conflict_files = list((vault / "Supernote").glob("note_0.conflict-*.md"))
    assert len(conflict_files) == 1
    assert conflict_files[0].read_text().endswith("generated")
