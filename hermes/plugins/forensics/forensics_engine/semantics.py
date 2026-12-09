# (C) %COMPANY%
"""What a record kind means: its category, and which fields summarise it.

This is format knowledge — the published meaning of Sysmon and Security
event IDs and of Zeek log types — never case knowledge (doc/DESIGN.md §5).
Anything unmapped is `other`, never dropped; `fields` always keeps
everything, so an incomplete mapping loses nothing.
"""

import logging

from types import MappingProxyType

# CONSTS
LOGGER = logging.getLogger(__name__)
PROCESS, NETWORK, DNS, AUTH, MAIL, FILE, OTHER = (
    "process", "network", "dns", "auth", "mail", "file", "other")
CATEGORIES = (PROCESS, NETWORK, DNS, AUTH, MAIL, FILE, OTHER)
SYSMON = "winevt:Microsoft-Windows-Sysmon:"
SECURITY = "winevt:Microsoft-Windows-Security-Auditing:"
ZEEK = "zeek:"
CATEGORY_BY_KIND = MappingProxyType({
    # Sysmon event IDs (Sysinternals Sysmon documentation)
    SYSMON + "1": PROCESS, SYSMON + "5": PROCESS, SYSMON + "8": PROCESS,
    SYSMON + "10": PROCESS, SYSMON + "3": NETWORK, SYSMON + "22": DNS,
    SYSMON + "11": FILE, SYSMON + "23": FILE, SYSMON + "26": FILE,
    # Windows Security audit event IDs (Microsoft audit documentation)
    SECURITY + "4688": PROCESS, SECURITY + "4689": PROCESS,
    SECURITY + "4624": AUTH, SECURITY + "4625": AUTH, SECURITY + "4634": AUTH,
    SECURITY + "4647": AUTH, SECURITY + "4648": AUTH, SECURITY + "4672": AUTH,
    SECURITY + "4768": AUTH, SECURITY + "4769": AUTH, SECURITY + "4770": AUTH,
    SECURITY + "4771": AUTH, SECURITY + "4776": AUTH,
    SECURITY + "5156": NETWORK, SECURITY + "5157": NETWORK, SECURITY + "4663": FILE,
    # Zeek log types (Zeek documentation)
    ZEEK + "conn": NETWORK, ZEEK + "ssl": NETWORK, ZEEK + "http": NETWORK,
    ZEEK + "ntp": NETWORK, ZEEK + "ocsp": NETWORK, ZEEK + "dns": DNS,
    ZEEK + "smtp": MAIL, ZEEK + "files": FILE,
})
# Field names worth showing, in display order, across all formats. A
# record's summary lists those it has, non-empty; the rest stay in `fields`.
SUMMARY_FIELDS = (
    "Image", "NewProcessName", "CommandLine", "ParentImage", "ParentProcessName",
    "User", "SubjectUserName", "TargetUserName", "TargetDomainName", "LogonType",
    "IpAddress", "WorkstationName", "ServiceName", "Status",
    "QueryName", "QueryResults", "query", "qtype_name", "answers",
    "SourceIp", "SourcePort", "DestinationIp", "DestinationHostname", "DestinationPort",
    "SourceAddress", "DestAddress", "DestPort", "Application",
    "id.orig_h", "id.orig_p", "id.resp_h", "id.resp_p", "proto", "service",
    "orig_bytes", "resp_bytes", "duration", "conn_state", "server_name", "uid",
    "mailfrom", "rcptto", "from", "to", "subject",
    "TargetFilename", "ObjectName", "filename", "mime_type",
    "SourceImage", "TargetImage", "GrantedAccess", "StartModule", "StartFunction",
)
MAX_VALUE_CHARS = 200
EMPTY_VALUES = frozenset({"", "-"})  # Zeek writes "-" for unset fields
ELLIPSIS = "…"
PAIR_FORMAT = "{name}={value}"
PAIR_SEP = " "


# PUBLIC FUNCTIONS
def category_of(kind: str) -> str:
    """The record kind's category; `other` when the kind is not mapped."""
    LOGGER.debug("category_of(%s)", kind)
    return CATEGORY_BY_KIND.get(kind, OTHER)


def summary_of(fields: dict[str, str]) -> str:
    """`name=value` pairs for the summary fields this record has, in display order."""
    LOGGER.debug("summary_of(%d fields)", len(fields))
    pairs = (PAIR_FORMAT.format(name=name, value=clip(fields[name]))
             for name in SUMMARY_FIELDS if fields.get(name, "") not in EMPTY_VALUES)
    return PAIR_SEP.join(pairs)


def clip(value: str) -> str:
    """Shorten a value to MAX_VALUE_CHARS, marking the cut."""
    LOGGER.debug("clip(%d chars)", len(value))
    if len(value) <= MAX_VALUE_CHARS:
        return value
    return value[:MAX_VALUE_CHARS - len(ELLIPSIS)] + ELLIPSIS
