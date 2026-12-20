import difflib
import logging
import os
import re
from dataclasses import dataclass
from typing import Optional, Sequence

logger = logging.getLogger(__name__)


def similarity_percent(string1: str, string2: str) -> float:
    """Return the similarity percentage between two strings."""
    seq_matcher = difflib.SequenceMatcher(None, string1, string2)
    diff_ratio = seq_matcher.ratio()
    return diff_ratio * 100


def show_diff(string1: str, string2: str, display_percent: bool = False) -> None:
    lines1 = string1.splitlines()
    lines2 = string2.splitlines()

    differ = difflib.Differ()
    diff = differ.compare(lines1, lines2)

    for line in diff:
        if line.startswith("- "):
            print(f"\033[31m{line}\033[0m")  # Red for removals
        elif line.startswith("+ "):
            print(f"\033[32m{line}\033[0m")  # Green for additions
        elif line.startswith("? "):
            print(f"\033[33m{line}\033[0m")  # Yellow for hints
        else:
            print(line)

    if display_percent:
        print(f"Similarity: {similarity_percent(string1, string2):.2f}%")


def clean_text(text: str, newline_replacement: bool = True) -> str:
    text = text.lower()
    first_line = text.split("\n", 1)[0]
    if "extract" in first_line:
        # remove the first line if it contains "extract"
        parts = text.split("\n", 1)
        if len(parts) == 1:
            logger.warning("Text is likely a blank page: %s", text)
            text = ""
        else:
            text = parts[1]

    if newline_replacement:
        text = re.sub(r"\n+", " ", text)

    text = text.strip()
    text = re.sub(r"^['\"”]|['\"”]$", "", text)
    text = re.sub(r"^```text|```$", "", text)
    text = text.strip()

    if newline_replacement:
        text = re.sub(r"\s+", " ", text)
    else:
        text = re.sub(r"[^\S\n]+", " ", text)
        text = "\n".join(line.strip() for line in text.split("\n")).strip()
    if re.match(
        r"^(no text found|blank page|there is no text|the image appears to be blank)",
        text,
    ):
        return ""
    return text


@dataclass
class ConversionArgs:
    input: str
    output: str
    number: int = 0
    all: bool = False
    exclude_background: bool = False
    policy: str = "strict"


def normalize_file_name(file_name: str) -> str:
    """Normalize a file name by removing the extension and any trailing page number."""
    base_name = os.path.basename(os.path.splitext(file_name)[0])
    # Keep YYYYMMDD_HHMMSS timestamps intact; only strip the optional page suffix.
    timestamp_match = re.match(r"^((?:.*_)?\d{8}_\d{6})(?:_\d+)?$", base_name)
    if timestamp_match:
        return timestamp_match.group(1)
    return re.sub(r"_[0-9]+$", "", base_name)


def relative_match_key(path: str, root: str) -> str:
    """Return a folder-preserving key with page suffix and extension stripped."""
    rel_path = os.path.relpath(path, root)
    rel_dir, name = os.path.split(rel_path)
    normalized = normalize_file_name(name)
    if rel_dir in ("", "."):
        return normalized
    return os.path.normpath(os.path.join(rel_dir, normalized))


def filter_out_unsynced_files(
    folder: str,
    synced_files: Optional[Sequence[str]] = None,
    synced_root: Optional[str] = None,
) -> list[str]:
    found_files: list[str] = []

    for root, _, files in os.walk(folder):
        for file in files:
            found_files.append(os.path.join(root, file))

    if synced_files is None:
        return found_files

    if synced_root is None:
        found_synced_files = {normalize_file_name(file) for file in synced_files}
        return [
            file
            for file in found_files
            if normalize_file_name(file) in found_synced_files
        ]

    synced_keys = {relative_match_key(file, synced_root) for file in synced_files}
    return [
        file for file in found_files if relative_match_key(file, folder) in synced_keys
    ]
