"""Parsers for diagram *source* formats — the reliable path.

These formats encode boxes, labels, and arrows-with-direction as structured
data, so extraction is deterministic (confidence 1.0). Supported:

* Mermaid          (.mmd, .mermaid)
* draw.io / diagrams.net  (.drawio, .xml)   incl. compressed payloads
* PlantUML / C4-PlantUML  (.puml, .plantuml, .iuml)
* Structurizr DSL  (.dsl)
* Visio            (.vsdx)   reliable: explicit shape connections, no OCR
* SVG              (.svg)    medium: real text labels, heuristic arrows

Each parser returns a :class:`~c4parse.model.Diagram`. Coverage targets the
common 80% of real diagrams; exotic syntax may need a tweak.
"""
from __future__ import annotations

import base64
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from urllib.parse import unquote

from ..model import Boundary, Diagram, Edge, Flow, Kind, Node


_BY_EXT = {
    ".mmd": "mermaid", ".mermaid": "mermaid",
    ".drawio": "drawio",
    ".puml": "plantuml", ".plantuml": "plantuml", ".iuml": "plantuml",
    ".dsl": "structurizr",
    ".vsdx": "vsdx",
    ".svg": "svg",
}


# --------------------------------------------------------------------------- #
# Dispatch
# --------------------------------------------------------------------------- #
def parse_file(path: Path, fmt: str | None = None) -> Diagram:
    fmt = fmt or _BY_EXT.get(path.suffix.lower())
    name = path.stem
    if fmt == "vsdx":  # binary ZIP container — never read as text
        return parse_vsdx(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    fmt = fmt or _detect_content(path, text)
    if fmt == "mermaid":
        return parse_mermaid(text, name)
    if fmt == "drawio":
        return parse_drawio(text, name)
    if fmt == "plantuml":
        return parse_plantuml(text, name)
    if fmt == "structurizr":
        return parse_structurizr(text, name)
    if fmt == "svg":
        return parse_svg(text, name)
    raise ValueError(f"Unrecognised source format for {path} (try --format)")


def _detect_content(path: Path, text: str) -> str:
    head = text.lstrip()[:400].lower()
    if "<svg" in head:
        return "svg"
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
# Visio (.vsdx) — reliable: explicit shape connections
# --------------------------------------------------------------------------- #
# .vsdx is an OPC (ZIP) package. Each page is visio/pages/pageN.xml with a
# <Shapes> tree (text per shape) and a <Connects> list. A connector is a 1-D
# shape that appears in Connects twice: once with a "Begin*" cell (its source
# end) and once with an "End*" cell (its target end) — giving real direction.
def parse_vsdx(path: Path) -> Diagram:
    d = Diagram(name=path.stem, provenance="visio (.vsdx)")
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Not a valid .vsdx (ZIP) file: {path} ({exc})")
    with zf:
        pages = sorted(
            n for n in zf.namelist()
            if re.match(r"visio/pages/page\d+\.xml$", n)
        )
        if not pages:
            raise ValueError("No visio/pages/page*.xml found — not a Visio file?")
        for pi, page in enumerate(pages):
            root = ET.fromstring(zf.read(page))
            _vsdx_page(d, root, prefix=f"p{pi}_")
    return d


def parse_vsdx_bytes(data: bytes, name: str = "visio") -> Diagram:
    """Parse a .vsdx from raw bytes (e.g. fetched over the network)."""
    import io
    d = Diagram(name=name, provenance="visio (.vsdx)")
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        pages = sorted(n for n in zf.namelist()
                       if re.match(r"visio/pages/page\d+\.xml$", n))
        for pi, page in enumerate(pages):
            _vsdx_page(d, ET.fromstring(zf.read(page)), prefix=f"p{pi}_")
    return d


def _vsdx_page(d: Diagram, root: ET.Element, prefix: str) -> None:
    shapes: dict[str, dict] = {}      # id -> {text, group, children}
    _vsdx_collect(_local(root, "Shapes"), shapes, parent=None)

    # Connector shape id -> {"begin": shapeId, "end": shapeId}
    conns: dict[str, dict] = {}
    connects = _local(root, "Connects")
    if connects is not None:
        for c in connects:
            if _tag(c) != "Connect":
                continue
            frm, cell, to = c.get("FromSheet"), c.get("FromCell", ""), c.get("ToSheet")
            if not (frm and to):
                continue
            end = "begin" if cell.startswith("Begin") else \
                  "end" if cell.startswith("End") else None
            if end:
                conns.setdefault(frm, {})[end] = to

    connector_ids = set(conns)
    # Boundaries: group shapes with text and >= 2 child shapes.
    boundary_ids = {
        sid for sid, s in shapes.items()
        if s["children"] and s["text"]
        and sum(1 for k in s["children"] if k in shapes) >= 2
    }

    for sid, s in shapes.items():
        if sid in connector_ids or sid in boundary_ids:
            continue
        if not s["text"]:
            continue
        d.add_node(Node(id=prefix + sid, label=s["text"], source_ref="vsdx"))

    for sid in boundary_ids:
        b = Boundary(name=shapes[sid]["text"] or sid)
        b.members = [prefix + k for k in shapes[sid]["children"]
                     if d.node(prefix + k)]
        d.boundaries.append(b)

    for conn_id, ends in conns.items():
        s, t = ends.get("begin"), ends.get("end")
        if not (s and t):
            continue
        si, ti = prefix + s, prefix + t
        if not (d.node(si) and d.node(ti)):
            continue
        label = shapes.get(conn_id, {}).get("text") or None
        d.edges.append(Edge(source=si, target=ti, label=label, flow=Flow.SYNC))


def _vsdx_collect(shapes_el, out: dict, parent) -> None:
    if shapes_el is None:
        return
    for sh in shapes_el:
        if _tag(sh) != "Shape":
            continue
        sid = sh.get("ID")
        if sid is None:
            continue
        text_el = _local(sh, "Text")
        text = _clean("".join(text_el.itertext())) if text_el is not None else ""
        child_shapes = _local(sh, "Shapes")
        children = [c.get("ID") for c in (child_shapes or [])
                    if _tag(c) == "Shape" and c.get("ID")]
        out[sid] = {"text": text, "group": sh.get("Type") == "Group",
                    "children": children}
        _vsdx_collect(child_shapes, out, parent=sid)


# --------------------------------------------------------------------------- #
# SVG — medium reliability: real text labels, heuristic arrows
# --------------------------------------------------------------------------- #
def parse_svg(text: str, name: str) -> Diagram:
    d = Diagram(name=name, provenance="svg (heuristic)")
    d.warnings.append(
        "SVG extraction: box text is real (not OCR), but arrows are inferred "
        "from line endpoints/markers and may be wrong. Verify direction."
    )
    root = ET.fromstring(text)
    offsets = _svg_translations(root)

    boxes: list[tuple[float, float, float, float]] = []   # x,y,w,h
    box_els: list[ET.Element] = []
    texts: list[tuple[float, float, str]] = []            # cx, cy, label
    edges_raw: list[tuple[float, float, float, float, bool]] = []  # x1y1x2y2 dir?

    for el in root.iter():
        tag = _tag(el)
        ox, oy = offsets.get(el, (0.0, 0.0))
        if tag == "rect":
            try:
                x = float(el.get("x", 0)) + ox
                y = float(el.get("y", 0)) + oy
                w = float(el.get("width", 0))
                h = float(el.get("height", 0))
            except ValueError:
                continue
            if w * h >= 200:
                boxes.append((x, y, w, h))
                box_els.append(el)
        elif tag == "ellipse":
            try:
                cx = float(el.get("cx", 0)) + ox
                cy = float(el.get("cy", 0)) + oy
                rx, ry = float(el.get("rx", 0)), float(el.get("ry", 0))
            except ValueError:
                continue
            if rx * ry >= 100:
                boxes.append((cx - rx, cy - ry, 2 * rx, 2 * ry))
                box_els.append(el)
        elif tag == "text":
            label = _clean(" ".join(t for t in el.itertext()))
            if not label:
                continue
            try:
                tx = float(el.get("x", 0)) + ox
                ty = float(el.get("y", 0)) + oy
            except ValueError:
                tx, ty = ox, oy
            texts.append((tx, ty, label))
        elif tag in ("line", "polyline", "path"):
            seg = _svg_segment(el, ox, oy)
            if seg:
                directed = ("marker-end" in (el.get("style", "") or "")
                            or el.get("marker-end") is not None)
                edges_raw.append((*seg, directed))

    # Assign each box the nearest text whose point falls in/near it.
    for i, (x, y, w, h) in enumerate(boxes):
        label = _svg_label_for_box((x, y, w, h), texts) or f"box_{i}"
        conf = 0.9 if label != f"box_{i}" else 0.5
        d.add_node(Node(id=f"n{i}", label=label, confidence=conf,
                        source_ref="svg"))

    # Snap edge endpoints to nearest boxes.
    seen: set[tuple[int, int]] = set()
    for x1, y1, x2, y2, directed in edges_raw:
        a = _svg_nearest_box(x1, y1, boxes)
        b = _svg_nearest_box(x2, y2, boxes)
        if a is None or b is None or a == b:
            continue
        key = (a, b) if directed else tuple(sorted((a, b)))
        if key in seen:
            continue
        seen.add(key)
        d.edges.append(Edge(source=f"n{a}", target=f"n{b}",
                            flow=Flow.UNKNOWN,
                            confidence=0.6 if directed else 0.4))
    return d


def _svg_translations(root: ET.Element) -> dict:
    """Map each element to its cumulative translate() offset (translate only)."""
    offsets: dict = {root: _parse_translate(root.get("transform", ""))}
    stack = [root]
    parent_of = {root: None}
    # Build parent links via a manual walk (ElementTree has no parent ptr).
    for parent in root.iter():
        for child in list(parent):
            parent_of[child] = parent
    for el in root.iter():
        if el in offsets:
            continue
        chain = []
        cur = el
        while cur is not None and cur not in offsets:
            chain.append(cur)
            cur = parent_of.get(cur)
        base = offsets.get(cur, (0.0, 0.0))
        for node in reversed(chain):
            dx, dy = _parse_translate(node.get("transform", ""))
            base = (base[0] + dx, base[1] + dy)
            offsets[node] = base
    return offsets


def _parse_translate(transform: str) -> tuple[float, float]:
    m = re.search(r"translate\(\s*([-\d.]+)[ ,]+([-\d.]+)?", transform or "")
    if not m:
        return (0.0, 0.0)
    return (float(m.group(1)), float(m.group(2) or 0))


def _svg_segment(el, ox, oy):
    tag = _tag(el)
    try:
        if tag == "line":
            return (float(el.get("x1", 0)) + ox, float(el.get("y1", 0)) + oy,
                    float(el.get("x2", 0)) + ox, float(el.get("y2", 0)) + oy)
        pts = None
        if tag == "polyline":
            pts = re.findall(r"(-?\d+\.?\d*)[ ,]+(-?\d+\.?\d*)",
                             el.get("points", ""))
        elif tag == "path":
            pts = re.findall(r"(-?\d+\.?\d*)[ ,]+(-?\d+\.?\d*)",
                             el.get("d", ""))
        if pts and len(pts) >= 2:
            x1, y1 = float(pts[0][0]), float(pts[0][1])
            x2, y2 = float(pts[-1][0]), float(pts[-1][1])
            return (x1 + ox, y1 + oy, x2 + ox, y2 + oy)
    except ValueError:
        return None
    return None


def _svg_label_for_box(box, texts):
    x, y, w, h = box
    best, best_d = None, 60.0
    for tx, ty, label in texts:
        if x <= tx <= x + w and y - 4 <= ty <= y + h + 8:
            return label  # text inside the box wins outright
        cx, cy = x + w / 2, y + h / 2
        dist = ((tx - cx) ** 2 + (ty - cy) ** 2) ** 0.5
        if dist < best_d:
            best, best_d = label, dist
    return best


def _svg_nearest_box(px, py, boxes, max_dist=40.0):
    best, best_d = None, max_dist
    for i, (x, y, w, h) in enumerate(boxes):
        dx = max(x - px, 0, px - (x + w))
        dy = max(y - py, 0, py - (y + h))
        dist = (dx * dx + dy * dy) ** 0.5
        if dist < best_d:
            best, best_d = i, dist
    return best


# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #
def _tag(el: ET.Element) -> str:
    """Local tag name without XML namespace."""
    return el.tag.rsplit("}", 1)[-1]


def _local(parent: ET.Element, name: str):
    """First *direct child* with the given local tag name (namespace-agnostic)."""
    for el in list(parent):
        if _tag(el) == name:
            return el
    return None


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
