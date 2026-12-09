# (C) %COMPANY%
"""The non-functional metrics of one Hermes session, computed from its rows.

Non-functional throughout: cost, latency, reliability, context pressure,
tool economy and run provenance. Nothing here looks at whether the agent
answered anything correctly.

Every function is pure -- rows in, dataclass out -- so each metric is
testable without a database.
"""

import db
import logging
import parse
import statistics

from collections import Counter
from dataclasses import dataclass

# CONSTS
LOGGER = logging.getLogger(__name__)
ROLE_ASSISTANT = "assistant"
ROLE_TOOL = "tool"
DISPLAY_KIND_FAILED_TURN = "failed_turn"
DISPLAY_KIND_CONTENT_REFUSED = "content_refused"
FINISH_REASON_LENGTH = "length"
READ_TOOL_NAME = "read_file"
SKILLS_INDEX_MARKER = "## Skills"
# A failed turn is a transcript boundary, not a verdict: Hermes writes one whenever a durable turn
# ended without an assistant reply. These codes are the model's own failures (agent/turn_failure_copy
# .py SITE_FAILURE_CODES); the layers below are the environment's, and void a run rather than score
# against the agent.
MODEL_SIDE_FAILURE_CODES = frozenset({
    "context_overflow", "truncated", "empty_response", "invalid_response", "loop_error",
})
ENVIRONMENT_FAILURE_LAYERS = frozenset({"billing", "auth", "gateway_connection"})
# session_model_usage.task of the agent's own calls. "" is the turn loop; the moa_* tasks are the
# agent too when Mixture-of-Agents is on. Every other task is the runtime's (cache_warm,
# title_generation, background_review), which the sessions row folds into one total.
AGENT_USAGE_TASKS = frozenset({"", "moa_reference", "moa_aggregator"})
SKILL_TOOL_NAMES = frozenset({"skill_view", "skill_manage"})
SKILLS_TOOLSET_NAMES = frozenset({"skills_list", "skill_view", "skill_manage"})
STEERING_INTENTS = frozenset({"steer", "redirect"})
# Every one of these means the session never closed cleanly, so ended_at is the reaper's clock,
# not the run's (persistence/sqlite/conversation/_store/sql_common.py _RECOVERABLE_END_REASONS).
RECOVERABLE_END_REASONS = frozenset({
    "agent_close", "ws_orphan_reap", "superseded_by_resume", "startup_orphan_reap",
})
P90_FRACTION = 0.9
MIN_ROWS_FOR_GAP = 2
MIN_REPEATS_FOR_REDUNDANT_READ = 2
LABEL_FORMAT = "{key}={count}"
SURFACE_FORMAT = "{layer}/{code}"
ADMISSION_FORMAT = "{intent}/{status}/{outcome}"
INTERRUPTED_LABEL = "interrupted/no-metadata"
UNKNOWN_FIELD = "?"
REWIND_READING_CLEAN = "no rewind"
REWIND_READING_REFUSAL = "a safety refusal left the context"
REWIND_READING_OPERATOR = "an operator rewound a turn"


# TYPES
@dataclass(frozen=True)
class Telemetry:
    """Every row session_stats reads for one session, before any arithmetic."""

    session: db.SessionRow
    messages: tuple[db.MessageRow, ...]
    usage: tuple[db.UsageRow, ...]
    admissions: tuple[db.AdmissionRow, ...]
    lineage_session_ids: tuple[str, ...]
    archived_message_count: int
    system_prompt: str | None
    tool_pin_blob: str | None


@dataclass(frozen=True)
class TokenTotals:
    """One group of session_model_usage rows, summed."""

    api_calls: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    reasoning_tokens: int
    estimated_cost_usd: float


@dataclass(frozen=True)
class CostMetrics:
    """Token and cost economy, with the agent's own spend separated from
    the runtime's auxiliary calls.
    """

    usage_rows: int
    agent: TokenTotals
    overhead: TokenTotals
    overhead_tasks: tuple[str, ...]
    overhead_cost_share: float | None
    cache_hit_ratio: float | None
    reasoning_share: float | None
    cost_status: tuple[str, ...]
    cost_source: tuple[str, ...]
    session_row_cost_usd: float | None


@dataclass(frozen=True)
class LatencyMetrics:
    """How long the run took, measured from the transcript rather than from
    ended_at, which a reaper may stamp days later.
    """

    turn_count: int
    turn_latency_median_seconds: float | None
    turn_latency_p90_seconds: float | None
    turn_latency_max_seconds: float | None
    model_seconds_total: float | None
    transcript_wall_seconds: float | None
    model_time_share: float | None
    timestamps_monotonic: bool
    tool_duration_count: int
    tool_duration_total_seconds: float | None
    tool_duration_max_seconds: float | None
    session_span_seconds: float | None


@dataclass(frozen=True)
class ReliabilityMetrics:
    """Turns that did not complete, bucketed by whose fault they were."""

    assistant_rows: int
    failed_turns: int
    failed_turn_surfaces: tuple[str, ...]
    model_side_failures: int
    environment_voids: int
    interrupted_turns: int
    safety_refusals: int
    finish_reason_missing: int
    finish_reason_length: int
    tool_rows: int
    tool_rows_unparsable: int
    tool_failures: int
    truncation_events: int
    end_reason: str | None
    clean_finish: bool


@dataclass(frozen=True)
class ContextMetrics:
    """Pressure on the model's context window during the run."""

    rows_compacted_out: int
    compression_fallback_streak: int
    compression_ineffective_count: int
    compression_overload_streak: int
    compression_failure_error: str | None
    prompt_cache_tier: str | None
    prompt_cache_confidence: str | None


@dataclass(frozen=True)
class ToolMetrics:
    """What the agent did with its tools: counts and batching, not outcomes."""

    calls_by_name: tuple[str, ...]
    rows_with_calls: int
    batch_width_mean: float | None
    batch_width_max: int | None
    skills_loaded: tuple[str, ...]
    redundant_reads: tuple[str, ...]
    tool_calls_unparsable: int


@dataclass(frozen=True)
class ProvenanceMetrics:
    """What configuration produced this run, and whether anything moved it."""

    model: str | None
    route_provider: str | None
    route_model: str | None
    route_api_mode: str | None
    route_fallback_active: bool | None
    system_prompt_hash: str | None
    system_prompt_bytes: int | None
    skills_index_present: bool | None
    tool_pin_hash: str | None
    hermes_version: str | None
    tool_count: int | None
    skills_tools_present: tuple[str, ...]
    rewind_count: int
    rewind_reading: str
    admissions: tuple[str, ...]
    steering_admissions: int
    lineage_session_ids: tuple[str, ...]
    run_is_one_session: bool
    cwd: str | None
    git_branch: str | None
    git_repo_root: str | None
    profile_name: str | None
    source: str | None
    created_source: str | None


@dataclass(frozen=True)
class Metrics:
    """One session's full non-functional metric set."""

    session_id: str
    started_at: float
    message_rows: int
    per_message_tokens_available: bool
    cost: CostMetrics
    latency: LatencyMetrics
    reliability: ReliabilityMetrics
    context: ContextMetrics
    tools: ToolMetrics
    provenance: ProvenanceMetrics


# PUBLIC FUNCTIONS
def build_metrics(telemetry: Telemetry) -> Metrics:
    """Return every non-functional metric of telemetry's session."""
    LOGGER.debug("build_metrics(%s)", telemetry.session.id)
    messages = telemetry.messages
    return Metrics(
        session_id=telemetry.session.id, started_at=telemetry.session.started_at,
        message_rows=len(messages), per_message_tokens_available=_has_message_tokens(messages),
        cost=build_cost(telemetry.usage, telemetry.session),
        latency=build_latency(messages, telemetry.session),
        reliability=build_reliability(messages, telemetry.session),
        context=build_context(telemetry.session, telemetry.archived_message_count),
        tools=build_tools(messages), provenance=build_provenance(telemetry),
    )


def build_cost(usage: tuple[db.UsageRow, ...], session: db.SessionRow) -> CostMetrics:
    """Return usage split into the agent's spend and the runtime's.

    session's own token columns are reported only as session_row_cost_usd,
    for contrast: they fold every task into one total.
    """
    LOGGER.debug("build_cost(%d usage rows)", len(usage))
    agent = tuple(row for row in usage if row.task in AGENT_USAGE_TASKS)
    overhead = tuple(row for row in usage if row.task not in AGENT_USAGE_TASKS)
    agent_totals, overhead_totals = token_totals(agent), token_totals(overhead)
    return CostMetrics(
        usage_rows=len(usage), agent=agent_totals, overhead=overhead_totals,
        overhead_tasks=_labels(Counter(row.task for row in overhead)),
        overhead_cost_share=_ratio(
            overhead_totals.estimated_cost_usd,
            overhead_totals.estimated_cost_usd + agent_totals.estimated_cost_usd),
        cache_hit_ratio=_cache_hit_ratio(agent_totals),
        reasoning_share=_ratio(agent_totals.reasoning_tokens, agent_totals.output_tokens),
        cost_status=_distinct(row.cost_status for row in usage),
        cost_source=_distinct(row.cost_source for row in usage),
        session_row_cost_usd=session.estimated_cost_usd,
    )


def token_totals(rows: tuple[db.UsageRow, ...]) -> TokenTotals:
    """Return rows summed field by field."""
    LOGGER.debug("token_totals(%d rows)", len(rows))
    return TokenTotals(
        api_calls=_sum(rows, "api_call_count"), input_tokens=_sum(rows, "input_tokens"),
        output_tokens=_sum(rows, "output_tokens"), cache_read_tokens=_sum(rows, "cache_read_tokens"),
        cache_write_tokens=_sum(rows, "cache_write_tokens"),
        reasoning_tokens=_sum(rows, "reasoning_tokens"),
        estimated_cost_usd=_sum(rows, "estimated_cost_usd"),
    )


def build_latency(messages: tuple[db.MessageRow, ...], session: db.SessionRow) -> LatencyMetrics:
    """Return the run's timings, measured from the transcript."""
    LOGGER.debug("build_latency(%d messages)", len(messages))
    gaps = assistant_gaps(messages)
    wall = transcript_wall_seconds(messages)
    durations = tool_durations(messages)
    return LatencyMetrics(
        turn_count=len(gaps), turn_latency_median_seconds=_median(gaps),
        turn_latency_p90_seconds=_quantile(gaps, P90_FRACTION), turn_latency_max_seconds=_max(gaps),
        model_seconds_total=sum(gaps) if gaps else None, transcript_wall_seconds=wall,
        model_time_share=_ratio(sum(gaps), wall) if gaps else None,
        timestamps_monotonic=_is_monotonic(messages), tool_duration_count=len(durations),
        tool_duration_total_seconds=sum(durations) if durations else None,
        tool_duration_max_seconds=_max(durations), session_span_seconds=_session_span(session),
    )


def assistant_gaps(messages: tuple[db.MessageRow, ...]) -> tuple[float, ...]:
    """Return the gap before each assistant row, in transcript order.

    An assistant row is written when its turn completes, so the gap from
    the row before it is that turn's latency plus the runtime's overhead.
    """
    LOGGER.debug("assistant_gaps(%d messages)", len(messages))
    return tuple(
        messages[index].timestamp - messages[index - 1].timestamp
        for index in range(1, len(messages)) if messages[index].role == ROLE_ASSISTANT
    )


def transcript_wall_seconds(messages: tuple[db.MessageRow, ...]) -> float | None:
    """Return first-to-last message seconds, or None with fewer than two rows."""
    LOGGER.debug("transcript_wall_seconds(%d messages)", len(messages))
    if len(messages) < MIN_ROWS_FOR_GAP:
        return None
    return messages[-1].timestamp - messages[0].timestamp


def tool_durations(messages: tuple[db.MessageRow, ...]) -> tuple[float, ...]:
    """Return every duration a tool result reported for itself."""
    LOGGER.debug("tool_durations(%d messages)", len(messages))
    results = (parse.parse_tool_result(row.content) for row in messages if row.role == ROLE_TOOL)
    return tuple(result.duration_seconds for result in results if result.duration_seconds is not None)


def build_reliability(
    messages: tuple[db.MessageRow, ...], session: db.SessionRow
) -> ReliabilityMetrics:
    """Return the run's failures, bucketed by the layer that caused them."""
    LOGGER.debug("build_reliability(%d messages)", len(messages))
    surfaces = failure_surfaces(messages)
    assistant = tuple(row for row in messages if row.role == ROLE_ASSISTANT)
    tool_rows = tuple(parse.parse_tool_result(row.content) for row in messages if row.role == ROLE_TOOL)
    return ReliabilityMetrics(
        assistant_rows=len(assistant), failed_turns=len(surfaces),
        failed_turn_surfaces=_labels(Counter(_surface_label(s) for s in surfaces)),
        model_side_failures=sum(1 for s in surfaces if s.code in MODEL_SIDE_FAILURE_CODES),
        environment_voids=sum(1 for s in surfaces if s.layer in ENVIRONMENT_FAILURE_LAYERS),
        interrupted_turns=sum(1 for s in surfaces if not s.has_metadata),
        safety_refusals=sum(1 for row in messages if row.display_kind == DISPLAY_KIND_CONTENT_REFUSED),
        finish_reason_missing=sum(1 for row in assistant if row.finish_reason is None),
        finish_reason_length=sum(1 for row in assistant if row.finish_reason == FINISH_REASON_LENGTH),
        tool_rows=len(tool_rows), tool_rows_unparsable=sum(1 for r in tool_rows if not r.parsed),
        tool_failures=sum(1 for r in tool_rows if r.failed),
        truncation_events=sum(1 for r in tool_rows if r.truncated),
        end_reason=session.end_reason, clean_finish=is_clean_finish(session),
    )


def failure_surfaces(messages: tuple[db.MessageRow, ...]) -> tuple[parse.FailureSurface, ...]:
    """Return the error surface of every failed-turn boundary in messages."""
    LOGGER.debug("failure_surfaces(%d messages)", len(messages))
    return tuple(
        parse.parse_failure_surface(row.display_metadata)
        for row in messages if row.display_kind == DISPLAY_KIND_FAILED_TURN
    )


def is_clean_finish(session: db.SessionRow) -> bool:
    """Return True if session closed on its own rather than being recovered
    or reaped. An unset end_reason means it never closed at all.
    """
    LOGGER.debug("is_clean_finish(%s)", session.id)
    return session.end_reason is not None and session.end_reason not in RECOVERABLE_END_REASONS


def build_context(session: db.SessionRow, archived_message_count: int) -> ContextMetrics:
    """Return what the run cost the context window."""
    LOGGER.debug("build_context(%s)", session.id)
    clock = parse.parse_cache_clock(session.prompt_cache_clock)
    return ContextMetrics(
        rows_compacted_out=archived_message_count,
        compression_fallback_streak=session.compression_fallback_streak,
        compression_ineffective_count=session.compression_ineffective_count,
        compression_overload_streak=session.compression_overload_streak,
        compression_failure_error=session.compression_failure_error,
        prompt_cache_tier=clock.tier, prompt_cache_confidence=clock.confidence,
    )


def build_tools(messages: tuple[db.MessageRow, ...]) -> ToolMetrics:
    """Return the run's tool-call economy."""
    LOGGER.debug("build_tools(%d messages)", len(messages))
    batches = call_batches(messages)
    widths = tuple(len(batch) for batch in batches if batch)
    calls = tuple(call for batch in batches for call in batch)
    return ToolMetrics(
        calls_by_name=_labels(Counter(row.tool_name for row in messages if row.role == ROLE_TOOL)),
        rows_with_calls=len(widths), batch_width_mean=_mean(widths), batch_width_max=_max(widths),
        skills_loaded=skills_loaded(calls), redundant_reads=redundant_reads(calls),
        tool_calls_unparsable=unparsable_call_rows(messages),
    )


def call_batches(messages: tuple[db.MessageRow, ...]) -> tuple[tuple[parse.ToolCall, ...], ...]:
    """Return the tool calls of each assistant row that made any, one tuple
    per row, so batching width is the length of each.
    """
    LOGGER.debug("call_batches(%d messages)", len(messages))
    parsed = (parse.parse_tool_calls(row.tool_calls) for row in messages if row.role == ROLE_ASSISTANT)
    return tuple(batch for batch in parsed if batch)


def skills_loaded(calls: tuple[parse.ToolCall, ...]) -> tuple[str, ...]:
    """Return the skill names the run loaded, in call order.

    Empty is the finding, not a gap: it means no skill reached the model
    however many were mounted.
    """
    LOGGER.debug("skills_loaded(%d calls)", len(calls))
    return tuple(
        call.skill_name or UNKNOWN_FIELD for call in calls if call.name in SKILL_TOOL_NAMES
    )


def redundant_reads(calls: tuple[parse.ToolCall, ...]) -> tuple[str, ...]:
    """Return each path the run read more than once, with its count."""
    LOGGER.debug("redundant_reads(%d calls)", len(calls))
    paths = Counter(call.path for call in calls if call.name == READ_TOOL_NAME and call.path)
    repeated = Counter({
        path: count for path, count in paths.items() if count >= MIN_REPEATS_FOR_REDUNDANT_READ
    })
    return _labels(repeated)


def unparsable_call_rows(messages: tuple[db.MessageRow, ...]) -> int:
    """Return how many assistant rows carried tool_calls that didn't decode."""
    LOGGER.debug("unparsable_call_rows(%d messages)", len(messages))
    return sum(
        1 for row in messages
        if row.role == ROLE_ASSISTANT and parse.parse_tool_calls(row.tool_calls) is None
    )


def build_provenance(telemetry: Telemetry) -> ProvenanceMetrics:
    """Return what configuration produced the run, and what moved it."""
    LOGGER.debug("build_provenance(%s)", telemetry.session.id)
    session = telemetry.session
    route = parse.parse_route(session.model_config)
    pin = parse.parse_tool_pin(telemetry.tool_pin_blob)
    return ProvenanceMetrics(
        model=session.model, route_provider=route.provider, route_model=route.model,
        route_api_mode=route.api_mode, route_fallback_active=route.fallback_active,
        system_prompt_hash=session.system_prompt_hash,
        system_prompt_bytes=_blob_size(telemetry.system_prompt),
        skills_index_present=_skills_index_present(telemetry.system_prompt),
        tool_pin_hash=session.tool_names, hermes_version=pin.version if pin else None,
        tool_count=len(pin.tool_names) if pin else None,
        skills_tools_present=_skills_tools(pin), rewind_count=session.rewind_count,
        rewind_reading=rewind_reading(session, telemetry.messages),
        admissions=_labels(Counter(_admission_label(row) for row in telemetry.admissions)),
        steering_admissions=sum(1 for row in telemetry.admissions if row.intent in STEERING_INTENTS),
        lineage_session_ids=telemetry.lineage_session_ids,
        run_is_one_session=len(telemetry.lineage_session_ids) <= 1,
        cwd=session.cwd, git_branch=session.git_branch, git_repo_root=session.git_repo_root,
        profile_name=session.profile_name, source=session.source, created_source=session.created_source,
    )


def rewind_reading(session: db.SessionRow, messages: tuple[db.MessageRow, ...]) -> str:
    """Return why the session's rewind_count is what it is.

    Hermes bumps it both when an operator rewinds a turn and when a
    safety-refused turn leaves the model context, so a refusal row is what
    tells the two apart.
    """
    LOGGER.debug("rewind_reading(%s)", session.id)
    if not session.rewind_count:
        return REWIND_READING_CLEAN
    refused = any(row.display_kind == DISPLAY_KIND_CONTENT_REFUSED for row in messages)
    return REWIND_READING_REFUSAL if refused else REWIND_READING_OPERATOR


# PRIVATE FUNCTIONS
def _has_message_tokens(messages: tuple[db.MessageRow, ...]) -> bool:
    """Return True if any message row carries its own token count.

    Hermes's write path never supplies one, so this is False on every real
    session: per-turn token curves are not available at any granularity.
    """
    return any(row.token_count is not None for row in messages)


def _sum(rows: tuple, field: str) -> float:
    """Return the sum of field over rows, treating NULL as zero."""
    return sum(getattr(row, field) or 0 for row in rows)


def _cache_hit_ratio(totals: TokenTotals) -> float | None:
    """Return cache reads as a share of every prompt token billed."""
    prompt_tokens = totals.cache_read_tokens + totals.cache_write_tokens + totals.input_tokens
    return _ratio(totals.cache_read_tokens, prompt_tokens)


def _ratio(numerator: float, denominator: float | None) -> float | None:
    """Return numerator/denominator, or None when there is nothing to divide by."""
    if not denominator:
        return None
    return numerator / denominator


def _distinct(values) -> tuple[str, ...]:
    """Return the distinct non-empty values, sorted."""
    return tuple(sorted({value for value in values if value}))


def _labels(counts: Counter) -> tuple[str, ...]:
    """Return counts as sorted "key=count" labels, skipping unnamed keys."""
    return tuple(
        LABEL_FORMAT.format(key=key, count=count)
        for key, count in sorted(counts.items()) if key is not None
    )


def _surface_label(surface: parse.FailureSurface) -> str:
    """Return one failure surface as a "layer/code" label."""
    if not surface.has_metadata:
        return INTERRUPTED_LABEL
    return SURFACE_FORMAT.format(
        layer=surface.layer or UNKNOWN_FIELD, code=surface.code or UNKNOWN_FIELD
    )


def _admission_label(row: db.AdmissionRow) -> str:
    """Return one admission as an "intent/status/outcome" label."""
    return ADMISSION_FORMAT.format(
        intent=row.intent, status=row.status, outcome=row.outcome or UNKNOWN_FIELD
    )


def _session_span(session: db.SessionRow) -> float | None:
    """Return ended_at minus started_at, which is provenance and not a
    duration: a reaper stamps ended_at long after the run went quiet.
    """
    if session.ended_at is None:
        return None
    return session.ended_at - session.started_at


def _blob_size(blob: str | None) -> int | None:
    """Return the length of blob, or None if it wasn't stored."""
    return len(blob) if blob is not None else None


def _skills_index_present(system_prompt: str | None) -> bool | None:
    """Return whether the system prompt listed any skills, or None if the
    prompt wasn't stored for this session.
    """
    if system_prompt is None:
        return None
    return SKILLS_INDEX_MARKER in system_prompt


def _skills_tools(pin: parse.ToolPin | None) -> tuple[str, ...]:
    """Return which of the skills tools the session's tool pin exposed."""
    if pin is None:
        return ()
    return tuple(sorted(SKILLS_TOOLSET_NAMES.intersection(pin.tool_names)))


def _median(values: tuple[float, ...]) -> float | None:
    """Return the median of values, or None if there are none."""
    return statistics.median(values) if values else None


def _mean(values: tuple[float, ...]) -> float | None:
    """Return the mean of values, or None if there are none."""
    return statistics.mean(values) if values else None


def _max(values: tuple[float, ...]) -> float | None:
    """Return the largest of values, or None if there are none."""
    return max(values) if values else None


def _quantile(values: tuple[float, ...], fraction: float) -> float | None:
    """Return the value at fraction through sorted values (nearest-rank, so
    it is one of the measurements and never interpolated from three points).
    """
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(fraction * len(ordered)))]


def _is_monotonic(messages: tuple[db.MessageRow, ...]) -> bool:
    """Return True if every row's timestamp is at or after the row before it.

    False means transcript order and clock order disagree, and every gap
    below it is suspect.
    """
    return all(
        messages[index].timestamp >= messages[index - 1].timestamp
        for index in range(1, len(messages))
    )
