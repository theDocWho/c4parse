"""Render the IR into a security-analysis-ready markdown document.

This is the single output format for every parser. It is shaped as a
data-flow diagram (DFD) so it maps cleanly onto STRIDE threat modelling,
and it ends with an explicit prompt that tees the analysis up for an LLM.
"""
from __future__ import annotations

from .model import Diagram, Edge, Flow, ZONE_UNKNOWN


ANALYSIS_PROMPT = """\
## Requested analysis

Treat everything above as a data-flow diagram (DFD) and perform a \
STRIDE-oriented security review:

1. For every flow marked **CROSSES BOUNDARY**, assess authentication, \
authorization, transport encryption, and input validation.
2. Identify datastores holding sensitive data and whether reaching them \
crosses a trust boundary.
3. Flag every external/SaaS integration (data leaving the org): what data \
does it receive, and is that exposure justified?
4. Examine async/event flows for replay, ordering, and poison-message abuse.
5. Output the top risks ranked by severity, each with a concrete mitigation.
"""


def _crosses(d: Diagram, e: Edge) -> bool:
    sz, tz = d.zone_of(e.source), d.zone_of(e.target)
    return sz != tz and ZONE_UNKNOWN not in (sz, tz)


def render(d: Diagram) -> str:
    out: list[str] = []
    out.append(f"# Architecture extract: {d.name}\n")
    out.append(f"_Extracted by c4parse from: {d.provenance}_\n")

    inferred = any(n.confidence < 1.0 for n in d.nodes) or \
        any(e.confidence < 1.0 for e in d.edges)
    if d.warnings or inferred:
        out.append(
            "> ⚠️ **Verify before trusting.** Some elements were inferred "
            "(raster image extraction). Arrow direction and connections may "
            "be wrong — confirm against the original diagram before relying "
            "on this for a security decision.\n"
        )
        for w in d.warnings:
            out.append(f"> - {w}")
        out.append("")

    # --- Nodes, grouped by trust zone ---
    out.append("## Nodes\n")
    by_zone: dict[str, list] = {}
    for n in d.nodes:
        by_zone.setdefault(n.zone, []).append(n)
    for zone in sorted(by_zone):
        out.append(f"### Zone: {zone}")
        for n in sorted(by_zone[zone], key=lambda x: x.label.lower()):
            tech = f", {n.tech}" if n.tech else ""
            conf = "" if n.confidence >= 1.0 else f" _(conf {n.confidence:.0%})_"
            out.append(f"- **{n.label}** [{n.kind.value}{tech}]{conf}")
        out.append("")

    # --- Declared boundaries ---
    if d.boundaries:
        out.append("## Trust boundaries (declared in diagram)\n")
        for b in d.boundaries:
            members = ", ".join(
                (d.node(m).label if d.node(m) else m) for m in b.members
            )
            out.append(f"- **{b.name}** ({b.zone}): {members}")
        out.append("")

    # --- Flows ---
    out.append("## Flows\n")
    crossings: list[tuple[str, str, str, str]] = []
    for e in d.edges:
        s, t = d.node(e.source), d.node(e.target)
        sl = s.label if s else e.source
        tl = t.label if t else e.target
        attrs = []
        if e.flow != Flow.UNKNOWN:
            attrs.append(e.flow.value)
        if e.protocol:
            attrs.append(e.protocol)
        if e.label:
            attrs.append(f'"{e.label}"')
        if e.confidence < 1.0:
            attrs.append(f"conf {e.confidence:.0%}")
        meta = f" [{', '.join(attrs)}]" if attrs else ""
        cross = ""
        if _crosses(d, e):
            cross = "  **⚠️ CROSSES BOUNDARY**"
            crossings.append((sl, tl, d.zone_of(e.source), d.zone_of(e.target)))
        out.append(f"- {sl} → {tl}{meta}{cross}")
    if not d.edges:
        out.append("_No flows extracted._")
    out.append("")

    # --- Crossings summary (the review focus) ---
    out.append("## Trust-boundary crossings (review focus)\n")
    if crossings:
        for sl, tl, sz, tz in crossings:
            out.append(f"- {sl} ({sz}) → {tl} ({tz})")
    else:
        out.append(
            "_None detected from zone tagging. If most nodes show zone "
            "`unknown`, extend the rules in `c4parse/zones.py`._"
        )
    out.append("")

    out.append(ANALYSIS_PROMPT)
    return "\n".join(out)
