from pathlib import Path

import pytest

from meganote.cli import build_parser, resolve_settings
from meganote.config import (
    Settings,
    apply_data_dir,
    estimate_cost,
    load_config_file,
)


def test_load_config_file_parses_keys_and_ignore_dirs(tmp_path: Path) -> None:
    config = tmp_path / "meganote.toml"
    config.write_text(
        'image_llm_model = "deepseek-flash"\n'
        'ignore_dirs = "Work, Private"\n'
        "max_workers = 2\n"
    )
    data = load_config_file(str(config))
    assert data["image_llm_model"] == "deepseek-flash"
    assert data["ignore_dirs"] == ("Work", "Private")
    assert data["max_workers"] == 2


def test_load_config_file_rejects_unknown_keys(tmp_path: Path) -> None:
    config = tmp_path / "meganote.toml"
    config.write_text('typo_key = "x"\n')
    with pytest.raises(ValueError):
        load_config_file(str(config))


def test_apply_data_dir_moves_folders_and_state(tmp_path: Path) -> None:
    settings = apply_data_dir(Settings(), str(tmp_path))
    assert settings.data_folder == str(tmp_path / "data")
    assert settings.images_folder == str(tmp_path / "images")
    assert settings.notes_folder == str(tmp_path / "notes")
    assert settings.state_file == str(tmp_path / ".meganote_state.json")


def test_resolve_settings_precedence(tmp_path: Path) -> None:
    config = tmp_path / "meganote.toml"
    config.write_text(
        'image_llm_model = "config-model"\nmax_workers = 2\nobsidian_folder = "Notes"\n'
    )
    args = build_parser().parse_args(
        [
            "sync",
            "--config",
            str(config),
            "--image-llm-model",
            "cli-model",
        ]
    )
    settings = resolve_settings(args)
    assert settings.image_llm_model == "cli-model"
    assert settings.max_workers == 2
    assert settings.obsidian_folder == "Notes"


def test_estimate_cost_known_and_unknown_models() -> None:
    assert estimate_cost("deepseek-flash", 1_000_000, 1_000_000) == pytest.approx(1.5)
    assert estimate_cost("unknown-model", 10, 10) is None
