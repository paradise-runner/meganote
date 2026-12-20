from src.config import Settings
from src.supernote import refresh_local_from_supernote
from src.text_extraction import extract_text_from_images


def process_synced_files_from_supernote(settings: Settings) -> list[str]:
    synced_files = refresh_local_from_supernote(settings)
    extract_text_from_images(settings, synced_files=synced_files)
    return synced_files
