# (C) %COMPANY%
"""Tests for collect.py."""

import collect
import db
import unittest

from unittest.mock import patch

# CONSTS
SESSION_ID = "session-1"
PROMPT_HASH = "prompt-hash"
PIN_HASH = "pin-hash"


# PRIVATE FUNCTIONS
def _session_row() -> db.SessionRow:
    """Return a SessionRow carrying both content hashes to resolve."""
    return db.SessionRow(
        id=SESSION_ID, started_at=100.0, ended_at=200.0, end_reason="agent_close", message_count=0,
        tool_call_count=0, input_tokens=0, output_tokens=0, cache_read_tokens=0,
        cache_write_tokens=0, reasoning_tokens=0, api_call_count=0, estimated_cost_usd=None,
        actual_cost_usd=None, model=None, model_config=None, system_prompt_hash=PROMPT_HASH,
        tool_names=PIN_HASH, parent_session_id=None, rewind_count=0,
        compression_fallback_streak=0, compression_ineffective_count=0,
        compression_overload_streak=0, compression_failure_error=None, prompt_cache_clock=None,
        profile_name=None, source=None, created_source=None, cwd=None, git_branch=None,
        git_repo_root=None,
    )


def _message_row() -> db.MessageRow:
    """Return one message row."""
    return db.MessageRow(
        id=1, role="user", content="hello", tool_calls=None, tool_name=None, tool_call_id=None,
        timestamp=101.0, finish_reason=None, display_kind=None, display_metadata=None,
        display_order=1, active=1, compacted=0, token_count=None,
    )


def _blob(_conn, content_hash: str | None) -> str | None:
    """Return a distinct blob per hash, so a swap would be visible."""
    return {PROMPT_HASH: "## Skills", PIN_HASH: "{}"}.get(content_hash)


# TYPES
class CollectTelemetryTest(unittest.TestCase):
    """Tests for collect_telemetry."""

    def test_every_source_is_gathered(self) -> None:
        """One call brings back messages, usage, admissions, lineage, the
        archived count and both resolved blobs.
        """
        with patch.object(db, "query_messages", return_value=(_message_row(),)), \
             patch.object(db, "query_usage", return_value=()), \
             patch.object(db, "query_admissions", return_value=()), \
             patch.object(db, "query_lineage", return_value=(SESSION_ID,)), \
             patch.object(db, "query_archived_count", return_value=3), \
             patch.object(db, "query_blob", side_effect=_blob):
            telemetry = collect.collect_telemetry(None, _session_row())
        self.assertEqual(len(telemetry.messages), 1)
        self.assertEqual(telemetry.archived_message_count, 3)

    def test_blobs_are_resolved_by_their_own_hash(self) -> None:
        """The system prompt and the tool pin are both stored in system_prompts,
        so each has to be read with its own hash, not the other's.
        """
        with patch.object(db, "query_messages", return_value=()), \
             patch.object(db, "query_usage", return_value=()), \
             patch.object(db, "query_admissions", return_value=()), \
             patch.object(db, "query_lineage", return_value=(SESSION_ID,)), \
             patch.object(db, "query_archived_count", return_value=0), \
             patch.object(db, "query_blob", side_effect=_blob):
            telemetry = collect.collect_telemetry(None, _session_row())
        self.assertEqual(telemetry.system_prompt, "## Skills")
        self.assertEqual(telemetry.tool_pin_blob, "{}")

    def test_first_error_is_returned(self) -> None:
        """A failed query stops the gather and comes back as itself."""
        error = RuntimeError("boom")
        with patch.object(db, "query_messages", return_value=error):
            result = collect.collect_telemetry(None, _session_row())
        self.assertIs(result, error)

    def test_a_later_error_is_returned_too(self) -> None:
        """Every query's error is checked, not just the first call's."""
        error = RuntimeError("boom")
        with patch.object(db, "query_messages", return_value=()), \
             patch.object(db, "query_usage", return_value=()), \
             patch.object(db, "query_admissions", return_value=()), \
             patch.object(db, "query_lineage", return_value=(SESSION_ID,)), \
             patch.object(db, "query_archived_count", return_value=error):
            result = collect.collect_telemetry(None, _session_row())
        self.assertIs(result, error)

    def test_a_blob_error_is_returned(self) -> None:
        """A failure resolving a content hash is an error, not a missing blob."""
        error = RuntimeError("boom")
        with patch.object(db, "query_messages", return_value=()), \
             patch.object(db, "query_usage", return_value=()), \
             patch.object(db, "query_admissions", return_value=()), \
             patch.object(db, "query_lineage", return_value=(SESSION_ID,)), \
             patch.object(db, "query_archived_count", return_value=0), \
             patch.object(db, "query_blob", return_value=error):
            result = collect.collect_telemetry(None, _session_row())
        self.assertIs(result, error)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
