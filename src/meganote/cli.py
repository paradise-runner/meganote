import argparse
import logging
import sys
from typing import Any, Optional, Sequence

from meganote import __version__
from meganote.config import (
    Settings,
    apply_data_dir,
    default_config_path,
    load_config_file,
)
from meganote.doctor import format_checks, run_doctor
from meganote.errors import MeganoteError
from meganote.eval import ModelEvalResult, run_eval
from meganote.obsidian import export_notes_to_obsidian
from meganote.supernote import (
    convert_notes_to_png,
    refresh_local_from_supernote,
)
from meganote.sync import process_synced_files_from_supernote
from meganote.text_extraction import (
    ExtractionResult,
    extract_text_from_images,
)
from meganote.utilities import show_diff
from meganote.watch import watch_for_supernote

logger = logging.getLogger("meganote.cli")


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", default=None, help="Path to a TOML config file")
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Base directory containing data/, images/, notes/, and state",
    )
    parser.add_argument("--state-file", default=None, help="Path to the state manifest")
    parser.add_argument(
        "--image-llm-model",
        default=None,
        help="LLM model for text extraction from images",
    )
    parser.add_argument("--supernote-ip", default=None, help="Supernote device IP")
    parser.add_argument(
        "--supernote-port", type=int, default=None, help="Supernote device port"
    )
    parser.add_argument(
        "--ignore-dirs",
        default=None,
        help="Comma-separated list of directories to ignore (e.g. 'Work')",
    )
    parser.add_argument(
        "--delay-hours",
        type=float,
        default=None,
        help="Hours to wait between sync operations in watch mode",
    )
    parser.add_argument(
        "--check-interval",
        type=int,
        default=None,
        help="Seconds between checking for Supernote availability in watch mode",
    )
    parser.add_argument(
        "--obsidian-path",
        default=None,
        help="Path to the Obsidian vault for syncing notes",
    )
    parser.add_argument(
        "--obsidian-folder",
        default=None,
        help="Folder inside the Obsidian vault (default: Supernote)",
    )
    parser.add_argument("--force", action="store_true", default=None)
    parser.add_argument("--dry-run", action="store_true", default=None)
    parser.add_argument(
        "--max-cost",
        type=float,
        default=None,
        help="Stop extraction when estimated cost reaches this USD amount",
    )
    parser.add_argument(
        "--workers",
        dest="max_workers",
        type=int,
        default=None,
        help="Concurrent extraction workers (default: 4)",
    )
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    parser.add_argument("--quiet", action="store_true", help="Only log warnings/errors")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="meganote",
        description="Sync Supernote handwritten notes and extract text with LLMs.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add(name: str, help_text: str, **kwargs: Any) -> argparse.ArgumentParser:
        sub = subparsers.add_parser(name, help=help_text, **kwargs)
        _add_common(sub)
        return sub

    sync = add("sync", "Sync notes, extract text, and optionally export to Obsidian")
    sync.add_argument("--fresh-data", action="store_true", help=argparse.SUPPRESS)

    add("pull", "Download notes from Supernote and convert to PNG")

    extract = add("extract", "Extract text from local images")
    extract.add_argument("--file", default=None, help="Limit to one note/image")
    extract.add_argument(
        "--fresh-data",
        action="store_true",
        help="Refresh from Supernote before extracting",
    )

    note_to_png = add("note-to-png", "Convert .note files to PNG")
    note_to_png.add_argument("--file", default=None, help="Limit to one note")
    note_to_png.add_argument(
        "--fresh-data",
        action="store_true",
        help="Refresh from Supernote before converting",
    )

    obsidian = add("obsidian", "Export extracted notes to an Obsidian vault")
    obsidian.add_argument("--file", default=None, help="Limit to one note")
    obsidian.add_argument(
        "--fresh-data",
        action="store_true",
        help="Refresh from Supernote before exporting",
    )

    eval_parser = add("eval", "Evaluate models on the golden dataset")
    eval_parser.add_argument(
        "--models",
        default=None,
        help="Comma-separated model IDs (default: configured model)",
    )
    eval_parser.add_argument(
        "--offline",
        action="store_true",
        help="Score committed baseline outputs instead of calling models",
    )
    eval_parser.add_argument(
        "--save-baseline",
        action="store_true",
        help="Save live outputs as the committed baseline",
    )
    eval_parser.add_argument("--max-cer", type=float, default=None)
    eval_parser.add_argument("--max-wer", type=float, default=None)

    add("watch", "Watch for Supernote and sync when available")

    doctor = add("doctor", "Check configuration, model access, and device reachability")
    doctor.add_argument(
        "--skip-device", action="store_true", help="Do not check Supernote reachability"
    )
    return parser


def _parse_ignore_dirs(raw: Any) -> tuple[str, ...]:
    if not raw:
        return ()
    if isinstance(raw, str):
        return tuple(part.strip() for part in raw.split(",") if part.strip())
    return tuple(str(part) for part in raw)


def resolve_settings(args: argparse.Namespace) -> Settings:
    defaults = Settings()
    config_path = args.config or default_config_path()
    config_data = load_config_file(config_path) if config_path else {}
    kwargs: dict[str, Any] = {}
    for field_name in Settings.__dataclass_fields__:
        cli_value = getattr(args, field_name, None)
        if cli_value is not None:
            kwargs[field_name] = cli_value
        elif field_name in config_data:
            kwargs[field_name] = config_data[field_name]
        else:
            kwargs[field_name] = getattr(defaults, field_name)
    kwargs["ignore_dirs"] = _parse_ignore_dirs(kwargs.get("ignore_dirs"))
    settings = Settings(**kwargs)
    if getattr(args, "data_dir", None):
        settings = apply_data_dir(settings, args.data_dir)
    return settings


def format_extraction_summary(result: ExtractionResult) -> str:
    stats = result.stats
    cost = f"~${stats.cost_usd:.4f}" if stats.cost_usd is not None else "cost unknown"
    return (
        f"{stats.notes} notes, {stats.pages} pages: {stats.extracted} extracted, "
        f"{stats.skipped} skipped, {stats.failed} failed; "
        f"{stats.input_tokens} input / {stats.output_tokens} output tokens; {cost}"
    )


def print_eval_results(results: Sequence[ModelEvalResult], debug: bool = False) -> None:
    for result in results:
        icon = "✅" if result.passed else "❌"
        print(
            f"{icon} {result.model_id} [{result.case_name}] "
            f"CER {result.cer:.1%} WER {result.wer:.1%} "
            f"similarity {result.similarity:.2f}%"
        )
        if debug and not result.passed:
            show_diff(result.expected, result.actual)


def _synced_filter(args: argparse.Namespace, settings: Settings) -> Optional[list[str]]:
    if getattr(args, "fresh_data", False):
        return refresh_local_from_supernote(settings)
    if getattr(args, "file", None):
        return [args.file]
    return None


def dispatch(args: argparse.Namespace, settings: Settings) -> int:
    if args.command == "sync":
        if getattr(args, "fresh_data", False):
            print("Sync fetches fresh data automatically; ignoring --fresh-data.")
        outcome = process_synced_files_from_supernote(settings)
        print(format_extraction_summary(outcome.extraction))
        if settings.obsidian_path:
            result = export_notes_to_obsidian(settings, outcome.synced_files)
            print(
                f"Synced {result.files_synced} notes to Obsidian vault at "
                f"'{settings.obsidian_path}/{settings.obsidian_folder}'"
                f" ({result.conflicts} conflicts)"
            )
        return 1 if outcome.extraction.failures else 0

    if args.command == "pull":
        synced_files = refresh_local_from_supernote(settings)
        print(f"Pulled {len(synced_files)} files from the Supernote.")
        return 0

    if args.command == "extract":
        synced_files = _synced_filter(args, settings)
        result = extract_text_from_images(settings, synced_files=synced_files)
        print(format_extraction_summary(result))
        return 1 if result.failures else 0

    if args.command == "note-to-png":
        synced_files = _synced_filter(args, settings)
        converted = convert_notes_to_png(
            input_folder=settings.data_folder,
            output_folder=settings.images_folder,
            synced_files=synced_files,
        )
        print(f"Converted {len(converted)} notes to PNG.")
        return 0

    if args.command == "obsidian":
        if not settings.obsidian_path:
            print("Error: --obsidian-path is required for the obsidian operation")
            return 1
        synced_files = _synced_filter(args, settings)
        result = export_notes_to_obsidian(settings, synced_files)
        print(
            f"Synced {result.files_synced} notes to Obsidian vault at "
            f"'{settings.obsidian_path}/{settings.obsidian_folder}'"
        )
        print(
            f"Converted {result.txt_converted} text files to markdown format "
            f"({result.files_unchanged} unchanged, {result.conflicts} conflicts)"
        )
        return 0

    if args.command == "eval":
        models = (
            [part.strip() for part in args.models.split(",") if part.strip()]
            if args.models
            else [settings.image_llm_model]
        )
        results = run_eval(
            settings,
            models,
            offline=args.offline,
            save_baseline=args.save_baseline,
        )
        print_eval_results(results, debug=not args.offline)
        return 0 if all(result.passed for result in results) else 1

    if args.command == "watch":
        print(
            f"Starting watch service for Supernote at "
            f"{settings.supernote_ip}:{settings.supernote_port}"
        )
        print(
            f"Sync delay set to {settings.delay_hours} hours, "
            f"check interval {settings.check_interval} seconds"
        )
        watch_for_supernote(settings)
        return 0

    if args.command == "doctor":
        checks = run_doctor(settings, check_device=not args.skip_device)
        print(format_checks(checks))
        return 0 if all(check.ok for check in checks) else 1

    print(f"Unknown command: {args.command}")
    return 1


def cli(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    level = logging.INFO
    if getattr(args, "verbose", False):
        level = logging.DEBUG
    elif getattr(args, "quiet", False):
        level = logging.WARNING
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(levelname)s - %(message)s",
        force=True,
    )
    try:
        settings = resolve_settings(args)
        return dispatch(args, settings)
    except (MeganoteError, FileNotFoundError, ValueError, OSError) as e:
        logger.error("%s", e)
        return 1


def main() -> None:
    sys.exit(cli())
