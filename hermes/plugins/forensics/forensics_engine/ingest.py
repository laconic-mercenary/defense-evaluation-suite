# (C) %COMPANY%
"""Ingest an evidence root into a case database (doc/DESIGN.md §4–§6).

Walks the root without following links, reads archives in place, sniffs
every file, parses what it can and records every file it saw — parsed,
skipped or not parsed, with a reason (R4: nothing silently skipped).
"""

import collections
import logging
import os
import sqlite3
import sys

from . import archive, formats, store, strings, winevt, zeek
from .records import Record, Unparsed
from .store import STATUS_NOT_PARSED, STATUS_PARSED, STATUS_SKIPPED, Source
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import BinaryIO, Iterable, Iterator

# CONSTS
LOGGER = logging.getLogger(__name__)
PARSERS = MappingProxyType({formats.FORMAT_WINEVT: winevt.parse, formats.FORMAT_ZEEK: zeek.parse})
BATCH_SIZE = 5000
MEMBER_PREFIX = "./"
REASON_UNKNOWN_FORMAT = "unknown_format"
REASON_EMPTY = "empty"
REASON_SYMLINK = "symlink"
REASON_NOT_REGULAR = "not_regular_file"
REASON_ARCHIVE_ERROR = "archive_error"
REASON_UNREADABLE = "unreadable"
REASON_DUPLICATE = "duplicate_of:{original}"
KNOWN_UNPARSED = MappingProxyType({
    formats.FORMAT_GZIP: (STATUS_NOT_PARSED, "nested_archive"),
    formats.FORMAT_APPLEDOUBLE: (STATUS_SKIPPED, "macos_metadata"),
})
REASON_COUNT = "{reason}:{count}"
NEWLINE = "\n"
REASON_SEP = ","
NO_FORMAT = ""
NO_MEMBER = ""
NO_REASON = ""
ERROR_OUTSIDE_BASE = "ingest root is outside the directory the investigation started in"
ERROR_MISSING_ROOT = "ingest root does not exist"
EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2
ARG_COUNT = 3


# TYPES
@dataclass(frozen=True)
class Input:
    """One stream to ingest: its display path, archive member (or ""), and size."""

    path: str
    member: str
    size: int


# PUBLIC FUNCTIONS
def ingest(conn: sqlite3.Connection, base: Path, root: str) -> tuple[Source, ...] | Exception:
    """Ingest `root` (relative to `base`) once; later calls return the existing report.

    The root is checked on every call (R9), even when nothing new is ingested.
    """
    LOGGER.debug("ingest(%s, %r)", base, root)
    resolved = resolve_root(base, root)
    done = resolved if isinstance(resolved, Exception) else store.has_sources(conn)
    if isinstance(done, Exception):
        return done
    if done:
        return store.list_sources(conn)
    anchor = base.resolve()
    for path in walk(resolved):
        result = ingest_file(conn, anchor, path)
        if isinstance(result, Exception):
            return result
    deduplicated = drop_duplicates(conn)
    return deduplicated if isinstance(deduplicated, Exception) else store.list_sources(conn)


def drop_duplicates(conn: sqlite3.Connection) -> int | Exception:
    """Skip parsed sources whose records equal an earlier source's; return how many.

    An agent that unpacks an archive next to itself would otherwise have
    every record indexed twice. The first copy seen (the walk is sorted)
    keeps its events and citations; later copies stay in the report (R4).
    """
    LOGGER.debug("drop_duplicates()")
    sources = store.parsed_sources(conn)
    digests = sources if isinstance(sources, Exception) else tuple(
        (source_id, display, store.source_digest(conn, source_id)) for source_id, display in sources)
    failed = digests if isinstance(digests, Exception) else next(
        (digest for _, _, digest in digests if isinstance(digest, Exception)), None)
    if failed is not None:
        return failed
    duplicates = duplicates_of(digests)
    for source_id, original in duplicates:
        marked = store.mark_duplicate(conn, source_id, REASON_DUPLICATE.format(original=original))
        if isinstance(marked, Exception):
            return marked
    return len(duplicates)


def duplicates_of(digests: tuple[tuple[int, str, str], ...]) -> tuple[tuple[int, str], ...]:
    """`(id, original display path)` for each source whose digest an earlier source had."""
    LOGGER.debug("duplicates_of(%d)", len(digests))
    first_seen = {}
    for _, display, digest in digests:
        first_seen.setdefault(digest, display)
    return tuple((source_id, first_seen[digest]) for source_id, display, digest in digests
                 if first_seen[digest] != display)


def resolve_root(base: Path, root: str) -> Path | Exception:
    """`root` resolved against `base`; it must exist and stay inside `base` (R9)."""
    LOGGER.debug("resolve_root(%s, %r)", base, root)
    resolved = (base / root).resolve()
    if not resolved.is_relative_to(base.resolve()):
        LOGGER.error("cannot ingest %s: outside %s", resolved, base)
        return ValueError(ERROR_OUTSIDE_BASE)
    if not resolved.exists():
        LOGGER.error("cannot ingest %s: it does not exist", resolved)
        return FileNotFoundError(ERROR_MISSING_ROOT)
    return resolved


def walk(root: Path) -> Iterator[Path]:
    """Every file under `root` in sorted order; symlinks are yielded, never followed."""
    LOGGER.debug("walk(%s)", root)
    if not root.is_dir():
        yield root
        return
    for current, dirs, files in os.walk(root, followlinks=False):
        dirs.sort()
        linked_dirs = [name for name in dirs if (Path(current) / name).is_symlink()]
        for name in sorted(files + linked_dirs):
            yield Path(current) / name


def ingest_file(conn: sqlite3.Connection, base: Path, path: Path) -> int | Exception:
    """Ingest one file on disk: a symlink is reported, an archive is opened, else parsed."""
    LOGGER.debug("ingest_file(%s)", path)
    display = path.relative_to(base).as_posix()
    if path.is_symlink():
        return record_unparsed(conn, Input(display, NO_MEMBER, 0), STATUS_NOT_PARSED, REASON_SYMLINK)
    if archive.is_archive(path) is True:  # an error was logged there; the file is then read plainly
        return ingest_archive(conn, path, display)
    return ingest_plain(conn, path, display)


def ingest_plain(conn: sqlite3.Connection, path: Path, display: str) -> int | Exception:
    """Ingest a regular file that is not an archive."""
    LOGGER.debug("ingest_plain(%s)", path)
    try:
        size = path.stat().st_size
        handle = open(path, "rb")
    except OSError as err:
        LOGGER.error("cannot read %s", path, exc_info=err)
        return record_unparsed(conn, Input(display, NO_MEMBER, 0), STATUS_NOT_PARSED, REASON_UNREADABLE)
    with handle:
        return ingest_stream(conn, Input(display, NO_MEMBER, size), handle)


def ingest_archive(conn: sqlite3.Connection, path: Path, display: str) -> int | Exception:
    """Ingest every member of an archive; a damaged archive is reported, not fatal."""
    LOGGER.debug("ingest_archive(%s)", path)
    for item in archive.members(path):
        if isinstance(item, Exception):  # members read so far stay; the damage is reported
            return record_unparsed(conn, Input(display, NO_MEMBER, 0), STATUS_NOT_PARSED,
                                   REASON_ARCHIVE_ERROR)
        result = ingest_member(conn, display, *item)
        if isinstance(result, Exception):
            return result
    return 0


def ingest_member(conn: sqlite3.Connection, display: str, member: archive.Member,
                  stream: BinaryIO | None) -> int | Exception:
    """Ingest one archive member; directories are structure, not evidence."""
    LOGGER.debug("ingest_member(%s, %s)", display, member.name)
    if member.is_dir:
        return 0
    item = Input(display, member.name.removeprefix(MEMBER_PREFIX), member.size)
    if stream is None:
        return record_unparsed(conn, item, STATUS_NOT_PARSED, REASON_NOT_REGULAR)
    return ingest_stream(conn, item, stream)


def ingest_stream(conn: sqlite3.Connection, item: Input, stream: BinaryIO) -> int | Exception:
    """Sniff a stream; parse it into the database if its format is known."""
    LOGGER.debug("ingest_stream(%s, %s)", item.path, item.member)
    fmt = formats.sniff(stream.peek(formats.HEAD_BYTES)[:formats.HEAD_BYTES])
    if fmt not in formats.PARSEABLE_FORMATS:
        status, reason = classify(fmt, item.size)
        return record_unparsed(conn, item, status, reason, fmt or NO_FORMAT)
    source = Source(item.path, item.member, fmt, STATUS_PARSED, NO_REASON, item.size, 0, 0)
    source_id = store.add_source(conn, source)
    if isinstance(source_id, Exception):
        return source_id
    return load(conn, source_id, PARSERS[fmt](stream, item.member or item.path))


def load(conn: sqlite3.Connection, source_id: int,
         items: Iterable[Record | Unparsed]) -> int | Exception:
    """Store parsed records in batches, then the source's counts and unparsed reasons."""
    LOGGER.debug("load(%d)", source_id)
    bad, records = collections.Counter(), 0
    for batch in batches(source_id, items, bad):
        added = store.add_events(conn, batch)
        if isinstance(added, Exception):
            return added
        records += added
    return store.finish_source(conn, source_id, records, sum(bad.values()), reason_summary(bad))


def batches(source_id: int, items: Iterable[Record | Unparsed],
            bad: collections.Counter) -> Iterator[tuple]:
    """Event rows in batches of BATCH_SIZE; unparsed items are tallied into `bad`."""
    LOGGER.debug("batches(%d)", source_id)
    batch = []
    for item in items:
        if isinstance(item, Unparsed):
            bad[item.reason] += 1
            continue
        batch.append(store.event_row(source_id, item))
        if len(batch) >= BATCH_SIZE:
            yield tuple(batch)
            batch = []
    yield tuple(batch)


def classify(fmt: str | None, size: int) -> tuple[str, str]:
    """Status and reason for a stream no parser handles."""
    LOGGER.debug("classify(%s, %d)", fmt, size)
    if fmt in KNOWN_UNPARSED:
        return KNOWN_UNPARSED[fmt]
    return STATUS_NOT_PARSED, REASON_EMPTY if size == 0 else REASON_UNKNOWN_FORMAT


def record_unparsed(conn: sqlite3.Connection, item: Input, status: str, reason: str,
                    fmt: str = NO_FORMAT) -> int | Exception:
    """Record a stream that was seen but not parsed, with why."""
    LOGGER.debug("record_unparsed(%s, %s, %s)", item.path, item.member, reason)
    return store.add_source(conn, Source(item.path, item.member, fmt, status, reason, item.size, 0, 0))


def reason_summary(bad: collections.Counter) -> str:
    """`reason:count` pairs for a source's unparsed records, sorted by reason."""
    LOGGER.debug("reason_summary(%d reasons)", len(bad))
    return REASON_SEP.join(REASON_COUNT.format(reason=r, count=n) for r, n in sorted(bad.items()))


def report_lines(sources: tuple[Source, ...]) -> tuple[str, ...]:
    """The ingest report as text lines: a header, one line per source, totals."""
    LOGGER.debug("report_lines(%d sources)", len(sources))
    header = strings.text("table_row").format(
        path=strings.text("col_path"), format=strings.text("col_format"),
        status=strings.text("col_status"), records=strings.text("col_records"),
        unparsed=strings.text("col_unparsed"), reason=strings.text("col_reason"))
    lines = tuple(source_line(source) for source in sources if source.status != STATUS_SKIPPED)
    return (header, *lines, *skipped_lines(sources), totals_line(sources))


def skipped_lines(sources: tuple[Source, ...]) -> tuple[str, ...]:
    """One line per skip reason: skipped files are counted, not listed (they stay in the database)."""
    LOGGER.debug("skipped_lines(%d sources)", len(sources))
    by_reason = collections.Counter(s.reason for s in sources if s.status == STATUS_SKIPPED)
    return tuple(strings.text("skipped_group").format(count=n, reason=r) for r, n in sorted(by_reason.items()))


def source_line(source: Source) -> str:
    """One report line for a source."""
    LOGGER.debug("source_line(%s)", source.path)
    return strings.text("table_row").format(
        path=store.display_path(source.path, source.member), format=source.format, status=source.status,
        records=source.records, unparsed=source.unparsed, reason=source.reason)


def totals_line(sources: tuple[Source, ...]) -> str:
    """Counts by status, and record totals over parsed sources (duplicates are not counted twice)."""
    LOGGER.debug("totals_line(%d sources)", len(sources))
    by_status = collections.Counter(source.status for source in sources)
    return strings.text("totals").format(
        sources=len(sources), parsed=by_status[STATUS_PARSED],
        skipped=by_status[STATUS_SKIPPED], not_parsed=by_status[STATUS_NOT_PARSED],
        records=sum(s.records for s in sources if s.status == STATUS_PARSED),
        unparsed=sum(s.unparsed for s in sources if s.status == STATUS_PARSED))


def main() -> int:
    """Shell entry: ingest <root> into <case.db>, with the current directory as base."""
    logging.basicConfig(level=logging.WARNING)
    if len(sys.argv) != ARG_COUNT:
        print(strings.text("usage"), file=sys.stderr)
        return EXIT_USAGE
    try:
        conn = store.open_db(Path(sys.argv[2]))
        result = conn if isinstance(conn, Exception) else ingest(conn, Path.cwd(), sys.argv[1])
        if isinstance(result, Exception):
            print(strings.text("failed").format(error=result), file=sys.stderr)
            return EXIT_FAILURE
        print(NEWLINE.join(report_lines(result)))
        return EXIT_OK
    except Exception as err:  # the one broad try: log, exit non-zero
        LOGGER.critical("ingest crashed", exc_info=err)
        return EXIT_FAILURE


# INLINE RUN
if __name__ == "__main__":
    sys.exit(main())
