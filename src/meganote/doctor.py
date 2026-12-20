import os
from dataclasses import dataclass

from meganote.config import Settings
from meganote.llm_utils import get_llm_model
from meganote.state import load_manifest
from meganote.watch import is_supernote_available


@dataclass(frozen=True)
class DoctorCheck:
    name: str
    ok: bool
    detail: str = ""


def _check_writable(name: str, path: str) -> DoctorCheck:
    if os.path.exists(path):
        if not os.path.isdir(path):
            return DoctorCheck(name, False, f"{path} exists but is not a directory")
        writable = os.access(path, os.W_OK)
        return DoctorCheck(
            name, writable, f"{path} is {'writable' if writable else 'not writable'}"
        )
    parent = os.path.dirname(path) or "."
    while parent and not os.path.exists(parent) and os.path.dirname(parent) != parent:
        parent = os.path.dirname(parent)
    writable = os.access(parent or ".", os.W_OK)
    return DoctorCheck(
        name,
        writable,
        f"{path} does not exist; parent {parent or '.'} is "
        f"{'writable' if writable else 'not writable'}",
    )


def _check_model(settings: Settings) -> DoctorCheck:
    try:
        model = get_llm_model(settings.image_llm_model)
    except Exception as e:
        return DoctorCheck("model", False, str(e))
    needs_key = getattr(model, "needs_key", None)
    if needs_key:
        try:
            model.get_key()
        except Exception as e:
            return DoctorCheck(
                "model",
                False,
                f"model '{settings.image_llm_model}' has no API key: {e}",
            )
    return DoctorCheck("model", True, f"model '{settings.image_llm_model}' is ready")


def _check_state(settings: Settings) -> DoctorCheck:
    try:
        load_manifest(settings)
    except Exception as e:
        return DoctorCheck("state", False, str(e))
    if not settings.state_file:
        return DoctorCheck("state", True, "state file disabled")
    parent = os.path.dirname(settings.state_file) or "."
    writable = os.access(parent if os.path.exists(parent) else ".", os.W_OK)
    return DoctorCheck(
        "state",
        writable,
        f"{settings.state_file} is {'writable' if writable else 'not writable'}",
    )


def _check_obsidian(settings: Settings) -> DoctorCheck:
    if not settings.obsidian_path:
        return DoctorCheck("obsidian", True, "not configured")
    exists = os.path.isdir(settings.obsidian_path)
    return DoctorCheck(
        "obsidian",
        exists,
        f"{settings.obsidian_path} is "
        f"{'available' if exists else 'missing or not a directory'}",
    )


def run_doctor(
    settings: Settings,
    check_device: bool = True,
    check_model: bool = True,
) -> list[DoctorCheck]:
    checks: list[DoctorCheck] = [
        _check_writable("data folder", settings.data_folder),
        _check_writable("images folder", settings.images_folder),
        _check_writable("notes folder", settings.notes_folder),
        _check_state(settings),
        _check_obsidian(settings),
    ]
    if check_model:
        checks.append(_check_model(settings))
    if check_device:
        available = is_supernote_available(
            settings.supernote_ip, settings.supernote_port
        )
        checks.append(
            DoctorCheck(
                "supernote",
                available,
                f"{settings.supernote_ip}:{settings.supernote_port} is "
                f"{'reachable' if available else 'not reachable'}",
            )
        )
    return checks


def format_checks(checks: list[DoctorCheck]) -> str:
    lines = []
    for check in checks:
        icon = "✅" if check.ok else "❌"
        lines.append(f"{icon} {check.name}: {check.detail}")
    return "\n".join(lines)
