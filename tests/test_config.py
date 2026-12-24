from pathlib import Path

from src.config import load_config, resolve_llm_api_key


def test_load_config_reads_env_local_before_env_and_preserves_process_environment(
    tmp_path: Path,
    monkeypatch,
) -> None:
    for variable_name in (
        "LLM_PROVIDER",
        "LLM_MODEL",
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
    ):
        monkeypatch.delenv(variable_name, raising=False)

    (tmp_path / ".env.local").write_text(
        "LLM_PROVIDER=gemini\nLLM_API_KEY=local-test-key\n",
        encoding="utf-8",
    )
    (tmp_path / ".env").write_text(
        "LLM_PROVIDER=openai_compatible\nLLM_API_KEY=shared-test-key\n",
        encoding="utf-8",
    )

    config = load_config(project_root=tmp_path)

    assert config.llm_provider == "gemini"
    assert resolve_llm_api_key(config) == "local-test-key"


def test_load_config_uses_environment_variables_over_env_files(
    tmp_path: Path,
    monkeypatch,
) -> None:
    (tmp_path / ".env.local").write_text(
        "LLM_PROVIDER=gemini\nLLM_API_KEY=file-test-key\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("LLM_API_KEY", "environment-test-key")

    config = load_config(project_root=tmp_path)

    assert config.llm_provider == "openai_compatible"
    assert resolve_llm_api_key(config) == "environment-test-key"
