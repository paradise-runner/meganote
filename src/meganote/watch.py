import logging
import socket
import time

from meganote.config import DEFAULT_SUPERNOTE_IP, DEFAULT_SUPERNOTE_PORT, Settings
from meganote.obsidian import export_notes_to_obsidian
from meganote.sync import process_synced_files_from_supernote

logger = logging.getLogger("meganote.watch")


def is_supernote_available(
    ip: str = DEFAULT_SUPERNOTE_IP,
    port: int = DEFAULT_SUPERNOTE_PORT,
    timeout: float = 1,
) -> bool:
    """Check if Supernote is available on the network."""
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def watch_for_supernote(settings: Settings) -> None:
    """Watch for the Supernote device and sync when available."""
    last_sync_time = 0.0
    delay_seconds = settings.delay_hours * 3600

    logger.info("Starting Supernote watcher service")
    logger.info(
        "IP: %s, Port: %s, Sync delay: %s hours",
        settings.supernote_ip,
        settings.supernote_port,
        settings.delay_hours,
    )
    if settings.ignore_dirs:
        logger.info("Ignoring directories: %s", ", ".join(settings.ignore_dirs))

    while True:
        current_time = time.time()

        if is_supernote_available(settings.supernote_ip, settings.supernote_port):
            if current_time - last_sync_time > delay_seconds:
                logger.info("Supernote detected on network. Starting sync process...")
                try:
                    outcome = process_synced_files_from_supernote(settings)
                    if outcome.synced_files:
                        logger.info(
                            "Successfully synced %s files.",
                            len(outcome.synced_files),
                        )
                    else:
                        logger.info("Sync completed. No new or updated files found.")
                    stats = outcome.extraction.stats
                    logger.info(
                        "Extraction: %s notes, %s pages, %s extracted, %s skipped, "
                        "%s failed",
                        stats.notes,
                        stats.pages,
                        stats.extracted,
                        stats.skipped,
                        stats.failed,
                    )
                    if settings.obsidian_path:
                        result = export_notes_to_obsidian(
                            settings, outcome.synced_files
                        )
                        logger.info(
                            "Exported %s notes to Obsidian.", result.files_synced
                        )
                    last_sync_time = time.time()
                except Exception:
                    logger.exception("Error during sync process")
            else:
                logger.debug(
                    "Supernote available but waiting for delay period to complete."
                )
        else:
            logger.debug("Supernote not detected on network.")

        time.sleep(settings.check_interval)
