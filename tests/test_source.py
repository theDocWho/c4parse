"""Tests for the reliable source-format parsers."""
from pathlib import Path

import pytest

from c4parse import convert
from c4parse.model import Flow, Kind, ZONE_EXTERNAL, ZONE_PUBLIC
from c4parse.parsers import source
from c4parse.render import render

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def test_mermaid_sample_nodes_and_edges():
    d = convert(SAMPLES / "gopher_holes.mmd")
    labels = {n.label for n in d.nodes}
    assert "DynamoDB Table" in labels
    assert "Zapier" in labels
    # 18 flows in the fixture.
    assert len(d.edges) == 18
    # Two subgraphs -> two boundaries.
    assert {b.name for b in d.boundaries} == {"Gopher Holes Unlimited",
                                              "National Rodent Registry"}


def test_mermaid_classification():
    d = convert(SAMPLES / "gopher_holes.mmd")
    ddb = next(n for n in d.nodes if n.label == "DynamoDB Table")
    assert ddb.kind == Kind.DATASTORE
    assert ddb.tech == "aws-dynamodb"
    assert ddb.zone == ZONE_PUBLIC
    zapier = next(n for n in d.nodes if n.label == "Zapier")
    assert zapier.zone == ZONE_EXTERNAL


def test_mermaid_async_flow():
    d = convert(SAMPLES / "gopher_holes.mmd")
    eb_to_zapier = next(
        e for e in d.edges
        if d.node(e.source).label == "EventBridge"
        and d.node(e.target).label == "Zapier"
    )
    assert eb_to_zapier.flow == Flow.ASYNC


def test_boundary_crossing_in_render():
    d = convert(SAMPLES / "gopher_holes.mmd")
    md = render(d)
    assert "CROSSES BOUNDARY" in md
    assert "Trust-boundary crossings" in md


def test_drawio_inline(tmp_path):
    xml = """<mxGraphModel><root>
      <mxCell id="0"/>
      <mxCell id="api" value="API Gateway" vertex="1"
              style="shape=mxgraph.aws4.api_gateway" parent="0"/>
      <mxCell id="db" value="RDS Postgres" vertex="1"
              style="shape=mxgraph.aws4.rds" parent="0"/>
      <mxCell id="e1" edge="1" source="api" target="db"
              style="dashed=1" parent="0"/>
    </root></mxGraphModel>"""
    f = tmp_path / "a.drawio"
    f.write_text(xml)
    d = convert(f)
    assert {n.label for n in d.nodes} == {"API Gateway", "RDS Postgres"}
    assert d.edges[0].flow == Flow.ASYNC


def test_plantuml_c4():
    text = '''@startuml
    Person(user, "User")
    Container(api, "API", "Java")
    ContainerDb(db, "Database", "PostgreSQL")
    Rel(user, api, "Uses", "HTTPS")
    Rel(api, db, "Reads/Writes", "JDBC")
    @enduml'''
    d = source.parse_plantuml(text, "t")
    assert {n.label for n in d.nodes} == {"User", "API", "Database"}
    assert any(e.protocol == "HTTPS" for e in d.edges)


def test_structurizr_dsl():
    text = '''workspace {
      model {
        user = person "User"
        sys = softwareSystem "Sys" {
          web = container "Web" "" "Nginx"
          db = container "Db" "" "Postgres"
        }
        user -> web "Uses"
        web -> db "Queries"
      }
    }'''
    d = source.parse_structurizr(text, "t")
    assert "Web" in {n.label for n in d.nodes}
    assert len(d.edges) == 2


def test_unknown_format(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text("not a diagram")
    with pytest.raises(ValueError):
        convert(f)
