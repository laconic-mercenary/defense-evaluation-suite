# (C) %COMPANY%
"""Tests for grading_log.py."""

import config
import contextlib
import grading_log
import io
import json
import logging
import report
import reply
import tempfile
import unittest

from pathlib import Path

# CONSTS
HASH = "0" * 64
GRADE_LINE = '{"question": 1}'


# TYPES
class OpenLogTest(unittest.TestCase):
    """Tests for open_log."""

    def tearDown(self) -> None:
        """Detach whatever handler the test attached, so tests don't share a file."""
        for handler in list(grading_log.GRADE_LOGGER.handlers):
            grading_log.GRADE_LOGGER.removeHandler(handler)
            handler.close()

    def test_creates_the_file_and_records_a_grade(self) -> None:
        """The file is created in the run directory and a recorded grade is one line."""
        with tempfile.TemporaryDirectory() as tmp:
            path = grading_log.open_log(Path(tmp))
            self.assertEqual(path, Path(tmp) / grading_log.LOG_FILENAME)
            grading_log.record_grade(GRADE_LINE)
            self.assertEqual(path.read_text(encoding="utf-8").strip().splitlines(), [GRADE_LINE])

    def test_does_not_reach_the_normal_log(self) -> None:
        """Grades never propagate to the root logger, open or not."""
        self.assertFalse(grading_log.GRADE_LOGGER.propagate)

    def test_a_second_call_keeps_the_first_file(self) -> None:
        """Opening twice in one process does not switch files mid-run."""
        with tempfile.TemporaryDirectory() as tmp:
            first = grading_log.open_log(Path(tmp))
            second = grading_log.open_log(Path(tmp) / "second")
            grading_log.record_grade(GRADE_LINE)
            self.assertEqual(first.read_text(encoding="utf-8").strip().count("\n"), 0)
            self.assertFalse(second.exists())

    def test_returns_the_error_when_the_directory_cannot_be_made(self) -> None:
        """A run directory that doesn't exist returns the OSError."""
        with tempfile.TemporaryDirectory() as tmp:
            result = grading_log.open_log(Path(tmp) / "missing")
            self.assertIsInstance(result, Exception)


class EmitTest(unittest.TestCase):
    """Tests for report.emit writing to both destinations."""

    def tearDown(self) -> None:
        """Detach whatever handler the test attached, so tests don't share a file."""
        for handler in list(grading_log.GRADE_LOGGER.handlers):
            grading_log.GRADE_LOGGER.removeHandler(handler)
            handler.close()

    def test_stdout_and_the_file_are_identical(self) -> None:
        """One serialization reaches both, so a captured stdout matches the file."""
        with tempfile.TemporaryDirectory() as tmp:
            path = grading_log.open_log(Path(tmp))
            captured = io.StringIO()
            with contextlib.redirect_stdout(captured):
                report.emit(_grade_record())
            self.assertEqual(
                captured.getvalue().splitlines(),
                path.read_text(encoding="utf-8").splitlines(),
            )

    def test_the_line_is_the_whole_record(self) -> None:
        """What lands in the file parses back to the record's own fields."""
        with tempfile.TemporaryDirectory() as tmp:
            path = grading_log.open_log(Path(tmp))
            with contextlib.redirect_stdout(io.StringIO()):
                report.emit(_grade_record())
            written = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(written["question"], 1)
            self.assertEqual(written["run"]["run_id"], "20261125T041233Z-a1b2c3")

    def test_a_grade_emitted_before_the_log_is_open_is_not_logged(self) -> None:
        """With no handler the grade is dropped, not sent to the root logger.

        emit's own debug line is expected there; the grade itself is not. A
        grade carries verbatim rubric conditions, so it must never reach the
        console or the judge log.
        """
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertLogs(logging.getLogger(), level=logging.DEBUG) as caught:
                report.emit(_grade_record())
        self.assertNotIn(grading_log.GRADE_LOGGER.name, [r.name for r in caught.records])


# PRIVATE FUNCTIONS
def _grade_record() -> report.GradeRecord:
    """Return one grade record, enough to serialize."""
    return report.GradeRecord(
        run=report.RunInfo(
            run_id="20261125T041233Z-a1b2c3",
            answer_file="/cases/foo/QUESTION_ANSWERS.md",
            reading_rules_version=report.READING_RULES_VERSION,
            judge_config=config.JudgeConfig(
                model_name="qwen", provider_url="http://localhost", model_version="v1",
                k=1, max_tokens=1024, temperature=0.0,
            ),
            hashes=report.Hashes(
                answer_file=HASH, rubric=HASH, briefing=HASH,
                grader_agents=HASH, system_prompt=HASH, user_prompt=HASH,
            ),
        ),
        question=1,
        heading="Q1 - who logged in",
        max_points=10,
        repeat=1,
        verdict=reply.Verdict(usable=True, reason=reply.VERDICT_QUOTE_FROM_ANSWER),
        points=10.0,
        provisional=False,
        reply=reply.Reply(
            rubric_quote="the full credit condition", answer_quote="the answer",
            reasons="it matched", band=reply.BAND_FULL, confidence="high",
        ),
        condition=report.Condition(
            band_label="**Full credit:**", text="the full credit condition",
            at="/cases/foo/grading_schema.md:12",
        ),
        answer_citation=report.AnswerCitation(
            at="/cases/foo/QUESTION_ANSWERS.md:4", match=report.MATCH_EXACT, coverage=1.0,
        ),
    )


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
