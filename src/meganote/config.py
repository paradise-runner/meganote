import os
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Optional

DEFAULT_SUPERNOTE_IP = "192.168.1.139"
DEFAULT_SUPERNOTE_PORT = 8089
DEFAULT_IMAGE_LLM_MODEL = "deepseek-flash"
DEFAULT_RATE_LIMIT_DELAY_SECONDS = 30
DEFAULT_HTTP_TIMEOUT_SECONDS = 30
DEFAULT_STATE_FILE = ".meganote_state.json"
DEFAULT_GOLDEN_DIR = "golden"
DEFAULT_MAX_CER = 0.15
DEFAULT_MAX_WER = 0.15
EXTRACTION_PROMPT = "extract text from the handwriting and only return the text"

# USD per million tokens, used for run cost estimates and --max-cost.
MODEL_PRICES_PER_MILLION: dict[str, dict[str, float]] = {
    "deepseek-flash": {"input": 0.3, "output": 1.2},
    "deepseek-v4-pro": {"input": 1.32, "output": 3.96},
}


@dataclass(frozen=True)
class Settings:
    data_folder: str = "data"
    images_folder: str = "images"
    notes_folder: str = "notes"
    test_images_folder: str = "test_images"
    eval_folder: str = "llm_roundtable"
    test_text_file: str = "test_text_file.txt"
    golden_dir: str = DEFAULT_GOLDEN_DIR
    image_llm_model: str = DEFAULT_IMAGE_LLM_MODEL
    supernote_ip: str = DEFAULT_SUPERNOTE_IP
    supernote_port: int = DEFAULT_SUPERNOTE_PORT
    ignore_dirs: tuple[str, ...] = ()
    delay_hours: float = 1.0
    check_interval: int = 60
    obsidian_path: str = ""
    obsidian_folder: str = "Supernote"
    state_file: str = DEFAULT_STATE_FILE
    force: bool = False
    dry_run: bool = False
    max_cost: Optional[float] = None
    max_workers: int = 4
    max_cer: float = DEFAULT_MAX_CER
    max_wer: float = DEFAULT_MAX_WER


def load_config_file(path: str) -> dict[str, Any]:
    """Load a TOML config file; accepts top-level keys or a [meganote] table."""
    config_path = Path(path)
    with config_path.open("rb") as file:
        document = tomllib.load(file)
    table = document.get("meganote", document)
    if not isinstance(table, dict):
        raise ValueError(f"Config file {path} must contain a TOML table")
    valid_fields = set(Settings.__dataclass_fields__)
    unknown = sorted(set(table) - valid_fields)
    if unknown:
        raise ValueError(f"Unknown config keys in {path}: {', '.join(unknown)}")
    result: dict[str, Any] = {}
    for key, value in table.items():
        if key == "ignore_dirs":
            if isinstance(value, str):
                value = [part.strip() for part in value.split(",") if part.strip()]
            result[key] = tuple(value)
        else:
            result[key] = value
    return result


def apply_data_dir(settings: Settings, data_dir: str) -> Settings:
    """Resolve data/images/notes folders and default state file under data_dir."""
    base = Path(data_dir)
    state_file = settings.state_file
    if state_file == DEFAULT_STATE_FILE:
        state_file = str(base / DEFAULT_STATE_FILE)
    return replace(
        settings,
        data_folder=str(base / "data"),
        images_folder=str(base / "images"),
        notes_folder=str(base / "notes"),
        state_file=state_file,
    )


def estimate_cost(
    model_id: str, input_tokens: int, output_tokens: int
) -> Optional[float]:
    """Return estimated USD cost for a model call, or None if pricing is unknown."""
    price = MODEL_PRICES_PER_MILLION.get(model_id)
    if price is None:
        return None
    return (input_tokens * price["input"] + output_tokens * price["output"]) / 1_000_000


def default_config_path() -> str:
    """Return meganote.toml in the current directory if it exists."""
    candidate = "meganote.toml"
    return candidate if os.path.exists(candidate) else ""
