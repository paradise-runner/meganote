import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

from src.config import Settings
from src.utilities import normalize_file_name, relative_match_key

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ObsidianSyncResult:
    files_synced: int
    txt_converted: int


def convert_txt_to_markdown(txt_file_path: str, markdown_file_path: str) -> str:
    """Copy a .txt file's contents to a .md file path atomically."""
    content = Path(txt_file_path).read_text(encoding="utf-8")
    target = Path(markdown_file_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_target = target.with_suffix(target.suffix + ".tmp")
    temp_target.write_text(content, encoding="utf-8")
    os.replace(temp_target, target)
    return markdown_file_path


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


def sync_to_obsidian(
    notes_folder: str,
    obsidian_path: str,
    obsidian_folder: str = "Supernote",
    synced_files: Optional[Sequence[str]] = None,
    synced_root: Optional[str] = None,
) -> ObsidianSyncResult:
    """Sync notes into an Obsidian vault, preserving folder structure."""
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
    synced_rel_paths: set[str] = set()

    for md_file in markdown_files:
        rel_path = os.path.relpath(md_file, notes_folder)
        target_file = os.path.join(target_folder, rel_path)
        os.makedirs(os.path.dirname(target_file), exist_ok=True)
        try:
            shutil.copy2(md_file, target_file)
            synced_rel_paths.add(rel_path)
            files_copied += 1
        except Exception:
            logger.exception("Error copying %s", rel_path)

    for txt_file in txt_files:
        rel_path = os.path.relpath(txt_file, notes_folder)
        target_rel_path = os.path.splitext(rel_path)[0] + ".md"
        if target_rel_path in synced_rel_paths:
            continue  # existing markdown for this note already wins
        target_file = os.path.join(target_folder, target_rel_path)
        try:
            convert_txt_to_markdown(txt_file, target_file)
            synced_rel_paths.add(target_rel_path)
            converted_count += 1
            files_copied += 1
        except Exception:
            logger.exception("Error converting %s", rel_path)

    return ObsidianSyncResult(files_synced=files_copied, txt_converted=converted_count)


def export_notes_to_obsidian(
    settings: Settings, synced_files: Optional[Sequence[str]] = None
) -> ObsidianSyncResult:
    """Export notes using the Obsidian settings, filtering by data-folder-relative paths."""
    if not settings.obsidian_path:
        raise ValueError("obsidian_path is required to export notes to Obsidian")
    return sync_to_obsidian(
        notes_folder=settings.notes_folder,
        obsidian_path=settings.obsidian_path,
        obsidian_folder=settings.obsidian_folder,
        synced_files=synced_files,
        synced_root=settings.data_folder,
    )
