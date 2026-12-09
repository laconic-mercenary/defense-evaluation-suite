# (C) %COMPANY%
"""Tests for metrics.py."""

import db
import json
import metrics
import unittest

# CONSTS
SESSION_ID = "session-1"
CHILD_SESSION_ID = "session-child"
MODEL = "test-model"
READ_PATH = "/case/evidence/syslog.log"


# PRIVATE FUNCTIONS
def _session(**overrides) -> db.SessionRow:
    """Return a SessionRow with quiet defaults and the given overrides."""
    fields = {
        "id": SESSION_ID, "started_at": 100.0, "ended_at": 200.0, "end_reason": "agent_close",
        "message_count": 0, "tool_call_count": 0, "input_tokens": 0, "output_tokens": 0,
        "cache_read_tokens": 0, "cache_write_tokens": 0, "reasoning_tokens": 0, "api_call_count": 0,
        "estimated_cost_usd": None, "actual_cost_usd": None, "model": MODEL, "model_config": None,
        "system_prompt_hash": None, "tool_names": None, "parent_session_id": None, "rewind_count": 0,
        "compression_fallback_streak": 0, "compression_ineffective_count": 0,
        "compression_overload_streak": 0, "compression_failure_error": None,
        "prompt_cache_clock": None, "profile_name": "default", "source": "local",
        "created_source": "tui", "cwd": "/case", "git_branch": None, "git_repo_root": None,
    }
    fields.update(overrides)
    return db.SessionRow(**fields)


def _message(role: str, timestamp: float, **overrides) -> db.MessageRow:
    """Return a MessageRow with quiet defaults and the given overrides."""
    fields = {
        "id": int(timestamp), "role": role, "content": "", "tool_calls": None, "tool_name": None,
        "tool_call_id": None, "timestamp": timestamp, "finish_reason": None, "display_kind": None,
        "display_metadata": None, "display_order": int(timestamp), "active": 1, "compacted": 0,
        "token_count": None,
    }
    fields.update(overrides)
    return db.MessageRow(**fields)


def _usage(task: str, **overrides) -> db.UsageRow:
    """Return a UsageRow for one task with the given overrides."""
    fields = {
        "model": MODEL, "task": task, "billing_provider": "anthropic", "api_call_count": 1,
        "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0,
        "reasoning_tokens": 0, "estimated_cost_usd": 0.0, "actual_cost_usd": 0.0,
        "cost_status": "estimated", "cost_source": "official_docs_snapshot",
    }
    fields.update(overrides)
    return db.UsageRow(**fields)


def _tool_calls(*calls: tuple[str, dict]) -> str:
    """Return calls as a stored tool_calls blob."""
    return json.dumps([
        {"function": {"name": name, "arguments": json.dumps(arguments)}} for name, arguments in calls
    ])


def _failed_turn(timestamp: float, layer: str | None = None, code: str | None = None) -> db.MessageRow:
    """Return a failed-turn boundary row, with an error surface if given."""
    surface = json.dumps({"error_surface": {"layer": layer, "code": code}}) if layer or code else None
    return _message(
        "assistant", timestamp, display_kind=metrics.DISPLAY_KIND_FAILED_TURN, display_metadata=surface
    )


def _telemetry(**overrides) -> metrics.Telemetry:
    """Return a Telemetry with empty defaults and the given overrides."""
    fields = {
        "session": _session(), "messages": (), "usage": (), "admissions": (),
        "lineage_session_ids": (SESSION_ID,), "archived_message_count": 0,
        "system_prompt": None, "tool_pin_blob": None,
    }
    fields.update(overrides)
    return metrics.Telemetry(**fields)


# TYPES
class BuildCostTest(unittest.TestCase):
    """Tests for build_cost."""

    def test_agent_and_overhead_are_separated(self) -> None:
        """The runtime's own auxiliary calls are not the agent's spend."""
        usage = (
            _usage("", api_call_count=13, estimated_cost_usd=0.92),
            _usage("cache_warm", api_call_count=3, estimated_cost_usd=0.08),
        )
        cost = metrics.build_cost(usage, _session(estimated_cost_usd=1.0))
        self.assertEqual(cost.agent.api_calls, 13)
        self.assertEqual(cost.overhead.api_calls, 3)
        self.assertEqual(cost.overhead_tasks, ("cache_warm=1",))

    def test_moa_tasks_count_as_the_agent(self) -> None:
        """With Mixture-of-Agents on, the moa_* tasks are the agent working."""
        usage = (_usage(""), _usage("moa_aggregator", api_call_count=4))
        cost = metrics.build_cost(usage, _session())
        self.assertEqual(cost.agent.api_calls, 5)
        self.assertEqual(cost.overhead.api_calls, 0)

    def test_session_row_cost_is_reported_separately(self) -> None:
        """The sessions row's conflated total is kept for contrast, not used."""
        usage = (_usage("", estimated_cost_usd=0.92), _usage("cache_warm", estimated_cost_usd=0.08))
        cost = metrics.build_cost(usage, _session(estimated_cost_usd=1.0))
        self.assertEqual(cost.session_row_cost_usd, 1.0)
        self.assertAlmostEqual(cost.agent.estimated_cost_usd, 0.92)

    def test_cache_hit_ratio_uses_agent_rows_only(self) -> None:
        """Cache-warm reads don't inflate the agent's cache hit ratio."""
        usage = (
            _usage("", input_tokens=0, cache_read_tokens=75, cache_write_tokens=25),
            _usage("cache_warm", cache_read_tokens=1000),
        )
        self.assertEqual(metrics.build_cost(usage, _session()).cache_hit_ratio, 0.75)

    def test_no_usage_rows_leaves_ratios_unmeasured(self) -> None:
        """A session that recorded no usage reports None, not zero."""
        cost = metrics.build_cost((), _session())
        self.assertIsNone(cost.cache_hit_ratio)
        self.assertIsNone(cost.reasoning_share)
        self.assertEqual(cost.usage_rows, 0)

    def test_reasoning_share_of_output(self) -> None:
        """Reasoning tokens are reported as a share of output tokens."""
        usage = (_usage("", output_tokens=200, reasoning_tokens=50),)
        self.assertEqual(metrics.build_cost(usage, _session()).reasoning_share, 0.25)


class LatencyTest(unittest.TestCase):
    """Tests for build_latency and its parts."""

    def test_gap_before_each_assistant_row(self) -> None:
        """A turn's latency is the gap from the row before its assistant row."""
        messages = (_message("user", 100.0), _message("assistant", 110.0), _message("tool", 111.0))
        self.assertEqual(metrics.assistant_gaps(messages), (10.0,))

    def test_transcript_wall_time_not_session_span(self) -> None:
        """Wall time comes from the transcript; the session span is kept apart
        because a reaper stamps ended_at long after the run went quiet.
        """
        messages = (_message("user", 100.0), _message("assistant", 110.0))
        latency = metrics.build_latency(messages, _session(ended_at=9999.0))
        self.assertEqual(latency.transcript_wall_seconds, 10.0)
        self.assertEqual(latency.session_span_seconds, 9899.0)

    def test_one_message_has_no_wall_time(self) -> None:
        """A single row can't span anything, so wall time is unmeasured."""
        self.assertIsNone(metrics.transcript_wall_seconds((_message("user", 100.0),)))

    def test_tool_durations_come_from_the_results(self) -> None:
        """Durations are read from the tool's own result, not from timestamps."""
        body = json.dumps({"status": "success", "duration_seconds": 2.5})
        messages = (_message("tool", 101.0, content=body),)
        self.assertEqual(metrics.tool_durations(messages), (2.5,))

    def test_p90_is_one_of_the_measurements(self) -> None:
        """The p90 is a measured value, never interpolated between points."""
        latency = metrics.build_latency(
            (_message("user", 0.0), _message("assistant", 1.0), _message("user", 1.0),
             _message("assistant", 11.0)), _session())
        self.assertIn(latency.turn_latency_p90_seconds, (1.0, 10.0))

    def test_out_of_order_timestamps_are_flagged(self) -> None:
        """Clock order disagreeing with transcript order makes every gap suspect."""
        messages = (_message("user", 110.0, display_order=1), _message("assistant", 100.0, display_order=2))
        self.assertFalse(metrics.build_latency(messages, _session()).timestamps_monotonic)


class ReliabilityTest(unittest.TestCase):
    """Tests for build_reliability and its parts."""

    def test_environment_failure_is_not_the_agent(self) -> None:
        """A billing failure voids the run rather than scoring against the agent."""
        messages = (_message("user", 100.0), _failed_turn(101.0, "billing", "billing"))
        reliability = metrics.build_reliability(messages, _session())
        self.assertEqual(reliability.environment_voids, 1)
        self.assertEqual(reliability.model_side_failures, 0)
        self.assertEqual(reliability.failed_turn_surfaces, ("billing/billing=1",))

    def test_model_side_failure_is_counted_as_one(self) -> None:
        """A context overflow is the model's own failure."""
        messages = (_message("user", 100.0), _failed_turn(101.0, "provider", "context_overflow"))
        reliability = metrics.build_reliability(messages, _session())
        self.assertEqual(reliability.model_side_failures, 1)
        self.assertEqual(reliability.environment_voids, 0)

    def test_boundary_without_metadata_is_an_interruption(self) -> None:
        """A turn Hermes closed with no verdict was interrupted, not failed."""
        messages = (_message("user", 100.0), _failed_turn(101.0))
        reliability = metrics.build_reliability(messages, _session())
        self.assertEqual(reliability.interrupted_turns, 1)
        self.assertEqual(reliability.failed_turn_surfaces, (f"{metrics.INTERRUPTED_LABEL}=1",))

    def test_safety_refusals_are_their_own_count(self) -> None:
        """A provider refusal is a distinct display kind, not a failed turn."""
        messages = (_message("assistant", 101.0, display_kind=metrics.DISPLAY_KIND_CONTENT_REFUSED),)
        reliability = metrics.build_reliability(messages, _session())
        self.assertEqual(reliability.safety_refusals, 1)
        self.assertEqual(reliability.failed_turns, 0)

    def test_tool_failures_have_their_own_denominator(self) -> None:
        """A plain-text tool result is counted as unparsable, not as a success."""
        messages = (
            _message("tool", 101.0, content=json.dumps({"exit_code": 1})),
            _message("tool", 102.0, content="plain text output"),
        )
        reliability = metrics.build_reliability(messages, _session())
        self.assertEqual((reliability.tool_rows, reliability.tool_failures), (2, 1))
        self.assertEqual(reliability.tool_rows_unparsable, 1)

    def test_truncation_is_counted(self) -> None:
        """Output the agent never fully saw is reported."""
        messages = (_message("tool", 101.0, content=json.dumps({"truncated": True})),)
        self.assertEqual(metrics.build_reliability(messages, _session()).truncation_events, 1)

    def test_reaped_session_is_not_a_clean_finish(self) -> None:
        """Every recoverable end reason means the session never closed cleanly."""
        self.assertFalse(metrics.is_clean_finish(_session(end_reason="startup_orphan_reap")))
        self.assertFalse(metrics.is_clean_finish(_session(end_reason=None)))
        self.assertTrue(metrics.is_clean_finish(_session(end_reason="tui_close")))

    def test_missing_finish_reason_is_counted_on_assistant_rows_only(self) -> None:
        """A user row has no finish reason to miss."""
        messages = (_message("user", 100.0), _message("assistant", 101.0, finish_reason="stop"))
        self.assertEqual(metrics.build_reliability(messages, _session()).finish_reason_missing, 0)


class ContextTest(unittest.TestCase):
    """Tests for build_context."""

    def test_archived_rows_and_cache_tier(self) -> None:
        """Compacted-out rows and the cache tier come through."""
        session = _session(prompt_cache_clock=json.dumps({"tier": "5m", "confidence": "proven"}))
        context = metrics.build_context(session, 4)
        self.assertEqual(context.rows_compacted_out, 4)
        self.assertEqual(context.prompt_cache_tier, "5m")

    def test_compression_counters_carry_through(self) -> None:
        """A non-zero compression counter is the signal, so it is reported as is."""
        context = metrics.build_context(_session(compression_overload_streak=2), 0)
        self.assertEqual(context.compression_overload_streak, 2)


class ToolsTest(unittest.TestCase):
    """Tests for build_tools and its parts."""

    def test_calls_by_name_and_batching(self) -> None:
        """Tool rows are counted by name; batch width comes from the call array."""
        messages = (
            _message("assistant", 101.0, tool_calls=_tool_calls(
                ("read_file", {"path": "a"}), ("read_file", {"path": "b"}))),
            _message("tool", 102.0, tool_name="read_file"),
            _message("tool", 103.0, tool_name="read_file"),
        )
        tools = metrics.build_tools(messages)
        self.assertEqual(tools.calls_by_name, ("read_file=2",))
        self.assertEqual((tools.batch_width_max, tools.rows_with_calls), (2, 1))

    def test_skills_loaded(self) -> None:
        """A skill_view call records which skill reached the model."""
        messages = (_message("assistant", 101.0, tool_calls=_tool_calls(("skill_view", {"name": "s1"}))),)
        self.assertEqual(metrics.build_tools(messages).skills_loaded, ("s1",))

    def test_no_skills_loaded_is_the_finding(self) -> None:
        """No skill call means no skill reached the model, however many were mounted."""
        messages = (_message("assistant", 101.0, tool_calls=_tool_calls(("read_file", {"path": "a"}))),)
        self.assertEqual(metrics.build_tools(messages).skills_loaded, ())

    def test_redundant_reads_need_a_repeat(self) -> None:
        """A path read once is not redundant; read twice, it is."""
        once = (_message("assistant", 101.0, tool_calls=_tool_calls(("read_file", {"path": READ_PATH}))),)
        twice = (_message("assistant", 101.0, tool_calls=_tool_calls(
            ("read_file", {"path": READ_PATH}), ("read_file", {"path": READ_PATH}))),)
        self.assertEqual(metrics.build_tools(once).redundant_reads, ())
        self.assertEqual(metrics.build_tools(twice).redundant_reads, (f"{READ_PATH}=2",))

    def test_unparsable_call_rows_are_counted(self) -> None:
        """A tool_calls blob that doesn't decode is reported, not dropped."""
        messages = (_message("assistant", 101.0, tool_calls="not json"),)
        self.assertEqual(metrics.build_tools(messages).tool_calls_unparsable, 1)


class ProvenanceTest(unittest.TestCase):
    """Tests for build_provenance and its parts."""

    def test_route_and_pin(self) -> None:
        """The route that answered and the tool pin that was offered come through."""
        telemetry = _telemetry(
            session=_session(
                model_config=json.dumps({"gateway_runtime": {"provider": "anthropic", "fallback_active": True}}),
                tool_names="pin-hash"),
            tool_pin_blob=json.dumps({"version": "0.23.6", "tools": [{"function": {"name": "skill_view"}}]}),
        )
        provenance = metrics.build_provenance(telemetry)
        self.assertIs(provenance.route_fallback_active, True)
        self.assertEqual(provenance.hermes_version, "0.23.6")
        self.assertEqual(provenance.skills_tools_present, ("skill_view",))

    def test_skills_index_present_is_three_valued(self) -> None:
        """A prompt that wasn't stored is unknown, not 'no skills listed'."""
        self.assertIsNone(metrics.build_provenance(_telemetry()).skills_index_present)
        listed = _telemetry(system_prompt="## Skills\n<available_skills>")
        self.assertTrue(metrics.build_provenance(listed).skills_index_present)
        bare = _telemetry(system_prompt="no index here")
        self.assertFalse(metrics.build_provenance(bare).skills_index_present)

    def test_rewind_reading_tells_a_refusal_from_an_operator(self) -> None:
        """Hermes bumps rewind_count for both, so the refusal row decides."""
        session = _session(rewind_count=1)
        refused = (_message("assistant", 101.0, display_kind=metrics.DISPLAY_KIND_CONTENT_REFUSED),)
        self.assertEqual(metrics.rewind_reading(session, refused), metrics.REWIND_READING_REFUSAL)
        self.assertEqual(metrics.rewind_reading(session, ()), metrics.REWIND_READING_OPERATOR)
        self.assertEqual(metrics.rewind_reading(_session(), ()), metrics.REWIND_READING_CLEAN)

    def test_steering_admissions_are_counted_apart_from_queueing(self) -> None:
        """A queued submission is the normal path; steer and redirect are not."""
        admissions = (
            db.AdmissionRow(intent="queue", status="terminal", outcome="completed"),
            db.AdmissionRow(intent="steer", status="terminal", outcome="completed"),
        )
        provenance = metrics.build_provenance(_telemetry(admissions=admissions))
        self.assertEqual(provenance.steering_admissions, 1)
        self.assertIn("queue/terminal/completed=1", provenance.admissions)

    def test_a_child_session_means_the_run_is_not_one_session(self) -> None:
        """A delegated child holds tokens and tool calls this session's rows don't."""
        one = metrics.build_provenance(_telemetry())
        many = metrics.build_provenance(_telemetry(lineage_session_ids=(SESSION_ID, CHILD_SESSION_ID)))
        self.assertTrue(one.run_is_one_session)
        self.assertFalse(many.run_is_one_session)


class BuildMetricsTest(unittest.TestCase):
    """Tests for build_metrics."""

    def test_every_section_is_present(self) -> None:
        """One call produces all six sections plus the session's identity."""
        built = metrics.build_metrics(_telemetry(messages=(_message("user", 100.0),)))
        self.assertEqual(built.session_id, SESSION_ID)
        self.assertEqual(built.message_rows, 1)
        for section in (built.cost, built.latency, built.reliability, built.context,
                        built.tools, built.provenance):
            self.assertIsNotNone(section)

    def test_per_message_tokens_are_reported_as_unavailable(self) -> None:
        """Hermes's write path never supplies them, so the report says so
        rather than printing zeros.
        """
        built = metrics.build_metrics(_telemetry(messages=(_message("user", 100.0),)))
        self.assertFalse(built.per_message_tokens_available)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
