"""Local Ollama HTTP client for DeskPilot.

Communicates strictly with a local loopback Ollama server (no external cloud
endpoints and no hardcoded credentials).
"""

from __future__ import annotations

from typing import Any

from config import AppConfig, validate_local_ollama_url
from core.logger import get_logger


logger = get_logger("llm_client")


class OllamaClientError(RuntimeError):
    """Base error raised by the local Ollama client."""


class OllamaConnectionError(OllamaClientError):
    """Raised when the local Ollama server cannot be reached."""


class OllamaModelNotFoundError(OllamaClientError):
    """Raised when the configured model is not pulled in local Ollama."""


def _import_httpx() -> Any:
    """Import httpx lazily so diagnostics can report missing dependencies cleanly."""
    try:
        import httpx
    except ImportError as exc:
        raise OllamaClientError(
            "Missing required Python package 'httpx'. Run: pip install -r requirements.txt"
        ) from exc
    return httpx


def matches_model_name(configured_model: str, available_models: list[str]) -> bool:
    """Return True if the configured model tag matches any locally installed Ollama model."""
    target = configured_model.strip()
    if not target:
        return False
    if target in available_models:
        return True
    if ":" not in target and f"{target}:latest" in available_models:
        return True
    if target.endswith(":latest"):
        base = target[: -len(":latest")]
        if base in available_models:
            return True
    return False


class OllamaClient:
    """Client for local Ollama REST API endpoints."""

    def __init__(self, config: AppConfig) -> None:
        self.base_url = validate_local_ollama_url(config.ollama_base_url)
        self.model = config.ollama_model
        self.timeout_seconds = config.ollama_timeout_seconds

    def list_models(self) -> list[str]:
        """Fetch the list of locally available model names from Ollama."""
        httpx = _import_httpx()
        url = f"{self.base_url}/api/tags"
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.get(url)
                response.raise_for_status()
                payload = response.json()
        except httpx.ConnectError as exc:
            raise OllamaConnectionError(
                f"Could not connect to local Ollama at {self.base_url}. "
                "Ensure Ollama is installed and running ('ollama serve')."
            ) from exc
        except httpx.TimeoutException as exc:
            raise OllamaConnectionError(
                f"Timed out connecting to local Ollama at {self.base_url}."
            ) from exc
        except httpx.HTTPError as exc:
            raise OllamaClientError(f"Ollama HTTP error while querying {url}: {exc}") from exc

        models: list[str] = []
        for item in payload.get("models", []):
            name = item.get("name")
            if isinstance(name, str) and name.strip():
                models.append(name.strip())
        return models

    def check_health(self) -> tuple[bool, list[str], str]:
        """Check whether the local Ollama server is reachable and list installed models."""
        try:
            models = self.list_models()
        except OllamaClientError as exc:
            return False, [], str(exc)
        return True, models, f"Connected to local Ollama at {self.base_url}."

    def is_model_available(self, model_name: str | None = None) -> tuple[bool, list[str], str]:
        """Verify that the target model is pulled in the local Ollama instance."""
        target = (model_name or self.model).strip()
        healthy, models, message = self.check_health()
        if not healthy:
            return False, models, message
        if matches_model_name(target, models):
            return True, models, f"Model '{target}' is available locally."
        return (
            False,
            models,
            f"Model '{target}' is not available in local Ollama. "
            f"Pull it with: ollama pull {target}",
        )

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool = True,
        model: str | None = None,
    ) -> str:
        """Send a non-streaming chat request to local Ollama and return message content."""
        httpx = _import_httpx()
        target_model = (model or self.model).strip()
        url = f"{self.base_url}/api/chat"
        body: dict[str, Any] = {
            "model": target_model,
            "messages": messages,
            "stream": False,
        }
        if json_mode:
            body["format"] = "json"

        logger.debug("Sending chat request to %s for model=%s", url, target_model)
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(url, json=body)
                if response.status_code == 404:
                    raise OllamaModelNotFoundError(
                        f"Model '{target_model}' was not found in local Ollama. "
                        f"Pull it with: ollama pull {target_model}"
                    )
                response.raise_for_status()
                payload = response.json()
        except OllamaClientError:
            raise
        except httpx.ConnectError as exc:
            raise OllamaConnectionError(
                f"Could not connect to local Ollama at {self.base_url}."
            ) from exc
        except httpx.TimeoutException as exc:
            raise OllamaConnectionError(
                f"Timed out waiting for response from local Ollama model '{target_model}'."
            ) from exc
        except httpx.HTTPError as exc:
            raise OllamaClientError(f"Ollama request failed: {exc}") from exc

        message = payload.get("message", {})
        content = message.get("content")
        if not isinstance(content, str):
            raise OllamaClientError("Ollama returned an unexpected response payload without text.")
        return content
