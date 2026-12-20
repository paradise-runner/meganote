import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Sequence

from meganote.config import Settings
from meganote.state import Manifest, load_manifest, sha256_file, sha256_text
from meganote.utilities import normalize_file_name, relative_match_key

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ObsidianSyncResult:
    files_synced: int
    txt_converted: int
    files_unchanged: int = 0
    conflicts: int = 0


def convert_txt_to_markdown(txt_file_path: str, markdown_file_path: str) -> str:
    """Copy a .txt file's contents to a .md file path atomically."""
    content = Path(txt_file_path).read_text(encoding="utf-8")
    target = Path(markdown_file_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_target = target.with_suffix(target.suffix + ".tmp")
    temp_target.write_text(content, encoding="utf-8")
    os.replace(temp_target, target)
    return markdown_file_path


def _atomic_write_text(path: str, content: str) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_target = target.with_suffix(target.suffix + ".tmp")
    temp_target.write_text(content, encoding="utf-8")
    os.replace(temp_target, target)


def collect_note_files(
    notes_folder: str,
    synced_files: Optional[Sequence[str]] = None,
    synced_root: Optional[str] = None,
) -> tuple[list[str], list[str]]:
    """Return (markdown_files, txt_files), optionally filtered to synced notes."""
    wanted: set[str] | None = None
    if synced_files is not None:
        if synced_root is None:
            wanted = {normalize_file_name(file) for file in synced_files}
        else:
            wanted = {relative_match_key(file, synced_root) for file in synced_files}

    markdown_files: list[str] = []
    txt_files: list[str] = []
    for root, _, files in os.walk(notes_folder):
        for name in sorted(files):
            path = os.path.join(root, name)
            if wanted is not None:
                key = (
                    normalize_file_name(path)
                    if synced_root is None
                    else relative_match_key(path, notes_folder)
                )
                if key not in wanted:
                    continue
            if name.endswith(".md"):
                markdown_files.append(path)
            elif name.endswith(".txt"):
                txt_files.append(path)
    return markdown_files, txt_files


def _source_metadata(rel_path: str) -> tuple[str, str]:
    stem = os.path.splitext(rel_path)[0]
    page_match = re.search(r"_(\d+)$", stem)
    if page_match:
        page = page_match.group(1)
        source_stem = stem[: page_match.start()]
    else:
        page = ""
        source_stem = stem
    source = source_stem.replace(os.sep, "/") + ".note"
    return source, page


def _build_markdown(
    note_folder: str,
    rel_path: str,
    body: str,
    model_id: str,
    manifest: Optional[Manifest],
) -> str:
    source, page = _source_metadata(rel_path)
    cache_key = os.path.splitext(rel_path)[0].replace(os.sep, "/") + ".png"
    entry = manifest.extractions.get(cache_key) if manifest else None
    if entry:
        model = str(entry.get("model", model_id))
        extracted = str(entry.get("extracted_at", ""))
    else:
        model = model_id
        source_path = os.path.join(note_folder, rel_path)
        extracted = datetime.fromtimestamp(
            os.path.getmtime(source_path), tz=timezone.utc
        ).isoformat(timespec="seconds")
    lines = ["---", f"source: {source}"]
    if page:
        lines.append(f"page: {page}")
    lines.extend([f"model: {model}", f"extracted: {extracted}", "---", ""])
    return "\n".join(lines) + "\n" + body


def sync_to_obsidian(
    notes_folder: str,
    obsidian_path: str,
    obsidian_folder: str = "Supernote",
    synced_files: Optional[Sequence[str]] = None,
    synced_root: Optional[str] = None,
    manifest: Optional[Manifest] = None,
    model_id: str = "unknown",
    dry_run: bool = False,
) -> ObsidianSyncResult:
    """Sync notes into an Obsidian vault with front-matter and conflict copies."""
    if not os.path.exists(notes_folder):
        raise FileNotFoundError(f"Notes folder '{notes_folder}' does not exist")
    if not os.path.exists(obsidian_path):
        raise FileNotFoundError(f"Obsidian vault path '{obsidian_path}' does not exist")

    target_folder = os.path.join(obsidian_path, obsidian_folder)
    os.makedirs(target_folder, exist_ok=True)

    markdown_files, txt_files = collect_note_files(
        notes_folder, synced_files, synced_root
    )

    files_copied = 0
    converted_count = 0
    unchanged_count = 0
    conflict_count = 0
    handled_rel_targets: set[str] = set()

    sources: list[tuple[str, str, bool]] = [
        (path, os.path.relpath(path, notes_folder), False) for path in markdown_files
    ] + [(path, os.path.relpath(path, notes_folder), True) for path in txt_files]

    for source_path, rel_path, is_txt in sources:
        target_rel_path = os.path.splitext(rel_path)[0] + ".md" if is_txt else rel_path
        if target_rel_path in handled_rel_targets:
            continue
        handled_rel_targets.add(target_rel_path)

        target_file = os.path.join(target_folder, target_rel_path)
        try:
            body = Path(source_path).read_text(encoding="utf-8")
        except OSError:
            logger.exception("Error reading %s", rel_path)
            continue
        desired = _build_markdown(notes_folder, rel_path, body, model_id, manifest)
        desired_hash = sha256_text(desired)
        target_norm_rel = target_rel_path.replace(os.sep, "/")

        action = "new"
        conflict_file = ""
        if os.path.exists(target_file):
            existing_hash = sha256_file(target_file)
            if existing_hash == desired_hash:
                action = "unchanged"
            else:
                previous_hash = (
                    manifest.exports.get(target_norm_rel) if manifest else None
                )
                if previous_hash is not None and existing_hash == previous_hash:
                    action = "update"
                else:
                    action = "conflict"
                    conflict_name = (
                        os.path.splitext(target_rel_path)[0]
                        + f".conflict-{desired_hash[:8]}.md"
                    )
                    conflict_file = os.path.join(target_folder, conflict_name)

        if action == "unchanged":
            unchanged_count += 1
            if manifest is not None:
                manifest.exports.setdefault(target_norm_rel, existing_hash)
            continue

        if dry_run:
            logger.info("Dry run: would %s %s", action, target_norm_rel)
            continue

        if action == "conflict":
            if os.path.exists(conflict_file) and (
                sha256_file(conflict_file) == desired_hash
            ):
                unchanged_count += 1
            else:
                _atomic_write_text(conflict_file, desired)
                conflict_count += 1
                logger.warning(
                    "Conflict for %s (modified in vault); wrote %s",
                    target_norm_rel,
                    conflict_file,
                )
            continue

        try:
            _atomic_write_text(target_file, desired)
            if manifest is not None:
                manifest.exports[target_norm_rel] = desired_hash
            files_copied += 1
            if is_txt:
                converted_count += 1
        except Exception:
            logger.exception("Error writing %s", target_norm_rel)

    if manifest is not None and not dry_run:
        manifest.save()

    return ObsidianSyncResult(
        files_synced=files_copied,
        txt_converted=converted_count,
        files_unchanged=unchanged_count,
        conflicts=conflict_count,
    )


def export_notes_to_obsidian(
    settings: Settings, synced_files: Optional[Sequence[str]] = None
) -> ObsidianSyncResult:
    """Export notes using the Obsidian settings, filtering by data-folder-relative paths."""
    if not settings.obsidian_path:
        raise ValueError("obsidian_path is required to export notes to Obsidian")
    manifest = load_manifest(settings)
    return sync_to_obsidian(
        notes_folder=settings.notes_folder,
        obsidian_path=settings.obsidian_path,
        obsidian_folder=settings.obsidian_folder,
        synced_files=synced_files,
        synced_root=settings.data_folder,
        manifest=manifest,
        model_id=settings.image_llm_model,
        dry_run=settings.dry_run,
    )
