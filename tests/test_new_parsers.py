"""Tests for the Visio/.vsdx and SVG parsers, .docx extraction, and batch."""
import zipfile
from pathlib import Path

from c4parse import convert
from c4parse.extract import extract_docx_images
from c4parse.model import Flow
from c4parse.render import render_many


# --------------------------------------------------------------------------- #
# Visio (.vsdx) — explicit connections give real direction
# --------------------------------------------------------------------------- #
_VSDX_PAGE = """<?xml version="1.0" encoding="utf-8"?>
<PageContents xmlns="http://schemas.microsoft.com/office/visio/2012/main">
  <Shapes>
    <Shape ID="1" Type="Shape"><Text>API Gateway</Text></Shape>
    <Shape ID="2" Type="Shape"><Text>DynamoDB Table</Text></Shape>
    <Shape ID="3" Type="Shape"><Text>writes</Text></Shape>
  </Shapes>
  <Connects>
    <Connect FromSheet="3" FromCell="BeginX" ToSheet="1"/>
    <Connect FromSheet="3" FromCell="EndX" ToSheet="2"/>
  </Connects>
</PageContents>"""


def _make_vsdx(path: Path) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("visio/pages/page1.xml", _VSDX_PAGE)
    return path


def test_vsdx_nodes_edges_direction(tmp_path):
    d = convert(_make_vsdx(tmp_path / "a.vsdx"))
    labels = {n.label for n in d.nodes}
    assert labels == {"API Gateway", "DynamoDB Table"}  # connector not a node
    assert len(d.edges) == 1
    e = d.edges[0]
    # Begin -> End direction: API Gateway -> DynamoDB Table
    assert d.node(e.source).label == "API Gateway"
    assert d.node(e.target).label == "DynamoDB Table"
    assert e.label == "writes"
    assert e.confidence == 1.0  # structured = reliable


def test_vsdx_classification_and_crossing(tmp_path):
    d = convert(_make_vsdx(tmp_path / "a.vsdx"))
    ddb = next(n for n in d.nodes if n.label == "DynamoDB Table")
    assert ddb.tech == "aws-dynamodb"


# --------------------------------------------------------------------------- #
# SVG — real text labels, heuristic arrows
# --------------------------------------------------------------------------- #
_SVG = """<svg xmlns="http://www.w3.org/2000/svg">
  <rect x="0" y="0" width="100" height="40"/>
  <text x="10" y="20">Lambda Worker</text>
  <rect x="300" y="0" width="100" height="40"/>
  <text x="310" y="20">S3 Bucket</text>
  <line x1="100" y1="20" x2="300" y2="20" marker-end="url(#arrow)"/>
</svg>"""


def test_svg_text_and_edge(tmp_path):
    f = tmp_path / "a.svg"
    f.write_text(_SVG)
    d = convert(f)
    labels = {n.label for n in d.nodes}
    assert "Lambda Worker" in labels
    assert "S3 Bucket" in labels
    assert len(d.edges) == 1
    # marker-end => directed, and endpoints snap to the two boxes
    e = d.edges[0]
    assert {d.node(e.source).label, d.node(e.target).label} == {
        "Lambda Worker", "S3 Bucket"}
    assert e.confidence < 1.0  # heuristic
    assert d.warnings  # carries a verify-arrows warning


# --------------------------------------------------------------------------- #
# .docx image extraction
# --------------------------------------------------------------------------- #
def test_docx_image_extraction(tmp_path):
    docx = tmp_path / "spec.docx"
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32  # not a real image, just bytes
    with zipfile.ZipFile(docx, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<document/>")
        zf.writestr("word/media/image1.png", png)
        zf.writestr("word/media/image2.jpeg", png)
        zf.writestr("word/media/diagram.emf", b"\x00\x00")  # vector -> skipped
    out = tmp_path / "media"
    imgs = extract_docx_images(docx, out)
    assert sorted(p.name for p in imgs) == ["image1.png", "image2.jpeg"]
    assert all(p.exists() for p in imgs)
    assert not (out / "diagram.emf").exists()  # vector skipped


# --------------------------------------------------------------------------- #
# Batch handover assembly
# --------------------------------------------------------------------------- #
def test_render_many_combines(tmp_path):
    a = convert(_make_vsdx(tmp_path / "a.vsdx"))
    a.name = "system-a"
    f = tmp_path / "b.svg"
    f.write_text(_SVG)
    b = convert(f)
    b.name = "system-b"
    md = render_many([a, b], title="Handover")
    assert md.startswith("# Handover")
    assert "## 1. system-a" in md
    assert "## 2. system-b" in md
    assert "All trust-boundary crossings" in md
