import concurrent.futures
import json
import logging
import os
import re
import shutil
import tempfile
from typing import Any, Optional, Sequence

import requests
from supernotelib.cmds.supernote_tool import convert_to_png
from supernotelib.parser import load_notebook

from meganote.config import (
    DEFAULT_HTTP_TIMEOUT_SECONDS,
    DEFAULT_SUPERNOTE_IP,
    DEFAULT_SUPERNOTE_PORT,
    Settings,
)
from meganote.errors import ConversionError, DownloadError, SupernoteError
from meganote.state import Manifest, load_manifest, sha256_file
from meganote.utilities import ConversionArgs, filter_out_unsynced_files

logger = logging.getLogger(__name__)
_SESSION = requests.Session()


def get_supernote_url(
    ip: str = DEFAULT_SUPERNOTE_IP, port: int = DEFAULT_SUPERNOTE_PORT
) -> tuple[str, str]:
    supernote_ip_address = f"http://{ip}:{port}"
    supernote_root = "/Note"
    return supernote_ip_address, f"{supernote_ip_address}{supernote_root}"


def get_supernote_json(response_text: str) -> dict[str, Any]:
    pattern = r"const json = '({.*?})'"
    match = re.search(pattern, response_text)
    if not match:
        raise SupernoteError("No JSON string found in the response text.")
    try:
        parsed = json.loads(match.group(1))
    except json.JSONDecodeError as e:
        raise SupernoteError(f"Invalid JSON in Supernote response: {e}") from e
    if not isinstance(parsed, dict):
        raise SupernoteError("Supernote response JSON is not an object.")
    return parsed


def get_supernote_data(url: str) -> dict[str, Any]:
    response = _SESSION.get(
        url,
        headers={"Content-Type": "application/json"},
        timeout=DEFAULT_HTTP_TIMEOUT_SECONDS,
    )
    if response.status_code != 200:
        raise SupernoteError(
            f"Failed to get notes and folders: {response.status_code} - {response.text}"
        )
    return get_supernote_json(response.text)


def _get_file_list(folder_data: dict[str, Any]) -> list[dict[str, Any]]:
    file_list = folder_data.get("fileList")
    if not isinstance(file_list, list):
        raise SupernoteError("Supernote response is missing a fileList.")
    return file_list


def walk_folder(
    folder: dict[str, Any],
    notes: list[dict[str, Any]],
    ip_address: str,
    ignore_dirs: Sequence[str] = (),
) -> None:
    folder_data = get_supernote_data(f"{ip_address}/{folder['uri']}")
    for obj in _get_file_list(folder_data):
        if obj["isDirectory"]:
            if obj["name"] in ignore_dirs:
                logger.info("Ignoring directory: %s", obj["name"])
                continue
            walk_folder(obj, notes, ip_address, ignore_dirs)
        else:
            notes.append(obj)


def walk_supernote(
    ip: str = DEFAULT_SUPERNOTE_IP,
    port: int = DEFAULT_SUPERNOTE_PORT,
    ignore_dirs: Sequence[str] = (),
) -> list[dict[str, Any]]:
    ip_address, url = get_supernote_url(ip, port)
    root_data = get_supernote_data(url)
    root_files = _get_file_list(root_data)

    notes = [obj for obj in root_files if not obj["isDirectory"]]
    folders = [
        obj
        for obj in root_files
        if obj["isDirectory"] and obj["name"] not in ignore_dirs
    ]

    for folder in folders:
        logger.info("Folder: %s", folder["name"])
        walk_folder(folder, notes, ip_address, ignore_dirs)

    return notes


def _safe_join(root: str, relative_path: str) -> str:
    relative = relative_path.lstrip("/")
    candidate = os.path.normpath(os.path.join(root, relative))
    root_abs = os.path.abspath(root)
    candidate_abs = os.path.abspath(candidate)
    if os.path.commonpath([root_abs, candidate_abs]) != root_abs:
        raise SupernoteError(f"Unsafe note path from device: {relative_path}")
    return candidate


def note_rel_key(note: dict[str, Any]) -> str:
    """Folder-relative normalized path for a device note entry."""
    return note["uri"].replace("/Note", "").lstrip("/").replace("\\", "/")


def _remote_signature(note: dict[str, Any]) -> str:
    """Return a device-provided change signature when available, else empty."""
    fields = ("md5", "checksum", "sha256", "hash", "lastModified", "size")
    present = {field: note[field] for field in fields if note.get(field) is not None}
    if not present:
        return ""
    return ",".join(f"{key}={present[key]}" for key in sorted(present))


def download_file(url: str, file_path: str) -> None:
    logger.info("Downloading %s to %s", url, file_path)
    response = _SESSION.get(url, stream=True, timeout=DEFAULT_HTTP_TIMEOUT_SECONDS)
    if response.status_code != 200:
        raise DownloadError(
            f"Failed to download {url}: {response.status_code} - {response.text}"
        )
    with open(file_path, "wb") as file:
        for chunk in response.iter_content(chunk_size=8192):
            file.write(chunk)


def calculate_sha256(file_path: str) -> str:
    """Calculate the SHA256 checksum of a file."""
    return sha256_file(file_path)


def sync_notes_files(
    notes: Sequence[dict[str, Any]],
    data_folder: str = "data",
    ip: str = DEFAULT_SUPERNOTE_IP,
    port: int = DEFAULT_SUPERNOTE_PORT,
    manifest: Optional[Manifest] = None,
    force: bool = False,
    dry_run: bool = False,
) -> list[str]:
    os.makedirs(data_folder, exist_ok=True)
    parent = os.path.dirname(os.path.abspath(data_folder)) or "."
    tmp_folder = tempfile.mkdtemp(prefix="meganote_tmp_", dir=parent)

    _, url = get_supernote_url(ip, port)
    downloaded_files: list[tuple[str, str, str, str]] = []
    synced_files: list[str] = []

    try:
        for note in notes:
            rel_key = note_rel_key(note)
            tmp_note_path = _safe_join(tmp_folder, rel_key)
            final_note_path = _safe_join(data_folder, rel_key)
            remote_sig = _remote_signature(note)
            existing = manifest.notes.get(rel_key) if manifest else None

            if (
                not force
                and existing
                and remote_sig
                and existing.get("remote") == remote_sig
                and os.path.exists(final_note_path)
            ):
                logger.info("File unchanged (remote metadata): %s", final_note_path)
                continue

            if dry_run:
                logger.info("Dry run: would download %s", final_note_path)
                continue

            os.makedirs(os.path.dirname(tmp_note_path), exist_ok=True)
            try:
                download_file(f"{url}/{rel_key}", tmp_note_path)
            except DownloadError:
                logger.exception("Skipping %s after download failure", rel_key)
                continue
            downloaded_files.append(
                (tmp_note_path, final_note_path, rel_key, remote_sig)
            )

        for tmp_path, final_path, rel_key, remote_sig in downloaded_files:
            checksum = calculate_sha256(tmp_path)
            if not os.path.exists(final_path):
                os.makedirs(os.path.dirname(final_path), exist_ok=True)
                shutil.move(tmp_path, final_path)
                logger.info("New file added: %s", final_path)
                synced_files.append(final_path)
            else:
                existing_checksum = calculate_sha256(final_path)
                if checksum != existing_checksum:
                    os.replace(tmp_path, final_path)
                    logger.info("Updated file: %s", final_path)
                    synced_files.append(final_path)
                else:
                    os.remove(tmp_path)
                    logger.info("File unchanged: %s", final_path)
                    if force:
                        synced_files.append(final_path)
            if manifest is not None:
                entry = {"checksum": checksum, "remote": remote_sig}
                if (
                    existing
                    and existing.get("checksum") == checksum
                    and existing.get("converted") == checksum
                ):
                    entry["converted"] = checksum
                manifest.notes[rel_key] = entry
    finally:
        shutil.rmtree(tmp_folder, ignore_errors=True)

    return synced_files


def _remove_related_pages(
    folder: str, rel_dir: str, base_name: str, extensions: tuple[str, ...]
) -> list[str]:
    target_dir = os.path.join(folder, rel_dir) if rel_dir else folder
    if not os.path.isdir(target_dir):
        return []
    pattern = re.compile(
        rf"^{re.escape(base_name)}(?:_\d+)?(?:{'|'.join(extensions)})$"
    )
    removed: list[str] = []
    for name in sorted(os.listdir(target_dir)):
        if pattern.match(name):
            path = os.path.join(target_dir, name)
            if os.path.isfile(path):
                os.remove(path)
                removed.append(path)
    return removed


def prune_deleted_notes(
    settings: Settings, remote_rel_keys: set[str], manifest: Manifest
) -> list[str]:
    """Remove local files for notes no longer present on the device."""
    removed: list[str] = []
    for rel_key in sorted(set(manifest.notes) - remote_rel_keys):
        top_level = rel_key.split("/")[0]
        if top_level in settings.ignore_dirs:
            continue
        data_path = os.path.join(settings.data_folder, rel_key)
        if os.path.exists(data_path):
            os.remove(data_path)
            removed.append(data_path)
        rel_no_ext = os.path.splitext(rel_key)[0]
        rel_dir = os.path.dirname(rel_no_ext)
        base_name = os.path.basename(rel_no_ext)
        for img in _remove_related_pages(
            settings.images_folder, rel_dir, base_name, (".png",)
        ):
            removed.append(img)
            cache_key = os.path.relpath(img, settings.images_folder).replace(
                os.sep, "/"
            )
            manifest.extractions.pop(cache_key, None)
        removed.extend(
            _remove_related_pages(settings.notes_folder, rel_dir, base_name, (".txt",))
        )
        manifest.notes.pop(rel_key, None)
        logger.info("Pruned deleted note: %s", rel_key)
    return removed


def convert_single_note_to_png(note_file: str, output_folder: str) -> None:
    """Convert a single note file to PNG, raising ConversionError on failure."""
    os.makedirs(output_folder, exist_ok=True)
    base_name = os.path.splitext(os.path.basename(note_file))[0]
    output_file = os.path.join(output_folder, f"{base_name}.png")
    args = ConversionArgs(
        input=note_file,
        output=output_file,
        number=0,
        all=True,
        exclude_background=False,
    )
    try:
        notebook = load_notebook(args.input, policy=args.policy)
        convert_to_png(args, notebook, palette=None)
    except Exception as e:
        raise ConversionError(f"Error converting {note_file}: {e}") from e


def convert_notes_to_png(
    input_folder: str = "data",
    output_folder: str = "images",
    synced_files: Optional[Sequence[str]] = None,
) -> list[str]:
    notes_files = filter_out_unsynced_files(
        folder=input_folder,
        synced_files=synced_files,
        synced_root=input_folder,
    )
    if not notes_files:
        return []

    os.makedirs(output_folder, exist_ok=True)

    converted: list[str] = []
    max_workers = min(len(notes_files), os.cpu_count() or 1)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_note = {}
        for note_file in notes_files:
            rel_dir = os.path.dirname(os.path.relpath(note_file, input_folder))
            out_dir = (
                os.path.join(output_folder, rel_dir)
                if rel_dir not in ("", ".")
                else output_folder
            )
            future = executor.submit(convert_single_note_to_png, note_file, out_dir)
            future_to_note[future] = note_file

        for future in concurrent.futures.as_completed(future_to_note):
            note_file = future_to_note[future]
            try:
                future.result()
                converted.append(note_file)
                logger.info("Successfully converted %s to PNG", note_file)
            except Exception:
                logger.exception("Failed to convert %s", note_file)

    return converted


def refresh_local_from_supernote(settings: Settings) -> list[str]:
    manifest = load_manifest(settings)
    notes_data = walk_supernote(
        ip=settings.supernote_ip,
        port=settings.supernote_port,
        ignore_dirs=settings.ignore_dirs,
    )
    remote_keys = {note_rel_key(note) for note in notes_data}
    synced_files = sync_notes_files(
        notes_data,
        data_folder=settings.data_folder,
        ip=settings.supernote_ip,
        port=settings.supernote_port,
        manifest=manifest,
        force=settings.force,
        dry_run=settings.dry_run,
    )
    if settings.dry_run:
        return synced_files

    prune_deleted_notes(settings, remote_keys, manifest)

    pending_rels = [
        rel
        for rel, entry in manifest.notes.items()
        if settings.force or entry.get("converted") != entry.get("checksum")
    ]
    pending_paths = [os.path.join(settings.data_folder, rel) for rel in pending_rels]
    converted_files = convert_notes_to_png(
        input_folder=settings.data_folder,
        output_folder=settings.images_folder,
        synced_files=pending_paths,
    )
    for converted in converted_files:
        rel = os.path.relpath(converted, settings.data_folder).replace(os.sep, "/")
        entry = manifest.notes.get(rel)
        if entry is not None and "checksum" in entry:
            entry["converted"] = entry["checksum"]
        if converted not in synced_files:
            synced_files.append(converted)
    manifest.save()
    return synced_files
