from pathlib import Path

import pytest

from meganote import supernote
from meganote.config import Settings
from meganote.errors import SupernoteError
from meganote.state import Manifest


def test_get_supernote_json_parses_file_list() -> None:
    payload = supernote.get_supernote_json(
        'const json = \'{"fileList": [{"name": "a"}]}\''
    )
    assert payload == {"fileList": [{"name": "a"}]}


def test_get_supernote_json_raises_on_missing_json() -> None:
    with pytest.raises(SupernoteError):
        supernote.get_supernote_json("no json here")


def test_convert_notes_to_png_empty_input_returns_empty(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    result = supernote.convert_notes_to_png(
        input_folder=str(data), output_folder=str(tmp_path / "images")
    )
    assert result == []


def test_sync_notes_files_adds_updates_and_skips_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = {"value": b"v1"}

    def fake_download(url: str, file_path: str) -> None:
        Path(file_path).write_bytes(content["value"])

    monkeypatch.setattr(supernote, "download_file", fake_download)
    notes = [{"uri": "/Note/Folder/note.note"}]
    data_folder = str(tmp_path / "data")

    added = supernote.sync_notes_files(notes, data_folder=data_folder)
    assert added == [str(tmp_path / "data" / "Folder" / "note.note")]
    assert (tmp_path / "data" / "Folder" / "note.note").exists()

    unchanged = supernote.sync_notes_files(notes, data_folder=data_folder)
    assert unchanged == []

    content["value"] = b"v2"
    changed = supernote.sync_notes_files(notes, data_folder=data_folder)
    assert changed == [str(tmp_path / "data" / "Folder" / "note.note")]
    assert (tmp_path / "data" / "Folder" / "note.note").read_bytes() == b"v2"


def test_sync_notes_files_rejects_unsafe_uri(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(supernote, "download_file", lambda url, path: None)
    with pytest.raises(SupernoteError):
        supernote.sync_notes_files(
            [{"uri": "/Note/../evil.note"}], data_folder=str(tmp_path / "data")
        )


def test_sync_notes_files_skips_failed_download_and_continues(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from meganote.errors import DownloadError

    def fake_download(url: str, file_path: str) -> None:
        if "bad.note" in url:
            raise DownloadError("boom")
        Path(file_path).write_bytes(b"good")

    monkeypatch.setattr(supernote, "download_file", fake_download)
    notes = [
        {"uri": "/Note/Folder/good.note"},
        {"uri": "/Note/Folder/bad.note"},
    ]
    synced = supernote.sync_notes_files(notes, data_folder=str(tmp_path / "data"))
    assert synced == [str(tmp_path / "data" / "Folder" / "good.note")]
    assert not (tmp_path / "data" / "Folder" / "bad.note").exists()


def test_sync_notes_files_skips_download_when_remote_signature_matches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data" / "Folder"
    data.mkdir(parents=True)
    note_file = data / "note.note"
    note_file.write_bytes(b"content")
    manifest = Manifest(str(tmp_path / "state.json"))
    manifest.notes["Folder/note.note"] = {
        "checksum": supernote.calculate_sha256(str(note_file)),
        "remote": "size=10",
    }

    def fail_download(url: str, file_path: str) -> None:
        pytest.fail("should not download when remote signature matches")

    monkeypatch.setattr(supernote, "download_file", fail_download)
    notes = [{"uri": "/Note/Folder/note.note", "size": 10}]
    result = supernote.sync_notes_files(
        notes, data_folder=str(tmp_path / "data"), manifest=manifest
    )
    assert result == []


def test_prune_deleted_notes_removes_files_and_manifest_entries(tmp_path: Path) -> None:
    settings = Settings(
        data_folder=str(tmp_path / "data"),
        images_folder=str(tmp_path / "images"),
        notes_folder=str(tmp_path / "notes"),
        state_file=str(tmp_path / "state.json"),
        ignore_dirs=("Ignored",),
    )
    note = tmp_path / "data" / "Folder" / "note.note"
    image = tmp_path / "images" / "Folder" / "note_0.png"
    note_txt = tmp_path / "notes" / "Folder" / "note_0.txt"
    ignored_note = tmp_path / "data" / "Ignored" / "keep.note"
    for path in (note, image, note_txt, ignored_note):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")

    manifest = Manifest(str(tmp_path / "state.json"))
    manifest.notes["Folder/note.note"] = {"checksum": "a", "converted": "a"}
    manifest.notes["Ignored/keep.note"] = {"checksum": "b", "converted": "b"}
    manifest.extractions["Folder/note_0.png"] = {"model": "deepseek-flash"}

    removed = supernote.prune_deleted_notes(settings, {"Ignored/keep.note"}, manifest)

    assert str(note) in removed
    assert not note.exists()
    assert not image.exists()
    assert not note_txt.exists()
    assert "Folder/note.note" not in manifest.notes
    assert "Folder/note_0.png" not in manifest.extractions
    assert ignored_note.exists()
    assert "Ignored/keep.note" in manifest.notes


def test_refresh_uses_manifest_to_skip_unchanged_download_and_conversion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(
        data_folder=str(tmp_path / "data"),
        images_folder=str(tmp_path / "images"),
        notes_folder=str(tmp_path / "notes"),
        state_file=str(tmp_path / "state.json"),
    )
    notes = [{"uri": "/Note/Folder/note.note", "size": 5, "lastModified": 1}]
    downloads: list[str] = []
    conversions: list[list[str]] = []

    monkeypatch.setattr(supernote, "walk_supernote", lambda **kwargs: notes)

    def fake_download(url: str, file_path: str) -> None:
        downloads.append(url)
        Path(file_path).write_bytes(b"hello")

    def fake_convert(
        input_folder: str, output_folder: str, synced_files: list[str]
    ) -> list[str]:
        conversions.append(list(synced_files))
        return list(synced_files)

    monkeypatch.setattr(supernote, "download_file", fake_download)
    monkeypatch.setattr(supernote, "convert_notes_to_png", fake_convert)

    first = supernote.refresh_local_from_supernote(settings)
    assert len(downloads) == 1
    assert len(conversions) == 1
    assert len(first) == 1

    second = supernote.refresh_local_from_supernote(settings)
    assert len(downloads) == 1
    assert conversions[-1] == []
    assert second == []
