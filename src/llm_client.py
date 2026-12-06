import json
import logging
from typing import Any, Protocol

import httpx

from src.config import AppConfig, _default_llm_base_url, resolve_llm_api_key
from src.exceptions import (
    LLMAuthenticationError,
    LLMProviderError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)

logger = logging.getLogger(__name__)


class StructuredLLMClient(Protocol):
    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        ...


def parse_json_payload(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    if not cleaned:
        raise LLMResponseError("Model returned an empty response.")

    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 2 and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as error:
        first_brace = cleaned.find("{")
        last_brace = cleaned.rfind("}")
        if first_brace != -1 and last_brace > first_brace:
            try:
                parsed = json.loads(cleaned[first_brace : last_brace + 1])
            except json.JSONDecodeError as inner_error:
                raise LLMResponseError(
                    "Model response was not valid JSON."
                ) from inner_error
        else:
            raise LLMResponseError("Model response was not valid JSON.") from error

    if not isinstance(parsed, dict):
        raise LLMResponseError("Model response JSON must be an object.")
    return parsed


class LLMClient:
    def __init__(
        self,
        config: AppConfig,
        temperature: float = 0.1,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.config = config
        self.temperature = temperature
        self._http_client = http_client

    def _raise_for_http_status(self, response: httpx.Response, provider: str) -> None:
        status_code = response.status_code
        if 200 <= status_code < 300:
            return
        if status_code in (401, 403):
            raise LLMAuthenticationError(
                f"Authentication failed for LLM provider '{provider}'. "
                "Verify that your API key in .env is valid and active."
            )
        if status_code == 429:
            raise LLMRateLimitError(
                f"Rate limit exceeded for LLM provider '{provider}'. "
                "Wait briefly and try again."
            )
        raise LLMProviderError(
            f"LLM provider '{provider}' returned HTTP {status_code}."
        )

    def _post_json(
        self,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str],
        provider: str,
    ) -> dict[str, Any]:
        try:
            if self._http_client is not None:
                response = self._http_client.post(
                    url,
                    json=payload,
                    headers=headers,
                    timeout=self.config.llm_timeout_seconds,
                )
            else:
                with httpx.Client(timeout=self.config.llm_timeout_seconds) as client:
                    response = client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as error:
            logger.warning("Timed out waiting for LLM provider '%s'.", provider)
            raise LLMTimeoutError(
                f"Request to LLM provider '{provider}' timed out after {self.config.llm_timeout_seconds}s."
            ) from error
        except httpx.HTTPError as error:
            logger.warning("Connection failure calling LLM provider '%s'.", provider)
            raise LLMProviderError(
                f"Could not connect to LLM provider '{provider}'. Verify network connectivity or local service availability."
            ) from error

        self._raise_for_http_status(response, provider)

        try:
            response_body = response.json()
        except json.JSONDecodeError as error:
            raise LLMResponseError(
                f"LLM provider '{provider}' returned an unreadable response body."
            ) from error

        if not isinstance(response_body, dict):
            raise LLMResponseError(
                f"LLM provider '{provider}' returned an unexpected response structure."
            )
        return response_body

    def _effective_base_url(self) -> str:
        raw_url = self.config.llm_base_url.strip().rstrip("/")
        if raw_url:
            return raw_url
        return _default_llm_base_url(self.config.llm_provider)

    def _call_gemini(self, system_prompt: str, user_prompt: str) -> str:
        api_key = resolve_llm_api_key(self.config)
        base_url = self._effective_base_url()
        endpoint = (
            f"{base_url}/models/{self.config.llm_model}:generateContent"
        )
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        }
        payload = {
            "systemInstruction": {
                "parts": [{"text": system_prompt}],
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": user_prompt}],
                }
            ],
            "generationConfig": {
                "temperature": self.temperature,
                "responseMimeType": "application/json",
            },
        }

        response_body = self._post_json(endpoint, payload, headers, "gemini")
        candidates = response_body.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise LLMResponseError("Gemini response contained no candidates.")
        content = candidates[0].get("content", {})
        parts = content.get("parts")
        if not isinstance(parts, list) or not parts:
            raise LLMResponseError("Gemini response contained no text parts.")
        text = parts[0].get("text", "")
        if not isinstance(text, str) or not text.strip():
            raise LLMResponseError("Gemini returned empty text output.")
        return text

    def _call_openai_compatible(self, system_prompt: str, user_prompt: str) -> str:
        api_key = resolve_llm_api_key(self.config)
        endpoint = f"{self._effective_base_url()}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        payload = {
            "model": self.config.llm_model,
            "temperature": self.temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        response_body = self._post_json(endpoint, payload, headers, "openai_compatible")
        choices = response_body.get("choices")
        if not isinstance(choices, list) or not choices:
            raise LLMResponseError("Model response contained no choices.")
        message = choices[0].get("message", {})
        content = message.get("content", "")
        if not isinstance(content, str) or not content.strip():
            raise LLMResponseError("Model returned empty message content.")
        return content

    def _call_ollama(self, system_prompt: str, user_prompt: str) -> str:
        endpoint = f"{self._effective_base_url()}/api/chat"
        headers = {"Content-Type": "application/json"}
        payload = {
            "model": self.config.llm_model,
            "stream": False,
            "format": "json",
            "options": {"temperature": self.temperature},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        response_body = self._post_json(endpoint, payload, headers, "ollama")
        message = response_body.get("message", {})
        content = message.get("content", "")
        if not isinstance(content, str) or not content.strip():
            raise LLMResponseError("Ollama returned empty message content.")
        return content

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        provider = self.config.llm_provider
        if provider == "gemini":
            raw_text = self._call_gemini(system_prompt, user_prompt)
        elif provider == "openai_compatible":
            raw_text = self._call_openai_compatible(system_prompt, user_prompt)
        elif provider == "ollama":
            raw_text = self._call_ollama(system_prompt, user_prompt)
        else:
            raise LLMProviderError(f"Unsupported LLM provider '{provider}'.")

        return parse_json_payload(raw_text)
