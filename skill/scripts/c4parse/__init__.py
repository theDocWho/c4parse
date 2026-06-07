"""c4parse — turn architecture diagrams into security-analysis text.

Convert C4 / cloud architecture diagrams (Mermaid, draw.io, PlantUML,
Structurizr DSL, or raster images) into a data-flow-diagram text document
that you can paste into an LLM for STRIDE-style security review — without
sending the image itself.
"""
from .model import Boundary, Diagram, Edge, Flow, Kind, Node
from .render import render

__version__ = "0.1.0"
__all__ = ["Diagram", "Node", "Edge", "Boundary", "Flow", "Kind", "render",
           "convert"]


def convert(path, fmt: str | None = None):
    """Parse a diagram file into a :class:`Diagram`, with zones classified."""
    from pathlib import Path

    from . import zones
    from .parsers import image, source

    path = Path(path)
    image_ext = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".gif"}
    if fmt == "image" or (fmt is None and path.suffix.lower() in image_ext):
        d = image.parse_file(path)
    else:
        d = source.parse_file(path, fmt=None if fmt == "auto" else fmt)
    for n in d.nodes:
        zones.apply(n)
    _label_boundary_zones(d)
    return d


def _label_boundary_zones(d) -> None:
    """Give each declared boundary the majority trust zone of its members."""
    from collections import Counter

    from .model import ZONE_UNKNOWN

    for b in d.boundaries:
        member_zones = [d.zone_of(m) for m in b.members
                        if d.zone_of(m) != ZONE_UNKNOWN]
        if member_zones:
            b.zone = Counter(member_zones).most_common(1)[0][0]
