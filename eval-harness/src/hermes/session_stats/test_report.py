# (C) %COMPANY%
"""Tests for report.py."""

import db
import metrics
import report
import unittest

# CONSTS
SESSION_ID = "session-1"


# PRIVATE FUNCTIONS
def _message_row(
    message_id: int, role: str, timestamp: float, content: str = "",
    tool_calls: str | None = None, display_kind: str | None = None,
) -> db.MessageRow:
    """Return a MessageRow with only the fields a given test cares about set."""
    return db.MessageRow(
        id=message_id, role=role, content=content, tool_calls=tool_calls, tool_name=None,
        tool_call_id=None, timestamp=timestamp, finish_reason=None, display_kind=display_kind,
        display_metadata=None, display_order=message_id, active=1, compacted=0, token_count=None,
    )


def _metrics() -> metrics.Metrics:
    """Return a Metrics with every section empty: report.py only carries it."""
    session = db.SessionRow(
        id=SESSION_ID, started_at=100.0, ended_at=200.0, end_reason="agent_close", message_count=0,
        tool_call_count=0, input_tokens=0, output_tokens=0, cache_read_tokens=0,
        cache_write_tokens=0, reasoning_tokens=0, api_call_count=0, estimated_cost_usd=None,
        actual_cost_usd=None, model="test-model", model_config=None, system_prompt_hash=None,
        tool_names=None, parent_session_id=None, rewind_count=0, compression_fallback_streak=0,
        compression_ineffective_count=0, compression_overload_streak=0,
        compression_failure_error=None, prompt_cache_clock=None, profile_name="default",
        source="local", created_source="tui", cwd="/case", git_branch=None, git_repo_root=None,
    )
    return metrics.build_metrics(metrics.Telemetry(
        session=session, messages=(), usage=(), admissions=(), lineage_session_ids=(SESSION_ID,),
        archived_message_count=0, system_prompt=None, tool_pin_blob=None,
    ))


# TYPES
class IsToolCallTest(unittest.TestCase):
    """Tests for _is_tool_call."""

    def test_user_message_is_not_a_tool_call(self) -> None:
        """A plain user message is not a tool call."""
        self.assertFalse(report._is_tool_call(_message_row(1, "user", 100.0)))

    def test_assistant_text_is_not_a_tool_call(self) -> None:
        """An assistant text reply with no tool_calls is not a tool call."""
        self.assertFalse(report._is_tool_call(_message_row(1, "assistant", 100.0)))

    def test_assistant_with_tool_calls_is_a_tool_call(self) -> None:
        """An assistant message carrying tool_calls is a tool call."""
        self.assertTrue(report._is_tool_call(_message_row(1, "assistant", 100.0, tool_calls="[...]")))

    def test_tool_role_is_a_tool_call(self) -> None:
        """A tool-result message is a tool call, even with no tool_calls column."""
        self.assertTrue(report._is_tool_call(_message_row(1, "tool", 100.0)))


class BuildMessageRowsTest(unittest.TestCase):
    """Tests for build_message_rows."""

    def test_first_message_has_zero_elapsed(self) -> None:
        """The first message's elapsed time is 0.0, not measured against nothing."""
        rows = report.build_message_rows((_message_row(1, "user", 100.0),))
        self.assertEqual(rows[0].time_elapsed_seconds, 0.0)

    def test_elapsed_is_gap_since_previous(self) -> None:
        """Each later row's elapsed time is the gap since the row before it."""
        messages = (_message_row(1, "user", 100.0), _message_row(2, "assistant", 107.5))
        rows = report.build_message_rows(messages)
        self.assertEqual(rows[1].time_elapsed_seconds, 7.5)

    def test_content_and_identity_carry_through(self) -> None:
        """message_id, type and content map straight from the source row."""
        rows = report.build_message_rows((_message_row(42, "user", 100.0, content="hello"),))
        self.assertEqual(rows[0].message_id, 42)
        self.assertEqual(rows[0].type, "user")
        self.assertEqual(rows[0].content, "hello")

    def test_display_kind_is_reported(self) -> None:
        """A Hermes-authored boundary is stored with role assistant, so the
        display kind has to travel with it or it reads as the model's words.
        """
        boundary = _message_row(1, "assistant", 100.0, content="not processed", display_kind="failed_turn")
        self.assertEqual(report.build_message_rows((boundary,))[0].display_kind, "failed_turn")


class BuildReportTest(unittest.TestCase):
    """Tests for build_report."""

    def test_metrics_only_by_default(self) -> None:
        """With no transcript asked for, the report carries no messages at all."""
        built = report.build_report(_metrics(), None)
        self.assertEqual(built.metrics.session_id, SESSION_ID)
        self.assertIsNone(built.messages)

    def test_transcript_included_when_given(self) -> None:
        """Messages are reported only when they were passed in."""
        messages = (_message_row(1, "user", 100.0), _message_row(2, "assistant", 105.0))
        built = report.build_report(_metrics(), messages)
        self.assertEqual(len(built.messages), 2)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
