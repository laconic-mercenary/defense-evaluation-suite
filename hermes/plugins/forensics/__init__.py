# (C) %COMPANY%
"""forensics — Hermes plugin entry point.

Hermes calls `register(ctx)` once at startup; it is this plugin's entry
point in the sense of CODING_STANDARDS.md (doc/DESIGN.md §9).
"""

import logging

from typing import Any

from . import handlers, schemas

# CONSTS
LOGGER = logging.getLogger(__name__)
TOOL_EMOJI = "🔎"


# PUBLIC FUNCTIONS
def register(ctx: Any) -> None:
    """Register the evidence_graph tool in its own `forensics` toolset."""
    LOGGER.debug("register(ctx)")
    ctx.register_tool(
        name=schemas.TOOL_NAME,
        toolset=schemas.TOOLSET,
        schema=schemas.evidence_graph_schema(),
        handler=handlers.evidence_graph,
        description=schemas.DESCRIPTION,
        emoji=TOOL_EMOJI,
    )
    LOGGER.info("registered tool %s in toolset %s", schemas.TOOL_NAME, schemas.TOOLSET)
