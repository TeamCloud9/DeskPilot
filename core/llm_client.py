"""Local Ollama HTTP client for DeskPilot.

Communicates strictly with a local loopback Ollama server (no external cloud
endpoints and no hardcoded credentials), supports configurable temperature,
and gracefully degrades structured-output modes across different Ollama
versions and local models.
"""

from __future__ import annotations

from typing import Any, Literal

from config import ALLOWED_FORMAT_MODES, AppConfig, validate_local_ollama_url
from core.logger import get_logger


logger = get_logger("llm_client")

FormatCapability = Literal["schema", "json", "none"]


class OllamaClientError(RuntimeError):
    """Base error raised by the local Ollama client."""


class OllamaConnectionError(OllamaClientError):
    """Raised when the local Ollama server cannot be reached."""


class OllamaTimeoutError(OllamaConnectionError):
    """Raised when a local Ollama request exceeds the configured timeout."""


class OllamaModelNotFoundError(OllamaClientError):
    """Raised when the configured model is not pulled in local Ollama."""


class MalformedOllamaResponseError(OllamaClientError):
    """Raised when Ollama returns invalid HTTP JSON or missing content fields."""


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


def _extract_error_message(response: Any) -> str:
    """Extract an error detail string from an HTTP error response safely."""
    try:
        payload = response.json()
        if isinstance(payload, dict) and isinstance(payload.get("error"), str):
            return payload["error"]
    except ValueError:
        pass
    text = getattr(response, "text", "")
    return text.strip() if isinstance(text, str) else ""


def _is_model_not_found_error(status_code: int, detail: str) -> bool:
    """Return True when Ollama indicates the requested model is unavailable locally."""
    if status_code == 404:
        return True
    lowered = detail.lower()
    return "model" in lowered and "not found" in lowered


class OllamaClient:
    """Reusable HTTP client for local Ollama REST API endpoints."""

    def __init__(self, config: AppConfig) -> None:
        self.base_url = validate_local_ollama_url(config.ollama_base_url)
        self.model = config.ollama_model
        self.timeout_seconds = config.ollama_timeout_seconds
        self.default_temperature = config.ollama_temperature
        if config.ollama_format_mode not in ALLOWED_FORMAT_MODES:
            raise ValueError(f"Unsupported format mode: {config.ollama_format_mode!r}")
        self.format_mode = config.ollama_format_mode
        self._capability_cache: dict[str, FormatCapability] = {}

    def list_models(self) -> list[str]:
        """Fetch the list of locally available model names from Ollama."""
        httpx = _import_httpx()
        url = f"{self.base_url}/api/tags"
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.get(url)
                response.raise_for_status()
                payload = response.json()
        except httpx.TimeoutException as exc:
            raise OllamaTimeoutError(
                f"Timed out connecting to local Ollama at {self.base_url} "
                f"after {self.timeout_seconds}s."
            ) from exc
        except httpx.ConnectError as exc:
            raise OllamaConnectionError(
                f"Could not connect to local Ollama at {self.base_url}. "
                "Ensure Ollama is installed and running ('ollama serve')."
            ) from exc
        except ValueError as exc:
            raise MalformedOllamaResponseError(
                f"Ollama returned invalid JSON from {url}."
            ) from exc
        except httpx.HTTPError as exc:
            raise OllamaClientError(f"Ollama HTTP error while querying {url}: {exc}") from exc

        if not isinstance(payload, dict):
            raise MalformedOllamaResponseError("Ollama /api/tags response was not a JSON object.")

        models: list[str] = []
        for item in payload.get("models", []):
            if isinstance(item, dict):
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

    def _candidate_format_modes(
        self,
        target_model: str,
        *,
        response_schema: dict[str, Any] | None,
        json_mode: bool,
    ) -> list[FormatCapability]:
        """Determine ordered format modes to attempt based on config and cached capabilities."""
        if not json_mode or self.format_mode == "none":
            return ["none"]
        if self.format_mode == "json":
            return ["json"]
        if self.format_mode == "schema":
            return ["schema"] if response_schema is not None else ["json"]

        # "auto" mode: start from cached capability (or schema if available) and degrade cleanly.
        cached = self._capability_cache.get(target_model)
        if cached == "none":
            return ["none"]
        if cached == "json":
            return ["json", "none"]
        if response_schema is not None:
            return ["schema", "json", "none"]
        return ["json", "none"]

    def _send_chat_request(
        self,
        *,
        target_model: str,
        messages: list[dict[str, str]],
        format_capability: FormatCapability,
        response_schema: dict[str, Any] | None,
        temperature: float,
    ) -> tuple[str, int, str]:
        """Execute a single POST /api/chat call.

        Returns:
            Tuple of (content_text, status_code, error_detail).
            When status_code is 400 or 422 (and not model-not-found), returns
            ("", status_code, error_detail) so callers can try a simpler format mode.
        """
        httpx = _import_httpx()
        url = f"{self.base_url}/api/chat"
        body: dict[str, Any] = {
            "model": target_model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if format_capability == "schema" and response_schema is not None:
            body["format"] = response_schema
        elif format_capability == "json":
            body["format"] = "json"

        logger.debug(
            "Sending chat request to %s (model=%s, format=%s, temp=%.2f)",
            url,
            target_model,
            format_capability,
            temperature,
        )
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(url, json=body)
                detail = _extract_error_message(response) if response.status_code >= 400 else ""
                if _is_model_not_found_error(response.status_code, detail):
                    raise OllamaModelNotFoundError(
                        f"Model '{target_model}' was not found in local Ollama. "
                        f"Pull it with: ollama pull {target_model}"
                    )
                if response.status_code in {400, 422}:
                    return "", response.status_code, detail
                response.raise_for_status()
                payload = response.json()
        except OllamaClientError:
            raise
        except httpx.TimeoutException as exc:
            raise OllamaTimeoutError(
                f"Timed out waiting for response from local Ollama model '{target_model}' "
                f"after {self.timeout_seconds}s."
            ) from exc
        except httpx.ConnectError as exc:
            raise OllamaConnectionError(
                f"Could not connect to local Ollama at {self.base_url}. "
                "Ensure Ollama is installed and running ('ollama serve')."
            ) from exc
        except ValueError as exc:
            raise MalformedOllamaResponseError(
                "Ollama returned malformed JSON in HTTP response."
            ) from exc
        except httpx.HTTPError as exc:
            raise OllamaClientError(f"Ollama request failed: {exc}") from exc

        if not isinstance(payload, dict):
            raise MalformedOllamaResponseError("Ollama response payload was not a JSON object.")
        if isinstance(payload.get("error"), str) and payload["error"].strip():
            error_msg = payload["error"].strip()
            if _is_model_not_found_error(200, error_msg):
                raise OllamaModelNotFoundError(
                    f"Model '{target_model}' was not found in local Ollama. "
                    f"Pull it with: ollama pull {target_model}"
                )
            raise OllamaClientError(f"Ollama returned an error: {error_msg}")

        message = payload.get("message")
        if not isinstance(message, dict):
            raise MalformedOllamaResponseError(
                "Ollama returned an unexpected response payload without a 'message' object."
            )
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise MalformedOllamaResponseError(
                "Ollama returned an unexpected response payload without text content."
            )
        return content, response.status_code, ""

    def chat_structured(
        self,
        messages: list[dict[str, str]],
        *,
        response_schema: dict[str, Any] | None = None,
        json_mode: bool = True,
        temperature: float | None = None,
        model: str | None = None,
    ) -> str:
        """Send a chat request using structured output or JSON mode with graceful fallback."""
        target_model = (model or self.model).strip()
        if not target_model:
            raise ValueError("Target Ollama model name must not be empty.")

        resolved_temp = self.default_temperature if temperature is None else float(temperature)
        if not 0.0 <= resolved_temp <= 2.0:
            raise ValueError("temperature must be between 0.0 and 2.0.")

        candidates = self._candidate_format_modes(
            target_model,
            response_schema=response_schema,
            json_mode=json_mode,
        )

        last_status = 400
        last_detail = ""
        for mode in candidates:
            content, status_code, detail = self._send_chat_request(
                target_model=target_model,
                messages=messages,
                format_capability=mode,
                response_schema=response_schema,
                temperature=resolved_temp,
            )
            if status_code < 400:
                if self.format_mode == "auto":
                    self._capability_cache[target_model] = mode
                return content

            last_status = status_code
            last_detail = detail
            logger.warning(
                "Ollama model '%s' rejected format='%s' (HTTP %d: %s); trying fallback.",
                target_model,
                mode,
                status_code,
                detail or "no detail",
            )

        raise OllamaClientError(
            f"Ollama rejected request for model '{target_model}' "
            f"(HTTP {last_status}: {last_detail or 'bad request'})."
        )

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool = True,
        temperature: float | None = None,
        model: str | None = None,
    ) -> str:
        """Send a non-streaming chat request to local Ollama and return message content."""
        return self.chat_structured(
            messages,
            response_schema=None,
            json_mode=json_mode,
            temperature=temperature,
            model=model,
        )
