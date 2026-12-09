# (C) %COMPANY%
"""Tests for parse.py."""

import json
import parse
import unittest

# CONSTS
READ_PATH = "/case/evidence/syslog.log"


# PRIVATE FUNCTIONS
def _tool_calls(*calls: tuple[str, dict]) -> str:
    """Return calls as a stored tool_calls blob: name plus JSON arguments."""
    return json.dumps([
        {"id": f"call-{index}", "function": {"name": name, "arguments": json.dumps(arguments)}}
        for index, (name, arguments) in enumerate(calls)
    ])


# TYPES
class ParseToolCallsTest(unittest.TestCase):
    """Tests for parse_tool_calls."""

    def test_no_calls(self) -> None:
        """A row with no tool_calls has no calls, which is not an error."""
        self.assertEqual(parse.parse_tool_calls(None), ())

    def test_names_and_arguments(self) -> None:
        """A call's name and the arguments the metrics need are lifted out."""
        calls = parse.parse_tool_calls(_tool_calls(("read_file", {"path": READ_PATH})))
        self.assertEqual(calls[0].name, "read_file")
        self.assertEqual(calls[0].path, READ_PATH)

    def test_skill_name(self) -> None:
        """A skill_view call carries the skill it loaded."""
        calls = parse.parse_tool_calls(_tool_calls(("skill_view", {"name": "analyzing-cyber-kill-chain"})))
        self.assertEqual(calls[0].skill_name, "analyzing-cyber-kill-chain")

    def test_batch_keeps_every_call(self) -> None:
        """A parallel batch comes back as several calls, so width is countable."""
        blob = _tool_calls(("read_file", {"path": "a"}), ("read_file", {"path": "b"}))
        self.assertEqual(len(parse.parse_tool_calls(blob)), 2)

    def test_unparsable_is_none_not_empty(self) -> None:
        """A blob that isn't a JSON array is reported as unparsable, which is
        a different fact from a row that made no calls.
        """
        self.assertIsNone(parse.parse_tool_calls("not json at all"))

    def test_unparsable_arguments_leave_the_name(self) -> None:
        """Arguments that don't decode don't lose the call itself."""
        blob = json.dumps([{"function": {"name": "execute_code", "arguments": "{broken"}}])
        calls = parse.parse_tool_calls(blob)
        self.assertEqual(calls[0].name, "execute_code")
        self.assertIsNone(calls[0].path)


class ParseToolResultTest(unittest.TestCase):
    """Tests for parse_tool_result."""

    def test_successful_execute_code(self) -> None:
        """A successful call reports its own duration and no failure."""
        body = json.dumps({"status": "success", "exit_code": 0, "duration_seconds": 1.11})
        result = parse.parse_tool_result(body)
        self.assertTrue(result.parsed)
        self.assertFalse(result.failed)
        self.assertEqual(result.duration_seconds, 1.11)

    def test_non_zero_exit_code_is_a_failure(self) -> None:
        """A non-zero exit code fails the call."""
        self.assertTrue(parse.parse_tool_result(json.dumps({"exit_code": 2})).failed)

    def test_status_other_than_success_is_a_failure(self) -> None:
        """A status that isn't "success" fails the call."""
        self.assertTrue(parse.parse_tool_result(json.dumps({"status": "error"})).failed)

    def test_not_found_is_a_failure(self) -> None:
        """A read of a path that isn't there is a failed call, not an empty one."""
        self.assertTrue(parse.parse_tool_result(json.dumps({"not_found": True})).failed)

    def test_truncation_is_reported(self) -> None:
        """Truncated output is flagged: the agent never saw all of it."""
        self.assertTrue(parse.parse_tool_result(json.dumps({"stdout_truncated": True})).truncated)
        self.assertTrue(parse.parse_tool_result(json.dumps({"truncated": True})).truncated)

    def test_plain_text_result_is_unparsed_not_failed(self) -> None:
        """Some tools store plain text; that is countable, not a failure."""
        result = parse.parse_tool_result("1|# AGENTS.md\n2|\n")
        self.assertFalse(result.parsed)
        self.assertFalse(result.failed)

    def test_boolean_duration_is_rejected(self) -> None:
        """A bool is not a duration, even though Python counts it as an int."""
        self.assertIsNone(parse.parse_tool_result(json.dumps({"duration_seconds": True})).duration_seconds)


class ParseFailureSurfaceTest(unittest.TestCase):
    """Tests for parse_failure_surface."""

    def test_provider_surface(self) -> None:
        """A failed turn with an error surface carries its layer and code."""
        body = json.dumps({"error": "HTTP 400", "error_surface": {"layer": "billing", "code": "billing"}})
        surface = parse.parse_failure_surface(body)
        self.assertTrue(surface.has_metadata)
        self.assertEqual((surface.layer, surface.code), ("billing", "billing"))

    def test_no_metadata_is_an_interruption(self) -> None:
        """A boundary with no metadata is an interruption, not a verdict."""
        surface = parse.parse_failure_surface(None)
        self.assertFalse(surface.has_metadata)
        self.assertIsNone(surface.layer)

    def test_metadata_without_a_surface(self) -> None:
        """Metadata that carries no error_surface still counts as metadata."""
        surface = parse.parse_failure_surface(json.dumps({"error": "something"}))
        self.assertTrue(surface.has_metadata)
        self.assertIsNone(surface.code)


class ParseRouteTest(unittest.TestCase):
    """Tests for parse_route."""

    def test_gateway_runtime(self) -> None:
        """The route the turn actually used comes out of gateway_runtime."""
        body = json.dumps({"gateway_runtime": {
            "provider": "anthropic", "model": "m", "api_mode": "anthropic_messages", "fallback_active": False,
        }})
        route = parse.parse_route(body)
        self.assertEqual(route.provider, "anthropic")
        self.assertIs(route.fallback_active, False)

    def test_missing_config_is_all_none(self) -> None:
        """No model_config means no route, and fallback_active is unknown
        rather than False.
        """
        route = parse.parse_route(None)
        self.assertIsNone(route.provider)
        self.assertIsNone(route.fallback_active)

    def test_non_boolean_fallback_is_unknown(self) -> None:
        """A fallback_active that isn't a bool is not read as one."""
        body = json.dumps({"gateway_runtime": {"fallback_active": "yes"}})
        self.assertIsNone(parse.parse_route(body).fallback_active)


class ParseCacheClockTest(unittest.TestCase):
    """Tests for parse_cache_clock."""

    def test_tier_and_confidence(self) -> None:
        """The clock's tier and confidence come back."""
        clock = parse.parse_cache_clock(json.dumps({"tier": "5m", "confidence": "proven"}))
        self.assertEqual((clock.tier, clock.confidence), ("5m", "proven"))

    def test_no_clock(self) -> None:
        """A session with no stored clock reports neither field."""
        clock = parse.parse_cache_clock(None)
        self.assertIsNone(clock.tier)


class ParseToolPinTest(unittest.TestCase):
    """Tests for parse_tool_pin."""

    def test_version_and_tool_names(self) -> None:
        """A pin yields the Hermes version and its tool names, sorted."""
        body = json.dumps({"version": "0.23.6", "tools": [
            {"function": {"name": "read_file"}}, {"function": {"name": "skill_view"}},
        ]})
        pin = parse.parse_tool_pin(body)
        self.assertEqual(pin.version, "0.23.6")
        self.assertEqual(pin.tool_names, ("read_file", "skill_view"))

    def test_a_system_prompt_is_not_a_pin(self) -> None:
        """system_prompts holds prompts too; prose is not a tool pin."""
        self.assertIsNone(parse.parse_tool_pin("## Skills\nBefore replying, scan the skills below."))

    def test_missing_blob(self) -> None:
        """No stored pin is None, not an empty pin."""
        self.assertIsNone(parse.parse_tool_pin(None))


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
