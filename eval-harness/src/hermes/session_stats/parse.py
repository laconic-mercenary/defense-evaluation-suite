# (C) %COMPANY%
"""Decoders for the JSON blobs Hermes stores in state.db text columns.

Everything here reads untrusted data: tool results come from the model's
tools, display metadata from provider errors. A blob that doesn't decode
is data, not a program error -- the metrics report counts unparsable
blobs -- so these functions return a sentinel (None, or a dataclass with
parsed=False) instead of an Exception. The caller never has to guess:
every "couldn't read it" outcome is a reported number.
"""

import json
import logging

from dataclasses import dataclass

# CONSTS
LOGGER = logging.getLogger(__name__)
FUNCTION_KEY = "function"
NAME_KEY = "name"
ARGUMENTS_KEY = "arguments"
PATH_KEY = "path"
STATUS_KEY = "status"
STATUS_SUCCESS = "success"
EXIT_CODE_KEY = "exit_code"
EXIT_CODE_OK = 0
NOT_FOUND_KEY = "not_found"
DURATION_KEY = "duration_seconds"
STDOUT_TRUNCATED_KEY = "stdout_truncated"
TRUNCATED_KEY = "truncated"
ERROR_SURFACE_KEY = "error_surface"
LAYER_KEY = "layer"
CODE_KEY = "code"
GATEWAY_RUNTIME_KEY = "gateway_runtime"
PROVIDER_KEY = "provider"
MODEL_KEY = "model"
API_MODE_KEY = "api_mode"
FALLBACK_ACTIVE_KEY = "fallback_active"
TIER_KEY = "tier"
CONFIDENCE_KEY = "confidence"
VERSION_KEY = "version"
TOOLS_KEY = "tools"


# TYPES
@dataclass(frozen=True)
class ToolCall:
    """One entry of an assistant row's tool_calls array.

    Only the arguments the metrics need are lifted out: a frozen
    dataclass can't safely hold the whole mutable argument mapping.
    """

    name: str | None
    path: str | None
    skill_name: str | None


@dataclass(frozen=True)
class ToolResult:
    """What a tool-result row's content says about the call's outcome.

    parsed is False when the content was not a JSON object at all (some
    tools store plain text), which makes it countable rather than silently
    folded into the success case.
    """

    parsed: bool
    failed: bool
    duration_seconds: float | None
    truncated: bool


@dataclass(frozen=True)
class FailureSurface:
    """The error_surface of a failed-turn row's display_metadata.

    has_metadata is False for a turn Hermes closed without any provider
    verdict -- an interruption (gateway restart, lost worker), which is
    not the same event as a provider or model failure.
    """

    has_metadata: bool
    layer: str | None
    code: str | None


@dataclass(frozen=True)
class Route:
    """The gateway_runtime block of a session's model_config."""

    provider: str | None
    model: str | None
    api_mode: str | None
    fallback_active: bool | None


@dataclass(frozen=True)
class CacheClock:
    """The reported fields of a session's prompt_cache_clock."""

    tier: str | None
    confidence: str | None


@dataclass(frozen=True)
class ToolPin:
    """A resolved tool pin: the Hermes version and the tool names it names."""

    version: str | None
    tool_names: tuple[str, ...]


# PUBLIC FUNCTIONS
def parse_tool_calls(raw: str | None) -> tuple[ToolCall, ...] | None:
    """Return raw's tool calls, () when there are none, or None if raw
    doesn't decode to a JSON array (counted as unparsable, not dropped).
    """
    LOGGER.debug("parse_tool_calls(%d chars)", len(raw or ""))
    if not raw:
        return ()
    decoded = _json_value(raw)
    if not isinstance(decoded, list):
        LOGGER.warning("tool_calls is not a JSON array; counting it unparsable")
        return None
    return tuple(_tool_call(entry) for entry in decoded if isinstance(entry, dict))


def parse_tool_result(raw: str) -> ToolResult:
    """Return what raw says about one tool call's outcome.

    A tool whose result isn't a JSON object (plain-text read_file output,
    for one) comes back parsed=False so the failure rate can report its
    own denominator.
    """
    LOGGER.debug("parse_tool_result(%d chars)", len(raw or ""))
    body = _json_object(raw)
    if body is None:
        return ToolResult(parsed=False, failed=False, duration_seconds=None, truncated=False)
    return ToolResult(
        parsed=True, failed=_result_failed(body), duration_seconds=_duration(body),
        truncated=bool(body.get(STDOUT_TRUNCATED_KEY) or body.get(TRUNCATED_KEY)),
    )


def parse_failure_surface(raw: str | None) -> FailureSurface:
    """Return the error_surface of raw, or a has_metadata=False surface
    when the row carries no display_metadata at all.
    """
    LOGGER.debug("parse_failure_surface(%d chars)", len(raw or ""))
    body = _json_object(raw) if raw else None
    if body is None:
        return FailureSurface(has_metadata=False, layer=None, code=None)
    surface = body.get(ERROR_SURFACE_KEY)
    surface = surface if isinstance(surface, dict) else {}
    return FailureSurface(
        has_metadata=True, layer=_text(surface.get(LAYER_KEY)), code=_text(surface.get(CODE_KEY))
    )


def parse_route(raw: str | None) -> Route:
    """Return the gateway_runtime route of a model_config blob; every
    field is None when the blob is absent or carries no route.
    """
    LOGGER.debug("parse_route(%d chars)", len(raw or ""))
    body = _json_object(raw) if raw else None
    runtime = (body or {}).get(GATEWAY_RUNTIME_KEY)
    runtime = runtime if isinstance(runtime, dict) else {}
    return Route(
        provider=_text(runtime.get(PROVIDER_KEY)), model=_text(runtime.get(MODEL_KEY)),
        api_mode=_text(runtime.get(API_MODE_KEY)), fallback_active=_flag(runtime.get(FALLBACK_ACTIVE_KEY)),
    )


def parse_cache_clock(raw: str | None) -> CacheClock:
    """Return the tier and confidence of a prompt_cache_clock blob."""
    LOGGER.debug("parse_cache_clock(%d chars)", len(raw or ""))
    body = _json_object(raw) if raw else None
    return CacheClock(
        tier=_text((body or {}).get(TIER_KEY)), confidence=_text((body or {}).get(CONFIDENCE_KEY))
    )


def parse_tool_pin(raw: str | None) -> ToolPin | None:
    """Return the tool pin raw holds, or None if it isn't one.

    A session's tool_names column is a content hash into system_prompts,
    so raw is the resolved blob: {"version", "tools", ...}.
    """
    LOGGER.debug("parse_tool_pin(%d chars)", len(raw or ""))
    body = _json_object(raw) if raw else None
    if body is None or not isinstance(body.get(TOOLS_KEY), list):
        return None
    names = tuple(sorted(_pin_tool_names(body[TOOLS_KEY])))
    return ToolPin(version=_text(body.get(VERSION_KEY)), tool_names=names)


# PRIVATE FUNCTIONS
def _json_value(raw: str | None):
    """Return raw decoded as JSON, or None if it doesn't decode."""
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError) as e:
        LOGGER.debug("not JSON", exc_info=e)
        return None


def _json_object(raw: str | None) -> dict | None:
    """Return raw decoded as a JSON object, or None for anything else."""
    decoded = _json_value(raw)
    return decoded if isinstance(decoded, dict) else None


def _tool_call(entry: dict) -> ToolCall:
    """Return one tool_calls entry as a ToolCall."""
    function = entry.get(FUNCTION_KEY)
    function = function if isinstance(function, dict) else {}
    arguments = _json_object(function.get(ARGUMENTS_KEY)) or {}
    return ToolCall(
        name=_text(function.get(NAME_KEY)), path=_text(arguments.get(PATH_KEY)),
        skill_name=_text(arguments.get(NAME_KEY)),
    )


def _result_failed(body: dict) -> bool:
    """Return True if body reports a failed call."""
    status = body.get(STATUS_KEY)
    exit_code = body.get(EXIT_CODE_KEY)
    return bool(
        (status is not None and status != STATUS_SUCCESS)
        or (exit_code is not None and exit_code != EXIT_CODE_OK)
        or body.get(NOT_FOUND_KEY) is True
    )


def _duration(body: dict) -> float | None:
    """Return body's duration_seconds as a float, or None if it has none."""
    value = body.get(DURATION_KEY)
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _pin_tool_names(tools: list) -> tuple[str, ...]:
    """Return the function names of a tool pin's tools array."""
    names = []
    for entry in tools:
        function = entry.get(FUNCTION_KEY) if isinstance(entry, dict) else None
        name = _text(function.get(NAME_KEY)) if isinstance(function, dict) else None
        if name:
            names.append(name)
    return tuple(names)


def _text(value) -> str | None:
    """Return value if it is a string, else None."""
    return value if isinstance(value, str) else None


def _flag(value) -> bool | None:
    """Return value if it is a bool, else None (absent, not False)."""
    return value if isinstance(value, bool) else None
