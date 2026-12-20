import hashlib
import json
import os
from typing import Any, Optional

from meganote.errors import MeganoteError

MANIFEST_VERSION = 1


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(4096), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


class Manifest:
    """Persistent sync/extraction/export state stored as JSON."""

    def __init__(self, path: Optional[str] = None) -> None:
        self.path = path or ""
        self.notes: dict[str, dict[str, str]] = {}
        self.extractions: dict[str, dict[str, Any]] = {}
        self.exports: dict[str, str] = {}
        if self.path and os.path.exists(self.path):
            self._load()

    def _load(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, json.JSONDecodeError) as e:
            raise MeganoteError(f"Failed to read state file '{self.path}': {e}") from e
        if not isinstance(data, dict):
            raise MeganoteError(f"State file '{self.path}' is not a JSON object")
        notes = data.get("notes", {})
        extractions = data.get("extractions", {})
        exports = data.get("exports", {})
        if not isinstance(notes, dict) or not isinstance(extractions, dict):
            raise MeganoteError(f"State file '{self.path}' has invalid sections")
        if not isinstance(exports, dict):
            raise MeganoteError(f"State file '{self.path}' has invalid exports")
        self.notes = notes
        self.extractions = extractions
        self.exports = exports

    def save(self) -> None:
        if not self.path:
            return
        directory = os.path.dirname(self.path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        temp_path = self.path + ".tmp"
        payload = {
            "version": MANIFEST_VERSION,
            "notes": self.notes,
            "extractions": self.extractions,
            "exports": self.exports,
        }
        with open(temp_path, "w", encoding="utf-8") as file:
            json.dump(payload, file, indent=2, sort_keys=True)
        os.replace(temp_path, self.path)


def load_manifest(settings: Any) -> Manifest:
    state_file = getattr(settings, "state_file", "")
    return Manifest(state_file or None)
