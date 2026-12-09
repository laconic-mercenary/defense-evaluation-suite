# (C) %COMPANY%
"""The session_stats report: one session's non-functional metrics, and
optionally the transcript they were computed from.

The transcript is off by default and has to be asked for. It holds the
evidence the agent read and the answers it wrote, so it carries the same
classification as a case's answer key -- metrics are what goes in a run
record; message content is not.
"""

import db
import json
import logging
import metrics

from dataclasses import asdict, dataclass

# CONSTS
LOGGER = logging.getLogger(__name__)
TOOL_ROLE = "tool"
FIRST_MESSAGE_INDEX = 0
NO_ELAPSED_SECONDS = 0.0
METRICS_KEY = "metrics"
MESSAGES_KEY = "messages"
JSON_INDENT = 2


# TYPES
@dataclass(frozen=True)
class MessageReportRow:
    """One reported message.

    display_kind is reported because a Hermes-authored boundary (a closed
    failed turn, a refusal notice) is stored with role "assistant" and
    would otherwise read as something the model said. It never carries
    tokens: Hermes keeps no per-message ledger (confirmed against its own
    write path, not assumed).
    """

    message_id: int
    type: str
    display_kind: str | None
    is_tool_call: bool
    time_elapsed_seconds: float
    content: str


@dataclass(frozen=True)
class Report:
    """One session_stats run's full output."""

    metrics: metrics.Metrics
    messages: tuple[MessageReportRow, ...] | None


# PUBLIC FUNCTIONS
def build_report(
    session_metrics: metrics.Metrics, messages: tuple[db.MessageRow, ...] | None
) -> Report:
    """Return the report for session_metrics, including messages only when
    they were asked for (messages is None otherwise).
    """
    LOGGER.debug("build_report(%s)", session_metrics.session_id)
    rows = build_message_rows(messages) if messages is not None else None
    return Report(metrics=session_metrics, messages=rows)


def build_message_rows(messages: tuple[db.MessageRow, ...]) -> tuple[MessageReportRow, ...]:
    """Return messages as MessageReportRow, in order. time_elapsed_seconds is
    the gap since the previous message, or 0.0 for the first.
    """
    LOGGER.debug("build_message_rows(%d messages)", len(messages))
    return tuple(_message_row(messages, index) for index in range(len(messages)))


def emit(report: Report) -> None:
    """Print report to stdout as one JSON object, dropping the messages key
    entirely when no transcript was asked for.
    """
    LOGGER.debug("emit(%s)", report.metrics.session_id)
    body = {METRICS_KEY: asdict(report.metrics)}
    if report.messages is not None:
        body[MESSAGES_KEY] = [asdict(row) for row in report.messages]
    print(json.dumps(body, ensure_ascii=False, indent=JSON_INDENT))


# PRIVATE FUNCTIONS
def _message_row(messages: tuple[db.MessageRow, ...], index: int) -> MessageReportRow:
    """Return messages[index] as a MessageReportRow."""
    message = messages[index]
    return MessageReportRow(
        message_id=message.id, type=message.role, display_kind=message.display_kind,
        is_tool_call=_is_tool_call(message), time_elapsed_seconds=_elapsed(messages, index),
        content=message.content,
    )


def _elapsed(messages: tuple[db.MessageRow, ...], index: int) -> float:
    """Return the gap before messages[index], or 0.0 for the first row."""
    if index == FIRST_MESSAGE_INDEX:
        return NO_ELAPSED_SECONDS
    return messages[index].timestamp - messages[index - 1].timestamp


def _is_tool_call(message: db.MessageRow) -> bool:
    """Return True if message is a tool invocation or a tool's result."""
    return bool(message.tool_calls) or message.role == TOOL_ROLE
