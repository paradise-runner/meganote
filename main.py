import argparse
import logging
from typing import Optional, Sequence

from src.config import (
    DEFAULT_IMAGE_LLM_MODEL,
    DEFAULT_SUPERNOTE_IP,
    DEFAULT_SUPERNOTE_PORT,
    Settings,
)
from src.obsidian import export_notes_to_obsidian
from src.supernote import (
    convert_notes_to_png,
    refresh_local_from_supernote,
)
from src.sync import process_synced_files_from_supernote
from src.text_extraction import (
    ModelEvalResult,
    extract_text_from_images,
    test_llm_image_eval,
)
from src.utilities import show_diff
from src.watch import watch_for_supernote


def print_eval_results(results: Sequence[ModelEvalResult], debug: bool = False) -> None:
    for result in results:
        if result.passed:
            print(f"✅✅✅ {result.model_id} passed the test! ✅✅✅")
        else:
            print(f"❌❌❌ {result.model_id} failed the test! ❌❌❌")

    print("\n")
    for result in results:
        if result.passed:
            print(
                f"✅ Model: {result.model_id} had a 100% similarity to the expected text."
            )
            continue
        similarity = result.similarity
        if similarity < 80:
            emoji = "❌"
        elif similarity < 90:
            emoji = "⚠️"
        elif similarity < 95:
            emoji = "⚡"
        elif similarity < 98:
            emoji = "⭐"
        else:
            emoji = "🔍"
        print(
            f"{emoji} Model: {result.model_id} had a {similarity:.2f}% similarity to the expected text."
        )
        if debug:
            show_diff(result.expected, result.actual)


def parse_ignore_dirs(raw: str) -> tuple[str, ...]:
    if not raw:
        return ()
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Process Supernote data and perform operations."
    )
    parser.add_argument(
        "--fresh-data",
        action="store_true",
        help="Fetch fresh data from Supernote",
    )
    parser.add_argument(
        "--operation",
        choices=[
            "extract",
            "test-img",
            "sync",
            "pull",
            "note-to-png",
            "watch",
            "obsidian",
        ],
        default="",
        help="""Operation to perform on either one, synced files (new/updated notes) or all files. 
        \"extract\" will extract text from images,
        \"test-img\" will test the LLM image evaluation,
        \"sync\" will sync the files from the supernote and generate metadata for all files,
        \"pull\" will pull the files from the supernote,
        \"note-to-png\" will convert notes to PNG format,
        \"watch\" will continuously monitor for Supernote and sync when available,
        \"obsidian\" will sync notes to an Obsidian vault, convert .txt files to markdown, and preserve folder structure.""",
    )
    parser.add_argument(
        "--file",
        type=str,
        default="",
        help="File to process (for testing purposes)",
    )
    parser.add_argument(
        "--ignore-dirs",
        type=str,
        default="Work",
        help="Comma-separated list of directories to ignore during operations (e.g. 'Work')",
    )
    parser.add_argument(
        "--image-llm-model",
        type=str,
        default=DEFAULT_IMAGE_LLM_MODEL,
        help="LLM model for text extraction from images",
    )
    parser.add_argument(
        "--supernote-ip",
        type=str,
        default=DEFAULT_SUPERNOTE_IP,
        help=f"IP address of the Supernote device (default: {DEFAULT_SUPERNOTE_IP})",
    )
    parser.add_argument(
        "--supernote-port",
        type=int,
        default=DEFAULT_SUPERNOTE_PORT,
        help=f"Port number of the Supernote device (default: {DEFAULT_SUPERNOTE_PORT})",
    )
    parser.add_argument(
        "--delay-hours",
        type=float,
        default=1.0,
        help="Hours to wait between sync operations in watch mode (default: 1.0)",
    )
    parser.add_argument(
        "--check-interval",
        type=int,
        default=60,
        help="Seconds between checking for Supernote availability in watch mode (default: 60)",
    )
    parser.add_argument(
        "--obsidian-path",
        type=str,
        default="",
        help="Path to the Obsidian vault for syncing notes",
    )
    parser.add_argument(
        "--obsidian-folder",
        type=str,
        default="Supernote",
        help="Name of the folder to create in the Obsidian vault for synced notes (default: 'Supernote')",
    )
    return parser


def cli() -> None:
    args = build_parser().parse_args()

    settings = Settings(
        image_llm_model=args.image_llm_model,
        supernote_ip=args.supernote_ip,
        supernote_port=args.supernote_port,
        ignore_dirs=parse_ignore_dirs(args.ignore_dirs),
        delay_hours=args.delay_hours,
        check_interval=args.check_interval,
        obsidian_path=args.obsidian_path,
        obsidian_folder=args.obsidian_folder,
    )

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
    )

    synced_files: Optional[list[str]] = None
    if args.fresh_data:
        if args.operation in ["sync", "pull"]:
            print(
                "Syncing happens automatically on either sync or pull, no need to use --fresh-data."
            )
        else:
            synced_files = refresh_local_from_supernote(settings)

    if args.file:
        synced_files = [args.file]

    if not args.operation:
        print("Please specify an operation using --operation.")
        return

    if args.operation == "test-img":
        results = test_llm_image_eval(
            settings,
            image_eval_llms=[settings.image_llm_model],
            test_image=args.file or None,
        )
        print_eval_results(results, debug=True)
    elif args.operation == "extract":
        extract_text_from_images(settings, synced_files=synced_files)
    elif args.operation == "sync":
        synced_files = process_synced_files_from_supernote(settings)
        if settings.obsidian_path:
            result = export_notes_to_obsidian(settings, synced_files)
            print(
                f"Synced {result.files_synced} notes to Obsidian vault at "
                f"'{settings.obsidian_path}/{settings.obsidian_folder}'"
            )
    elif args.operation == "pull":
        synced_files = refresh_local_from_supernote(settings)
        print(f"Pulled {len(synced_files)} files from the Supernote.")
    elif args.operation == "watch":
        print(
            f"Starting watch service for Supernote at {settings.supernote_ip}:{settings.supernote_port}"
        )
        print(
            f"Sync delay set to {settings.delay_hours} hours, check interval {settings.check_interval} seconds"
        )
        watch_for_supernote(settings)
    elif args.operation == "note-to-png":
        convert_notes_to_png(
            input_folder=settings.data_folder,
            output_folder=settings.images_folder,
            synced_files=synced_files,
        )
    elif args.operation == "obsidian":
        if not settings.obsidian_path:
            print("Error: --obsidian-path is required for the obsidian operation")
            return
        result = export_notes_to_obsidian(settings, synced_files)
        print(
            f"Synced {result.files_synced} notes to Obsidian vault at "
            f"'{settings.obsidian_path}/{settings.obsidian_folder}'"
        )
        print(f"Converted {result.txt_converted} text files to markdown format")
    else:
        print(f"Unknown operation: {args.operation}")
        raise ValueError(f"Unknown operation: {args.operation}")


if __name__ == "__main__":
    cli()
