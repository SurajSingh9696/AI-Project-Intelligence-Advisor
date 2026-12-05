import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from src.exceptions import ConfigurationError

SUPPORTED_FILE_EXTENSIONS = (".pdf", ".docx", ".csv", ".txt")


@dataclass(frozen=True)
class AppConfig:
    app_name: str
    project_root: Path
    uploads_dir: Path
    vector_store_dir: Path
    model_cache_dir: Path
    collection_name: str
    embedding_model_name: str
    chunk_size: int
    chunk_overlap: int
    default_top_k: int
    min_similarity_threshold: float
    max_file_size_mb: int
    log_level: str
    supported_extensions: tuple[str, ...] = SUPPORTED_FILE_EXTENSIONS

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024


def _read_int_env(variable_name: str, default_value: int) -> int:
    raw_value = os.getenv(variable_name)
    if raw_value is None or not raw_value.strip():
        return default_value
    try:
        return int(raw_value.strip())
    except ValueError as error:
        raise ConfigurationError(
            f"Configuration setting '{variable_name}' must be an integer."
        ) from error


def _read_float_env(variable_name: str, default_value: float) -> float:
    raw_value = os.getenv(variable_name)
    if raw_value is None or not raw_value.strip():
        return default_value
    try:
        return float(raw_value.strip())
    except ValueError as error:
        raise ConfigurationError(
            f"Configuration setting '{variable_name}' must be a number."
        ) from error


def _read_str_env(variable_name: str, default_value: str) -> str:
    raw_value = os.getenv(variable_name)
    if raw_value is None or not raw_value.strip():
        return default_value
    return raw_value.strip()


def load_config(project_root: Path | None = None, load_env_file: bool = True) -> AppConfig:
    resolved_root = (
        project_root.resolve()
        if project_root is not None
        else Path(__file__).resolve().parent.parent
    )

    if load_env_file:
        env_path = resolved_root / ".env"
        if env_path.is_file():
            load_dotenv(dotenv_path=env_path, override=False)

    app_name = _read_str_env("APP_NAME", "AI Project Intelligence & Risk Advisor")
    collection_name = _read_str_env("CHROMA_COLLECTION_NAME", "project_documents")
    embedding_model_name = _read_str_env("EMBEDDING_MODEL_NAME", "BAAI/bge-small-en-v1.5")
    chunk_size = _read_int_env("CHUNK_SIZE", 800)
    chunk_overlap = _read_int_env("CHUNK_OVERLAP", 150)
    default_top_k = _read_int_env("DEFAULT_TOP_K", 5)
    min_similarity_threshold = _read_float_env("MIN_SIMILARITY_THRESHOLD", 0.35)
    max_file_size_mb = _read_int_env("MAX_FILE_SIZE_MB", 25)
    log_level = _read_str_env("LOG_LEVEL", "INFO").upper()

    if chunk_size <= 0:
        raise ConfigurationError("CHUNK_SIZE must be greater than 0.")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ConfigurationError("CHUNK_OVERLAP must be at least 0 and smaller than CHUNK_SIZE.")
    if default_top_k <= 0:
        raise ConfigurationError("DEFAULT_TOP_K must be greater than 0.")
    if min_similarity_threshold < -1.0 or min_similarity_threshold > 1.0:
        raise ConfigurationError("MIN_SIMILARITY_THRESHOLD must be between -1.0 and 1.0.")
    if max_file_size_mb <= 0:
        raise ConfigurationError("MAX_FILE_SIZE_MB must be greater than 0.")

    data_dir = resolved_root / "data"
    return AppConfig(
        app_name=app_name,
        project_root=resolved_root,
        uploads_dir=data_dir / "uploads",
        vector_store_dir=data_dir / "vector_store",
        model_cache_dir=data_dir / "model_cache",
        collection_name=collection_name,
        embedding_model_name=embedding_model_name,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        default_top_k=default_top_k,
        min_similarity_threshold=min_similarity_threshold,
        max_file_size_mb=max_file_size_mb,
        log_level=log_level,
    )


def ensure_storage_directories(config: AppConfig) -> None:
    config.uploads_dir.mkdir(parents=True, exist_ok=True)
    config.vector_store_dir.mkdir(parents=True, exist_ok=True)
    config.model_cache_dir.mkdir(parents=True, exist_ok=True)


def configure_logging(config: AppConfig) -> None:
    log_file_path = config.project_root / "data" / "pipeline.log"
    log_file_path.parent.mkdir(parents=True, exist_ok=True)
    numeric_level = getattr(logging, config.log_level, logging.INFO)
    root_logger = logging.getLogger()
    if not root_logger.handlers:
        logging.basicConfig(
            level=numeric_level,
            format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            handlers=[
                logging.FileHandler(log_file_path, encoding="utf-8"),
                logging.StreamHandler(),
            ],
        )
    else:
        root_logger.setLevel(numeric_level)
