# (C) %COMPANY%
"""Read tar archives (gzip, bzip2, xz or plain) in place — never extracted.

Members are streamed in archive order. Each member's stream is only valid
until the next member is requested, so a consumer must finish reading it
first (tarfile's streaming mode).
"""

import logging
import tarfile
import zlib

from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Iterator

# CONSTS
LOGGER = logging.getLogger(__name__)
STREAM_MODE = "r|*"
ARCHIVE_ERRORS = (tarfile.TarError, OSError, EOFError, zlib.error)


# TYPES
@dataclass(frozen=True)
class Member:
    """One archive member: its path inside the archive, size, and its type."""

    name: str
    size: int
    is_file: bool
    is_dir: bool


# PUBLIC FUNCTIONS
def is_archive(path: Path) -> bool | Exception:
    """True if the file is a tar archive, compressed or not."""
    LOGGER.debug("is_archive(%s)", path)
    try:
        return tarfile.is_tarfile(path)
    except ARCHIVE_ERRORS as err:
        LOGGER.error("cannot check whether %s is an archive", path, exc_info=err)
        return err


def members(path: Path) -> Iterator[tuple[Member, BinaryIO | None] | Exception]:
    """Yield (member, stream) per archive member; stream is None for non-files.

    A damaged archive ends the iteration with one Exception.
    """
    LOGGER.debug("members(%s)", path)
    try:
        with tarfile.open(path, mode=STREAM_MODE) as tar:
            for info in tar:
                stream = tar.extractfile(info) if info.isfile() else None
                yield Member(info.name, info.size, info.isfile(), info.isdir()), stream
    except ARCHIVE_ERRORS as err:
        LOGGER.error("cannot read the rest of archive %s", path, exc_info=err)
        yield err
