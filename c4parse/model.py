"""Intermediate representation (IR) shared by every parser.

Each parser — whether it reads a Mermaid source file or OCRs a PNG —
produces a :class:`Diagram`. The renderer consumes only the IR, so the
output document is identical regardless of how the diagram came in.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Kind(str, Enum):
    SERVICE = "service"
    DATASTORE = "datastore"
    QUEUE = "queue"          # SQS/SNS/EventBridge/Kinesis/streams
    EXTERNAL = "external"    # third-party SaaS / partner system
    ACTOR = "actor"          # human / external client
    UNKNOWN = "unknown"


class Flow(str, Enum):
    SYNC = "sync"
    ASYNC = "async"
    UNKNOWN = "unknown"


# Coarse trust zones — the buckets that actually matter for a security review.
ZONE_PUBLIC = "public-cloud"
ZONE_PRIVATE = "internal-private-cloud"
ZONE_EXTERNAL = "external-saas"
ZONE_CLIENT = "client"
ZONE_UNKNOWN = "unknown"


@dataclass
class Node:
    id: str
    label: str
    kind: Kind = Kind.UNKNOWN
    zone: str = ZONE_UNKNOWN
    tech: str | None = None          # e.g. "aws-lambda", "aws-dynamodb"
    confidence: float = 1.0          # < 1.0 == inferred (image path)
    source_ref: str | None = None    # provenance, for debugging


@dataclass
class Edge:
    source: str
    target: str
    label: str | None = None
    flow: Flow = Flow.UNKNOWN
    protocol: str | None = None
    confidence: float = 1.0


@dataclass
class Boundary:
    name: str
    zone: str = ZONE_UNKNOWN
    members: list[str] = field(default_factory=list)


@dataclass
class Diagram:
    name: str = "architecture"
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    boundaries: list[Boundary] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    provenance: str = "unknown"      # which parser produced this

    def node(self, node_id: str) -> Node | None:
        return next((n for n in self.nodes if n.id == node_id), None)

    def zone_of(self, node_id: str) -> str:
        n = self.node(node_id)
        return n.zone if n else ZONE_UNKNOWN

    def add_node(self, node: Node) -> Node:
        """Add a node, or return the existing one with the same id."""
        existing = self.node(node.id)
        if existing:
            # Prefer a real label over a bare id placeholder.
            if existing.label == existing.id and node.label != node.id:
                existing.label = node.label
            return existing
        self.nodes.append(node)
        return node
