import logging
import socket
import time

from src.config import DEFAULT_SUPERNOTE_IP, DEFAULT_SUPERNOTE_PORT, Settings
from src.obsidian import export_notes_to_obsidian
from src.sync import process_synced_files_from_supernote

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
                    synced_files = process_synced_files_from_supernote(settings)
                    if synced_files:
                        logger.info("Successfully synced %s files.", len(synced_files))
                    else:
                        logger.info("Sync completed. No new or updated files found.")
                    if settings.obsidian_path:
                        result = export_notes_to_obsidian(settings, synced_files)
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
