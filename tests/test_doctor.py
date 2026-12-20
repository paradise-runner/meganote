from pathlib import Path
from types import SimpleNamespace

import pytest

from meganote import doctor
from meganote.cli import build_parser, format_extraction_summary
from meganote.config import Settings
from meganote.text_extraction import ExtractionResult, ExtractionStats


def test_run_doctor_reports_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    settings = Settings(
        data_folder=str(tmp_path / "data"),
        images_folder=str(tmp_path / "images"),
        notes_folder=str(tmp_path / "notes"),
        state_file=str(tmp_path / "state.json"),
        obsidian_path=str(vault),
    )
    monkeypatch.setattr(
        doctor, "get_llm_model", lambda model_id: SimpleNamespace(needs_key=None)
    )
    monkeypatch.setattr(doctor, "is_supernote_available", lambda ip, port: True)

    checks = doctor.run_doctor(settings)
    assert all(check.ok for check in checks)
    assert "✅" in doctor.format_checks(checks)


def test_run_doctor_flags_missing_obsidian_and_offline_device(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(
        state_file=str(tmp_path / "state.json"),
        obsidian_path=str(tmp_path / "missing-vault"),
    )
    monkeypatch.setattr(
        doctor, "get_llm_model", lambda model_id: SimpleNamespace(needs_key=None)
    )
    monkeypatch.setattr(doctor, "is_supernote_available", lambda ip, port: False)

    checks = {check.name: check for check in doctor.run_doctor(settings)}
    assert checks["obsidian"].ok is False
    assert checks["supernote"].ok is False


def test_doctor_parser_accepts_skip_device() -> None:
    args = build_parser().parse_args(["doctor", "--skip-device"])
    assert args.command == "doctor"
    assert args.skip_device is True


def test_format_extraction_summary() -> None:
    result = ExtractionResult(
        stats=ExtractionStats(
            notes=3,
            pages=5,
            extracted=4,
            skipped=1,
            failed=0,
            input_tokens=100,
            output_tokens=20,
            cost_usd=0.02,
        )
    )
    summary = format_extraction_summary(result)
    assert "3 notes" in summary
    assert "5 pages" in summary
    assert "$0.0200" in summary
