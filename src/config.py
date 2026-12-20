from dataclasses import dataclass

DEFAULT_SUPERNOTE_IP = "192.168.1.139"
DEFAULT_SUPERNOTE_PORT = 8089
DEFAULT_IMAGE_LLM_MODEL = "deepseek-flash"
DEFAULT_RATE_LIMIT_DELAY_SECONDS = 30
DEFAULT_HTTP_TIMEOUT_SECONDS = 30


@dataclass(frozen=True)
class Settings:
    data_folder: str = "data"
    images_folder: str = "images"
    notes_folder: str = "notes"
    test_images_folder: str = "test_images"
    eval_folder: str = "llm_roundtable"
    test_text_file: str = "test_text_file.txt"
    image_llm_model: str = DEFAULT_IMAGE_LLM_MODEL
    supernote_ip: str = DEFAULT_SUPERNOTE_IP
    supernote_port: int = DEFAULT_SUPERNOTE_PORT
    ignore_dirs: tuple[str, ...] = ()
    delay_hours: float = 1.0
    check_interval: int = 60
    obsidian_path: str = ""
    obsidian_folder: str = "Supernote"
