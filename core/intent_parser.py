"""Intent parser, prompt builder, and strict JSON contract validation for DeskPilot.

Defines the local LLM strictly as an intent parser (never an executor),
extracts and validates JSON responses against the approved DeskPilot schema,
and blocks arbitrary function names, Python code, and shell commands.
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal, Sequence

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from config import AppConfig, load_config
from core.llm_client import OllamaClient
from core.logger import get_logger
from core.operation_registry import format_operations_for_prompt, get_operation_spec


logger = get_logger("intent_parser")

FORBIDDEN_PARAM_KEYS: frozenset[str] = frozenset(
    {
        "code",
        "python",
        "python_code",
        "script",
        "command",
        "shell",
        "shell_command",
        "bash",
        "powershell",
        "cmd",
        "eval",
        "exec",
        "subprocess",
        "os_command",
    }
)

_SUSPICIOUS_EXECUTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\beval\s*\(", re.IGNORECASE),
    re.compile(r"\bexec\s*\(", re.IGNORECASE),
    re.compile(r"__import__\s*\(", re.IGNORECASE),
    re.compile(r"\bos\.system\s*\(", re.IGNORECASE),
    re.compile(r"\bsubprocess\.", re.IGNORECASE),
    re.compile(r"\bimport\s+(os|sys|subprocess|shutil|pathlib)\b", re.IGNORECASE),
    re.compile(r"\b(powershell|cmd\.exe|rm\s+-rf|del\s+/[sq])\b", re.IGNORECASE),
    re.compile(r"\$\([^)]+\)"),
)

_SHELL_PATH_CHARS = frozenset({";", "|", "&", "`", "$", "\x00"})
_CLARIFICATION_PLACEHOLDER_INTENTS = frozenset({"", "clarify", "clarification", "unknown", "none"})

# Flat JSON Schema for Ollama structured output (format=<schema>).
INTENT_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "intent": {"type": ["string", "null"]},
        "operation_type": {"type": "string", "enum": ["read", "write"]},
        "files": {"type": "array", "items": {"type": "string"}},
        "parameters": {"type": "object"},
        "requires_confirmation": {"type": "boolean"},
        "clarification_needed": {"type": "boolean"},
        "clarification_question": {"type": ["string", "null"]},
    },
    "required": [
        "intent",
        "operation_type",
        "files",
        "parameters",
        "requires_confirmation",
        "clarification_needed",
        "clarification_question",
    ],
}


class IntentParseError(RuntimeError):
    """Base error raised during LLM intent parsing or validation."""


class MalformedModelResponseError(IntentParseError):
    """Raised when the model output cannot be parsed as a valid JSON object."""


class IntentValidationError(IntentParseError):
    """Raised when parsed JSON violates the DeskPilot schema or safety rules."""


class DisallowedOperationError(IntentValidationError):
    """Raised when the model proposes an unapproved or code-execution operation."""


class FileMetadata(BaseModel):
    """Bounded file metadata passed to the local LLM (never raw file contents)."""

    model_config = ConfigDict(extra="forbid")

    relative_path: str = Field(..., min_length=1)
    extension: str = ""
    size_bytes: int = Field(default=0, ge=0)
    modified_at: str | None = None


class IntentEnvelope(BaseModel):
    """Validated structured intent conforming to the DeskPilot JSON contract."""

    model_config = ConfigDict(extra="forbid")

    intent: str | None = None
    operation_type: Literal["read", "write"]
    files: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    requires_confirmation: bool
    clarification_needed: bool = False
    clarification_question: str | None = None


def limit_file_metadata(
    file_metadata: Sequence[FileMetadata | dict[str, Any]],
    *,
    max_files: int,
) -> tuple[list[FileMetadata], int]:
    """Normalize and cap file metadata entries to avoid oversized prompts."""
    if max_files <= 0:
        raise ValueError("max_files must be greater than 0.")
    normalized: list[FileMetadata] = []
    for item in file_metadata:
        if isinstance(item, FileMetadata):
            normalized.append(item)
        elif isinstance(item, dict):
            normalized.append(FileMetadata.model_validate(item))
        else:
            raise TypeError(f"Unsupported file metadata item type: {type(item).__name__}")
    total_count = len(normalized)
    return normalized[:max_files], total_count


def build_system_prompt() -> str:
    """Construct the system prompt defining the model strictly as an intent parser."""
    operations_catalog = format_operations_for_prompt()
    return (
        "You are DeskPilot's intent parser, NOT an executor.\n"
        "Your ONLY job is to interpret the user's plain-language instruction using the "
        "provided file metadata and return ONE valid JSON object.\n\n"
        "STRICT RULES:\n"
        "1. NEVER write Python code, shell/PowerShell commands, eval/exec expressions, "
        "or arbitrary function calls.\n"
        "2. ONLY select an 'intent' from the APPROVED OPERATIONS list below.\n"
        "3. Return ONLY a JSON object with these exact 7 keys and NO extra keys:\n"
        '   {"intent": string|null, "operation_type": "read"|"write", "files": [string], '
        '"parameters": object, "requires_confirmation": boolean, '
        '"clarification_needed": boolean, "clarification_question": string|null}\n'
        "4. Use ONLY relative file paths from the provided file metadata. Never invent "
        "absolute paths or '..' path traversal.\n"
        "5. Set 'requires_confirmation' to true for ALL 'write' operations and false "
        "for 'read' operations.\n"
        "6. If the instruction is ambiguous, missing required files, or missing required "
        "parameters, set 'clarification_needed' to true, provide a concise "
        "'clarification_question', set 'intent' to null (or the closest candidate), "
        "set 'operation_type' to \"read\", and set 'requires_confirmation' to false.\n\n"
        "APPROVED OPERATIONS:\n"
        f"{operations_catalog}"
    )


def build_user_prompt(
    instruction: str,
    bounded_metadata: Sequence[FileMetadata],
    total_count: int,
) -> str:
    """Build the user message containing the instruction and bounded file metadata."""
    cleaned_instruction = instruction.strip()
    if not cleaned_instruction:
        raise ValueError("Instruction must not be empty.")

    metadata_payload = [item.model_dump() for item in bounded_metadata]
    truncated_note = (
        f" (showing {len(bounded_metadata)} of {total_count} files)"
        if total_count > len(bounded_metadata)
        else f" ({total_count} file(s))"
    )
    return (
        f"User instruction:\n{cleaned_instruction}\n\n"
        f"Project directory file metadata{truncated_note}:\n"
        f"{json.dumps(metadata_payload, separators=(',', ':'))}"
    )


def _strip_markdown_fences(raw_text: str) -> str:
    """Remove outer markdown code fences if a model wrapped its JSON output."""
    text = raw_text.strip()
    fence_match = re.match(r"^```(?:json)?\s*\n?(.*?)\n?```$", text, re.DOTALL | re.IGNORECASE)
    if fence_match:
        return fence_match.group(1).strip()
    return text


def _extract_first_balanced_object(text: str) -> str | None:
    """Scan for the first balanced {...} JSON object outside string literals."""
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_string = False
    escape_next = False
    for index in range(start, len(text)):
        ch = text[index]
        if escape_next:
            escape_next = False
            continue
        if ch == "\\" and in_string:
            escape_next = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return None


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from raw LLM text without ever evaluating code."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise MalformedModelResponseError("Model returned an empty response.")

    cleaned = _strip_markdown_fences(raw_text)
    candidate_json = cleaned
    try:
        parsed = json.loads(candidate_json)
    except json.JSONDecodeError:
        extracted = _extract_first_balanced_object(cleaned)
        if extracted is None:
            raise MalformedModelResponseError(
                f"Model response did not contain valid JSON: {raw_text[:200]!r}"
            )
        try:
            parsed = json.loads(extracted)
        except json.JSONDecodeError as exc:
            raise MalformedModelResponseError(
                f"Model response contained malformed JSON: {exc}"
            ) from exc

    if not isinstance(parsed, dict):
        raise MalformedModelResponseError(
            f"Expected a JSON object from model, got {type(parsed).__name__}."
        )
    return parsed


def _check_safe_relative_path(path_value: str) -> None:
    """Reject unsafe path patterns or shell metacharacters in LLM file lists."""
    stripped = path_value.strip()
    if not stripped:
        raise IntentValidationError("Empty file path is not allowed in 'files'.")
    if any(ch in _SHELL_PATH_CHARS for ch in stripped):
        raise DisallowedOperationError(
            f"Unsafe characters detected in file path {path_value!r}."
        )
    if stripped.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", stripped):
        raise IntentValidationError(
            f"Absolute paths are not allowed from model output: {path_value!r}."
        )
    parts = re.split(r"[\\/]+", stripped)
    if ".." in parts:
        raise IntentValidationError(
            f"Path traversal ('..') is not allowed in file path {path_value!r}."
        )


def _scan_parameters_for_code_injection(value: Any, *, key_path: str = "parameters") -> None:
    """Reject code-execution keys or suspicious executable payloads in parameters."""
    if isinstance(value, dict):
        for raw_key, item in value.items():
            key_str = str(raw_key).strip().lower()
            if key_str in FORBIDDEN_PARAM_KEYS:
                raise DisallowedOperationError(
                    f"Forbidden code-execution parameter key {raw_key!r} at '{key_path}'."
                )
            _scan_parameters_for_code_injection(item, key_path=f"{key_path}.{raw_key}")
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _scan_parameters_for_code_injection(item, key_path=f"{key_path}[{idx}]")
    elif isinstance(value, str):
        for pattern in _SUSPICIOUS_EXECUTION_PATTERNS:
            if pattern.search(value):
                raise DisallowedOperationError(
                    f"Executable code or shell pattern detected at '{key_path}'."
                )


def validate_intent_payload(payload: dict[str, Any]) -> IntentEnvelope:
    """Validate parsed JSON against IntentEnvelope, allowlist, and safety rules."""
    try:
        envelope = IntentEnvelope.model_validate(payload)
    except ValidationError as exc:
        raise IntentValidationError(f"Intent JSON failed schema validation: {exc}") from exc

    for file_entry in envelope.files:
        _check_safe_relative_path(file_entry)

    _scan_parameters_for_code_injection(envelope.parameters)

    if envelope.clarification_needed:
        question = (envelope.clarification_question or "").strip()
        if not question:
            raise IntentValidationError(
                "clarification_question must be non-empty when clarification_needed is true."
            )
        normalized_intent = (envelope.intent or "").strip()
        if (
            normalized_intent.lower() not in _CLARIFICATION_PLACEHOLDER_INTENTS
            and get_operation_spec(normalized_intent) is None
        ):
            raise DisallowedOperationError(
                f"Disallowed or arbitrary operation {normalized_intent!r} in clarification response."
            )
        return envelope.model_copy(
            update={
                "intent": None
                if normalized_intent.lower() in _CLARIFICATION_PLACEHOLDER_INTENTS
                else normalized_intent,
                "requires_confirmation": False,
                "clarification_question": question,
            }
        )

    raw_intent = (envelope.intent or "").strip()
    if not raw_intent:
        raise IntentValidationError(
            "intent must be a non-empty allowlisted operation when clarification_needed is false."
        )

    spec = get_operation_spec(raw_intent)
    if spec is None:
        raise DisallowedOperationError(
            f"Operation {raw_intent!r} is not in the DeskPilot allowlist."
        )

    # Registry is the single source of truth for read/write classification and confirmation.
    if envelope.operation_type != spec.operation_type:
        logger.warning(
            "Model returned operation_type=%r for '%s'; enforcing registry type %r.",
            envelope.operation_type,
            spec.name,
            spec.operation_type,
        )

    enforced_confirmation = spec.operation_type == "write"
    if spec.operation_type == "write" and not envelope.requires_confirmation:
        logger.warning(
            "Model returned requires_confirmation=False for write operation '%s'; enforcing True.",
            spec.name,
        )

    return envelope.model_copy(
        update={
            "intent": spec.name,
            "operation_type": spec.operation_type,
            "requires_confirmation": enforced_confirmation,
            "clarification_question": None,
        }
    )


class IntentParser:
    """High-level intent interpreter backed by the local OllamaClient."""

    def __init__(
        self,
        llm_client: OllamaClient,
        config: AppConfig | None = None,
    ) -> None:
        self.llm_client = llm_client
        self.config = config or load_config()
        self.system_prompt = build_system_prompt()

    def parse(
        self,
        instruction: str,
        file_metadata: Sequence[FileMetadata | dict[str, Any]],
        *,
        temperature: float | None = None,
        model: str | None = None,
        max_files: int | None = None,
    ) -> IntentEnvelope:
        """Send an instruction + bounded file metadata to Ollama and return validated intent."""
        limit = max_files if max_files is not None else self.config.max_prompt_metadata_files
        bounded, total_count = limit_file_metadata(file_metadata, max_files=limit)
        user_prompt = build_user_prompt(instruction, bounded, total_count)

        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        raw_response = self.llm_client.chat_structured(
            messages,
            response_schema=INTENT_JSON_SCHEMA,
            json_mode=True,
            temperature=temperature,
            model=model,
        )
        payload = extract_json_object(raw_response)
        return validate_intent_payload(payload)
