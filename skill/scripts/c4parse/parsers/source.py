"""Parsers for diagram *source* formats — the reliable path.

These formats encode boxes, labels, and arrows-with-direction as structured
data, so extraction is deterministic (confidence 1.0). Supported:

* Mermaid          (.mmd, .mermaid)
* draw.io / diagrams.net  (.drawio, .xml)   incl. compressed payloads
* PlantUML / C4-PlantUML  (.puml, .plantuml, .iuml)
* Structurizr DSL  (.dsl)

Each parser returns a :class:`~c4parse.model.Diagram`. Coverage targets the
common 80% of real diagrams; exotic syntax may need a tweak.
"""
from __future__ import annotations

import base64
import re
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from urllib.parse import unquote

from ..model import Boundary, Diagram, Edge, Flow, Kind, Node


# --------------------------------------------------------------------------- #
# Dispatch
# --------------------------------------------------------------------------- #
def parse_file(path: Path, fmt: str | None = None) -> Diagram:
    text = path.read_text(encoding="utf-8", errors="replace")
    name = path.stem
    fmt = fmt or _detect(path, text)
    if fmt == "mermaid":
        return parse_mermaid(text, name)
    if fmt == "drawio":
        return parse_drawio(text, name)
    if fmt == "plantuml":
        return parse_plantuml(text, name)
    if fmt == "structurizr":
        return parse_structurizr(text, name)
    raise ValueError(f"Unrecognised source format for {path} (try --format)")


def _detect(path: Path, text: str) -> str:
    ext = path.suffix.lower()
    by_ext = {
        ".mmd": "mermaid", ".mermaid": "mermaid",
        ".drawio": "drawio",
        ".puml": "plantuml", ".plantuml": "plantuml", ".iuml": "plantuml",
        ".dsl": "structurizr",
    }
    if ext in by_ext:
        return by_ext[ext]
    head = text.lstrip()[:400].lower()
    if "<mxfile" in head or "<mxgraphmodel" in head:
        return "drawio"
    if head.startswith("@startuml") or "!include" in head and "c4" in head:
        return "plantuml"
    if "workspace" in head and "model" in head:
        return "structurizr"
    if re.match(r"(flowchart|graph)\s+(tb|td|bt|lr|rl)", head) or "```mermaid" in head:
        return "mermaid"
    raise ValueError(f"Could not auto-detect format for {path.name}")


# --------------------------------------------------------------------------- #
# Mermaid
# --------------------------------------------------------------------------- #
# Node shape tokens, longest/most-specific first. group(1)=id group(2)=label.
_MERMAID_SHAPES = [
    (re.compile(r"^([A-Za-z0-9_-]+)\[\((.*?)\)\]$"), Kind.DATASTORE),  # [(db)]
    (re.compile(r"^([A-Za-z0-9_-]+)\[\[(.*?)\]\]$"), Kind.UNKNOWN),    # [[sub]]
    (re.compile(r"^([A-Za-z0-9_-]+)\(\[(.*?)\]\)$"), Kind.UNKNOWN),    # ([stad])
    (re.compile(r"^([A-Za-z0-9_-]+)\{\{(.*?)\}\}$"), Kind.UNKNOWN),    # {{hex}}
    (re.compile(r"^([A-Za-z0-9_-]+)\{(.*?)\}$"), Kind.UNKNOWN),        # {rhomb}
    (re.compile(r"^([A-Za-z0-9_-]+)\[(.*?)\]$"), Kind.UNKNOWN),        # [rect]
    (re.compile(r"^([A-Za-z0-9_-]+)\(\((.*?)\)\)$"), Kind.UNKNOWN),    # ((circ))
    (re.compile(r"^([A-Za-z0-9_-]+)\((.*?)\)$"), Kind.UNKNOWN),        # (round)
]
_BARE_ID = re.compile(r"^([A-Za-z0-9_-]+)$")
# Any mermaid arrow connector; the dot/`x`/`o` variants and labels handled below.
_ARROW = re.compile(r"(-\.->|-\.-|<-->|<==>|==>|-->|---|--x|--o|->)")


def parse_mermaid(text: str, name: str) -> Diagram:
    d = Diagram(name=name, provenance="mermaid source")
    text = _strip_fence(text, "mermaid")
    boundary_stack: list[Boundary] = []

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        low = line.lower()
        if low.startswith(("flowchart", "graph", "classdef", "class ",
                           "style ", "linkstyle", "direction")):
            continue
        if low.startswith("subgraph"):
            title = line[len("subgraph"):].strip().strip('"')
            title = re.sub(r'^\S+\s*\[(.*?)\]$', r"\1", title) or title
            b = Boundary(name=title or f"group{len(d.boundaries)}")
            d.boundaries.append(b)
            boundary_stack.append(b)
            continue
        if low == "end":
            if boundary_stack:
                boundary_stack.pop()
            continue

        if _ARROW.search(line):
            _mermaid_edge(d, line, boundary_stack)
        else:
            node = _mermaid_node_token(line)
            if node:
                n = d.add_node(node)
                if boundary_stack and n.id not in boundary_stack[-1].members:
                    boundary_stack[-1].members.append(n.id)
    return d


def _mermaid_edge(d: Diagram, line: str, stack: list[Boundary]) -> None:
    # Normalise inline labels: `A -- text --> B`  ->  `A -->|text| B`
    line = re.sub(r"--\s+(.+?)\s+-->", r"-->|\1|", line)
    line = re.sub(r"-\.\s*(.+?)\s*\.->", r"-.->|\1|", line)

    m = _ARROW.search(line)
    if not m:
        return
    op = m.group(1)
    left = line[: m.start()].strip()
    right = line[m.end():].strip()

    label = None
    lm = re.match(r"^\|(.*?)\|\s*(.*)$", right)
    if lm:
        label, right = lm.group(1).strip(), lm.group(2).strip()

    src = _mermaid_node_token(left)
    tgt = _mermaid_node_token(right)
    if not (src and tgt):
        return
    sn, tn = d.add_node(src), d.add_node(tgt)
    for n in (sn, tn):
        if stack and n.id not in stack[-1].members:
            stack[-1].members.append(n.id)

    flow = Flow.ASYNC if op.startswith("-.") else Flow.SYNC
    d.edges.append(Edge(source=sn.id, target=tn.id, label=label or None, flow=flow))


def _mermaid_node_token(token: str) -> Node | None:
    token = token.strip()
    # A chained segment like "A --> B" should only ever reach here as one side.
    token = token.split("&")[0].strip()  # ignore mermaid's `A & B` multiplexing
    for rx, kind in _MERMAID_SHAPES:
        m = rx.match(token)
        if m:
            return Node(id=m.group(1), label=_clean(m.group(2)) or m.group(1),
                        kind=kind)
    if _BARE_ID.match(token):
        return Node(id=token, label=token)
    return None


# --------------------------------------------------------------------------- #
# draw.io / diagrams.net
# --------------------------------------------------------------------------- #
def parse_drawio(text: str, name: str) -> Diagram:
    d = Diagram(name=name, provenance="draw.io source")
    root = ET.fromstring(text)

    models = root.iter("mxGraphModel")
    model = next(iter(models), None)
    if model is None:  # payload may be compressed inside <diagram>
        diag = root.find(".//diagram")
        if diag is not None and (diag.text or "").strip():
            model = ET.fromstring(_inflate_drawio(diag.text.strip()))
    if model is None:
        raise ValueError("No <mxGraphModel> found in draw.io file")

    cells = list(model.iter("mxCell"))
    # First pass: collect vertices and edges separately.
    vertices: dict[str, ET.Element] = {}
    edges: list[ET.Element] = []
    children: dict[str, list[str]] = {}
    for c in cells:
        cid = c.get("id")
        if c.get("vertex") == "1":
            vertices[cid] = c
            parent = c.get("parent")
            children.setdefault(parent, []).append(cid)
        elif c.get("edge") == "1":
            edges.append(c)

    # A vertex that parents >= 2 other vertices is treated as a boundary/group.
    boundary_ids = {
        pid for pid, kids in children.items()
        if pid in vertices and sum(1 for k in kids if k in vertices) >= 2
        and _clean(vertices[pid].get("value", ""))
    }

    for cid, c in vertices.items():
        if cid in boundary_ids:
            continue
        label = _clean(c.get("value", ""))
        if not label:
            continue  # unlabelled decoration
        tech = _drawio_tech(c.get("style", ""))
        d.add_node(Node(id=cid, label=label, tech=tech, source_ref="drawio"))

    for bid in boundary_ids:
        b = Boundary(name=_clean(vertices[bid].get("value", "")) or bid)
        b.members = [k for k in children.get(bid, []) if d.node(k)]
        d.boundaries.append(b)

    for e in edges:
        s, t = e.get("source"), e.get("target")
        if not (s and t and d.node(s) and d.node(t)):
            continue  # dangling edge (floating endpoint)
        style = e.get("style", "")
        flow = Flow.ASYNC if "dashed=1" in style else Flow.SYNC
        d.edges.append(Edge(source=s, target=t,
                            label=_clean(e.get("value", "")) or None, flow=flow))
    return d


def _inflate_drawio(payload: str) -> str:
    raw = base64.b64decode(payload)
    return unquote(zlib.decompress(raw, -zlib.MAX_WBITS).decode("utf-8"))


def _drawio_tech(style: str) -> str | None:
    m = re.search(r"(?:shape|resIcon)=([\w.]+)", style)
    if not m:
        return None
    leaf = m.group(1).split(".")[-1].lower()
    return f"aws-{leaf}" if "aws" in style.lower() else leaf or None


# --------------------------------------------------------------------------- #
# PlantUML / C4-PlantUML
# --------------------------------------------------------------------------- #
_C4_ELEM = re.compile(
    r"\b(Person(?:_Ext)?|System(?:_Ext)?|System_Boundary|Container(?:Db|Queue)?"
    r"|Component(?:Db|Queue)?|Node|Boundary)\s*\(\s*([^,]+?)\s*,\s*"
    r'"([^"]*)"(?:\s*,\s*"([^"]*)")?',
    re.I,
)
_C4_REL = re.compile(
    r"\b(BiRel|Rel(?:_[UDLR])?)\s*\(\s*([^,)]+)\s*,\s*([^,)]+)\s*"
    r'(?:,\s*"([^"]*)")?(?:\s*,\s*"([^"]*)")?',
    re.I,
)
_PUML_ARROW = re.compile(
    r"^\s*(?:\[([^\]]+)\]|\"([^\"]+)\"|(\w+))\s*"
    r"(\.+>|--+>|-+>|<\.+|<-+)\s*"
    r"(?:\[([^\]]+)\]|\"([^\"]+)\"|(\w+))\s*(?::\s*(.+))?$"
)
_PUML_DECL = re.compile(
    r'^\s*(component|database|queue|actor|node|cloud|rectangle)\s+'
    r'(?:"([^"]+)"|(\w+))(?:\s+as\s+(\w+))?',
    re.I,
)


def parse_plantuml(text: str, name: str) -> Diagram:
    d = Diagram(name=name, provenance="plantuml source")
    alias_kind = {"database": Kind.DATASTORE, "queue": Kind.QUEUE,
                  "actor": Kind.ACTOR}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("'", "@", "!", "skinparam", "title")):
            continue

        m = _C4_ELEM.search(line)
        if m:
            macro, alias, label, extra = m.groups()
            alias = alias.strip()
            kind = Kind.UNKNOWN
            ml = macro.lower()
            if "db" in ml:
                kind = Kind.DATASTORE
            elif "queue" in ml:
                kind = Kind.QUEUE
            elif "person" in ml:
                kind = Kind.ACTOR
            if "boundary" in ml:
                d.boundaries.append(Boundary(name=label or alias))
            else:
                d.add_node(Node(id=alias, label=label or alias, kind=kind,
                                tech=extra or None))
            continue

        m = _C4_REL.search(line)
        if m:
            _, src, tgt, lbl, tech = m.groups()
            sn = d.add_node(Node(id=src.strip(), label=src.strip()))
            tn = d.add_node(Node(id=tgt.strip(), label=tgt.strip()))
            d.edges.append(Edge(source=sn.id, target=tn.id,
                                label=lbl or None, protocol=tech or None,
                                flow=Flow.SYNC))
            continue

        m = _PUML_DECL.match(line)
        if m:
            decl, qname, bareid, alias = m.groups()
            label = qname or bareid
            nid = alias or bareid or qname
            d.add_node(Node(id=nid, label=label,
                            kind=alias_kind.get(decl.lower(), Kind.UNKNOWN)))
            continue

        m = _PUML_ARROW.match(line)
        if m:
            s1, s2, s3, op, t1, t2, t3, lbl = m.groups()
            src = (s1 or s2 or s3).strip()
            tgt = (t1 or t2 or t3).strip()
            reverse = op.startswith("<")
            if reverse:
                src, tgt = tgt, src
            flow = Flow.ASYNC if op.strip(".<>") == "" or "." in op else Flow.SYNC
            sn = d.add_node(Node(id=src, label=src))
            tn = d.add_node(Node(id=tgt, label=tgt))
            d.edges.append(Edge(source=sn.id, target=tn.id,
                                label=(lbl or "").strip() or None, flow=flow))
    return d


# --------------------------------------------------------------------------- #
# Structurizr DSL
# --------------------------------------------------------------------------- #
_DSL_DECL = re.compile(
    r'^(\w+)\s*=\s*(person|softwareSystem|container|component|group)\s+'
    r'"([^"]*)"(?:\s+"([^"]*)")?(?:\s+"([^"]*)")?',
    re.I,
)
_DSL_REL = re.compile(r'^(\w+)\s*->\s*(\w+)(?:\s+"([^"]*)")?(?:\s+"([^"]*)")?')


def parse_structurizr(text: str, name: str) -> Diagram:
    d = Diagram(name=name, provenance="structurizr dsl")
    kind_map = {"person": Kind.ACTOR, "container": Kind.SERVICE,
                "component": Kind.SERVICE, "softwaresystem": Kind.SERVICE}
    # Stack of open grouping nodes -> boundaries.
    group_stack: list[Boundary] = []
    in_model = False

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        low = line.lower()
        if low.startswith("model") and "{" in line:
            in_model = True
            continue
        if not in_model:
            continue

        m = _DSL_DECL.match(line)
        if m:
            ident, etype, label, desc, tech = m.groups()
            et = etype.lower()
            if et in ("softwaresystem", "group") and line.rstrip().endswith("{"):
                b = Boundary(name=label or ident)
                d.boundaries.append(b)
                group_stack.append(b)
                if et == "softwaresystem":
                    d.add_node(Node(id=ident, label=label or ident,
                                    kind=Kind.SERVICE))
                continue
            n = d.add_node(Node(id=ident, label=label or ident,
                                kind=kind_map.get(et, Kind.UNKNOWN),
                                tech=tech or None))
            if group_stack:
                group_stack[-1].members.append(n.id)
            continue

        m = _DSL_REL.match(line)
        if m:
            src, tgt, lbl, tech = m.groups()
            sn = d.add_node(Node(id=src, label=src))
            tn = d.add_node(Node(id=tgt, label=tgt))
            d.edges.append(Edge(source=sn.id, target=tn.id, label=lbl or None,
                                protocol=tech or None, flow=Flow.SYNC))
            continue

        if line == "}" and group_stack:
            group_stack.pop()
    return d


# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #
def _clean(s: str) -> str:
    """Strip HTML tags/entities and collapse whitespace (draw.io labels)."""
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = (s.replace("&nbsp;", " ").replace("&amp;", "&")
          .replace("&lt;", "<").replace("&gt;", ">").replace("&#10;", " "))
    return re.sub(r"\s+", " ", s).strip()


def _strip_fence(text: str, lang: str) -> str:
    m = re.search(rf"```{lang}\s*(.*?)```", text, re.S | re.I)
    return m.group(1) if m else text
