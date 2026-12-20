from dataclasses import dataclass

from meganote.config import Settings
from meganote.supernote import refresh_local_from_supernote
from meganote.text_extraction import (
    ExtractionResult,
    extract_text_from_images,
)


@dataclass
class SyncOutcome:
    synced_files: list[str]
    extraction: ExtractionResult


def process_synced_files_from_supernote(settings: Settings) -> SyncOutcome:
    synced_files = refresh_local_from_supernote(settings)
    extraction = extract_text_from_images(settings, synced_files=synced_files)
    return SyncOutcome(synced_files=synced_files, extraction=extraction)
