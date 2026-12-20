from pathlib import Path

import pytest

from src import supernote
from src.errors import SupernoteError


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
    monkeypatch.chdir(tmp_path)
    content = {"value": b"v1"}

    def fake_download(url: str, file_path: str) -> None:
        Path(file_path).write_bytes(content["value"])

    monkeypatch.setattr(supernote, "download_file", fake_download)
    notes = [{"uri": "/Note/Folder/note.note"}]

    added = supernote.sync_notes_files(notes, data_folder="data")
    assert added == ["data/Folder/note.note"]
    assert (tmp_path / "data/Folder/note.note").exists()
    assert not (tmp_path / "tmp_data").exists()

    unchanged = supernote.sync_notes_files(notes, data_folder="data")
    assert unchanged == []

    content["value"] = b"v2"
    changed = supernote.sync_notes_files(notes, data_folder="data")
    assert changed == ["data/Folder/note.note"]
    assert (tmp_path / "data/Folder/note.note").read_bytes() == b"v2"


def test_sync_notes_files_rejects_unsafe_uri(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(supernote, "download_file", lambda url, path: None)
    with pytest.raises(SupernoteError):
        supernote.sync_notes_files([{"uri": "/Note/../evil.note"}], data_folder="data")


def test_sync_notes_files_skips_failed_download_and_continues(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.errors import DownloadError

    monkeypatch.chdir(tmp_path)

    def fake_download(url: str, file_path: str) -> None:
        if "bad.note" in url:
            raise DownloadError("boom")
        Path(file_path).write_bytes(b"good")

    monkeypatch.setattr(supernote, "download_file", fake_download)
    notes = [
        {"uri": "/Note/Folder/good.note"},
        {"uri": "/Note/Folder/bad.note"},
    ]
    synced = supernote.sync_notes_files(notes, data_folder="data")
    assert synced == ["data/Folder/good.note"]
    assert not (tmp_path / "data/Folder/bad.note").exists()
