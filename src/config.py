import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from src.exceptions import ConfigurationError, LLMConfigurationError

SUPPORTED_FILE_EXTENSIONS = (".pdf", ".docx", ".csv", ".txt")
SUPPORTED_LLM_PROVIDERS = ("gemini", "openai_compatible", "ollama")


@dataclass(frozen=True)
class AppConfig:
    app_name: str
    project_root: Path
    uploads_dir: Path
    vector_store_dir: Path
    model_cache_dir: Path
    agent_results_db_path: Path
    collection_name: str
    embedding_model_name: str
    chunk_size: int
    chunk_overlap: int
    default_top_k: int
    min_similarity_threshold: float
    max_file_size_mb: int
    log_level: str
    generated_docs_dir: Path | None = None
    llm_provider: str = "gemini"
    llm_model: str = "gemini-2.5-flash"
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    llm_timeout_seconds: int = 60
    agent_retrieval_top_k: int = 8
    agent_min_similarity_threshold: float = 0.20
    health_weight_scope: float = 0.40
    health_weight_timeline: float = 0.40
    health_weight_blockers: float = 0.20
    health_blocker_penalty_per_item: float = 15.0
    health_threshold_healthy: float = 80.0
    health_threshold_needs_attention: float = 60.0
    health_threshold_at_risk: float = 40.0
    assistant_max_history_turns: int = 6
    supported_extensions: tuple[str, ...] = SUPPORTED_FILE_EXTENSIONS

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024

    @property
    def model_identifier(self) -> str:
        return f"{self.llm_provider}:{self.llm_model}"

    @property
    def effective_generated_docs_dir(self) -> Path:
        if self.generated_docs_dir is not None:
            return self.generated_docs_dir
        return self.project_root / "data" / "generated_documents"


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


def _default_llm_model(provider: str) -> str:
    if provider == "gemini":
        return "gemini-2.5-flash"
    if provider == "openai_compatible":
        return "gpt-4o-mini"
    return "llama3.2"


def _default_llm_base_url(provider: str) -> str:
    if provider == "gemini":
        return "https://generativelanguage.googleapis.com/v1beta"
    if provider == "openai_compatible":
        return "https://api.openai.com/v1"
    return "http://localhost:11434"


def resolve_llm_api_key(config: AppConfig) -> str:
    provider = config.llm_provider
    if provider == "ollama":
        return ""

    if provider == "gemini":
        env_candidates = ("LLM_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY")
        provider_label = "LLM_API_KEY or GEMINI_API_KEY"
    else:
        env_candidates = ("LLM_API_KEY", "OPENAI_API_KEY", "GROQ_API_KEY")
        provider_label = "LLM_API_KEY or OPENAI_API_KEY"

    for variable_name in env_candidates:
        candidate = os.getenv(variable_name, "").strip()
        if candidate:
            return candidate

    raise LLMConfigurationError(
        f"No API key found for LLM provider '{provider}'. "
        f"Set {provider_label} in your .env.local or .env file, or in environment variables, "
        "or switch LLM_PROVIDER=ollama for local model inference."
    )


def has_llm_credentials(config: AppConfig) -> bool:
    if config.llm_provider == "ollama":
        return True
    try:
        resolve_llm_api_key(config)
        return True
    except LLMConfigurationError:
        return False


def load_config(project_root: Path | None = None, load_env_file: bool = True) -> AppConfig:
    resolved_root = (
        project_root.resolve()
        if project_root is not None
        else Path(__file__).resolve().parent.parent
    )

    if load_env_file:
        for env_file in (".env.local", ".env"):
            env_path = resolved_root / env_file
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

    llm_provider = _read_str_env("LLM_PROVIDER", "gemini").lower()
    if llm_provider not in SUPPORTED_LLM_PROVIDERS:
        supported_list = ", ".join(SUPPORTED_LLM_PROVIDERS)
        raise ConfigurationError(
            f"Unsupported LLM_PROVIDER '{llm_provider}'. Choose one of: {supported_list}."
        )

    llm_model = _read_str_env("LLM_MODEL", _default_llm_model(llm_provider))
    llm_base_url = _read_str_env("LLM_BASE_URL", _default_llm_base_url(llm_provider)).rstrip("/")
    llm_timeout_seconds = _read_int_env("LLM_TIMEOUT_SECONDS", 60)
    agent_retrieval_top_k = _read_int_env("AGENT_RETRIEVAL_TOP_K", 8)
    agent_min_similarity_threshold = _read_float_env("AGENT_MIN_SIMILARITY_THRESHOLD", 0.20)

    health_weight_scope = _read_float_env("HEALTH_WEIGHT_SCOPE", 0.40)
    health_weight_timeline = _read_float_env("HEALTH_WEIGHT_TIMELINE", 0.40)
    health_weight_blockers = _read_float_env("HEALTH_WEIGHT_BLOCKERS", 0.20)
    health_blocker_penalty_per_item = _read_float_env("HEALTH_BLOCKER_PENALTY_PER_ITEM", 15.0)
    health_threshold_healthy = _read_float_env("HEALTH_THRESHOLD_HEALTHY", 80.0)
    health_threshold_needs_attention = _read_float_env("HEALTH_THRESHOLD_NEEDS_ATTENTION", 60.0)
    health_threshold_at_risk = _read_float_env("HEALTH_THRESHOLD_AT_RISK", 40.0)
    assistant_max_history_turns = _read_int_env("ASSISTANT_MAX_HISTORY_TURNS", 6)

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
    if llm_timeout_seconds <= 0:
        raise ConfigurationError("LLM_TIMEOUT_SECONDS must be greater than 0.")
    if agent_retrieval_top_k <= 0:
        raise ConfigurationError("AGENT_RETRIEVAL_TOP_K must be greater than 0.")
    if agent_min_similarity_threshold < -1.0 or agent_min_similarity_threshold > 1.0:
        raise ConfigurationError(
            "AGENT_MIN_SIMILARITY_THRESHOLD must be between -1.0 and 1.0."
        )
    if health_weight_scope < 0 or health_weight_timeline < 0 or health_weight_blockers < 0:
        raise ConfigurationError("Health scoring weights cannot be negative.")
    if abs((health_weight_scope + health_weight_timeline + health_weight_blockers) - 1.0) > 0.01:
        raise ConfigurationError("Health scoring weights must sum to 1.0.")
    if health_blocker_penalty_per_item <= 0:
        raise ConfigurationError("HEALTH_BLOCKER_PENALTY_PER_ITEM must be greater than 0.")
    if not (
        0.0
        <= health_threshold_at_risk
        < health_threshold_needs_attention
        < health_threshold_healthy
        <= 100.0
    ):
        raise ConfigurationError(
            "Health category thresholds must satisfy 0 <= at_risk < needs_attention < healthy <= 100."
        )
    if assistant_max_history_turns <= 0:
        raise ConfigurationError("ASSISTANT_MAX_HISTORY_TURNS must be greater than 0.")

    data_dir = resolved_root / "data"
    return AppConfig(
        app_name=app_name,
        project_root=resolved_root,
        uploads_dir=data_dir / "uploads",
        vector_store_dir=data_dir / "vector_store",
        model_cache_dir=data_dir / "model_cache",
        agent_results_db_path=data_dir / "agent_results.db",
        generated_docs_dir=data_dir / "generated_documents",
        collection_name=collection_name,
        embedding_model_name=embedding_model_name,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        default_top_k=default_top_k,
        min_similarity_threshold=min_similarity_threshold,
        max_file_size_mb=max_file_size_mb,
        log_level=log_level,
        llm_provider=llm_provider,
        llm_model=llm_model,
        llm_base_url=llm_base_url,
        llm_timeout_seconds=llm_timeout_seconds,
        agent_retrieval_top_k=agent_retrieval_top_k,
        agent_min_similarity_threshold=agent_min_similarity_threshold,
        health_weight_scope=health_weight_scope,
        health_weight_timeline=health_weight_timeline,
        health_weight_blockers=health_weight_blockers,
        health_blocker_penalty_per_item=health_blocker_penalty_per_item,
        health_threshold_healthy=health_threshold_healthy,
        health_threshold_needs_attention=health_threshold_needs_attention,
        health_threshold_at_risk=health_threshold_at_risk,
        assistant_max_history_turns=assistant_max_history_turns,
    )


def ensure_storage_directories(config: AppConfig) -> None:
    config.uploads_dir.mkdir(parents=True, exist_ok=True)
    config.vector_store_dir.mkdir(parents=True, exist_ok=True)
    config.model_cache_dir.mkdir(parents=True, exist_ok=True)
    config.agent_results_db_path.parent.mkdir(parents=True, exist_ok=True)
    config.effective_generated_docs_dir.mkdir(parents=True, exist_ok=True)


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
