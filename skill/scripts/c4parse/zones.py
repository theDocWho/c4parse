"""Heuristic trust-zone + node-kind classification.

Keyword rules only — **tune ``RULES`` to your org's naming conventions.**
The goal is to pre-tag nodes so a reviewer immediately sees trust-boundary
crossings instead of hand-labelling every box. A parser that already knows a
node's zone/kind (e.g. from a draw.io AWS shape style) wins over these rules.
"""
from __future__ import annotations

import re

from .model import (
    Kind, Node,
    ZONE_PUBLIC, ZONE_EXTERNAL, ZONE_CLIENT, ZONE_UNKNOWN,
)

# (regex, zone, kind, tech) — first match wins. Matched against "label tech".
RULES: list[tuple[str, str, Kind, str | None]] = [
    # --- AWS public-cloud services ---
    (r"\b(s3|simple storage)\b", ZONE_PUBLIC, Kind.DATASTORE, "aws-s3"),
    (r"\b(dynamo ?db|dynamo)\b", ZONE_PUBLIC, Kind.DATASTORE, "aws-dynamodb"),
    (r"\b(rds|aurora|redshift)\b", ZONE_PUBLIC, Kind.DATASTORE, "aws-rds"),
    (r"\blambda\b", ZONE_PUBLIC, Kind.SERVICE, "aws-lambda"),
    (r"\b(api ?gateway|post/put|search|rest api)\b", ZONE_PUBLIC, Kind.SERVICE, "aws-apigateway"),
    (r"\b(sqs)\b", ZONE_PUBLIC, Kind.QUEUE, "aws-sqs"),
    (r"\b(sns|topic)\b", ZONE_PUBLIC, Kind.QUEUE, "aws-sns"),
    (r"\b(eventbridge|event bridge|event bus)\b", ZONE_PUBLIC, Kind.QUEUE, "aws-eventbridge"),
    (r"\bstep ?functions?\b", ZONE_PUBLIC, Kind.SERVICE, "aws-stepfunctions"),
    (r"\b(ec2|auto ?scaling|elb|alb|nlb|load balancer)\b", ZONE_PUBLIC, Kind.SERVICE, "aws-ec2"),
    (r"\bcloudfront\b", ZONE_PUBLIC, Kind.SERVICE, "aws-cloudfront"),
    (r"\b(stream|kinesis|firehose)\b", ZONE_PUBLIC, Kind.QUEUE, "aws-kinesis"),
    (r"\b(cognito|iam)\b", ZONE_PUBLIC, Kind.SERVICE, "aws-iam"),
    # --- external SaaS / partners (data leaving the org) ---
    (r"\b(zapier|stripe|twilio|sendgrid|salesforce|slack|segment|datadog)\b",
     ZONE_EXTERNAL, Kind.EXTERNAL, None),
    # --- clients / actors ---
    (r"\b(user|customer|client|browser|forum|mobile|admin|portal|website)\b",
     ZONE_CLIENT, Kind.ACTOR, None),
]

_DATASTORE_HINTS = re.compile(r"\b(db|database|store|bucket|table|cache|repo)\b", re.I)


def classify(label: str, tech: str | None = None) -> tuple[str, Kind, str | None]:
    """Return ``(zone, kind, tech)`` inferred from a node's label/tech."""
    hay = f"{label} {tech or ''}".lower()
    for pattern, zone, kind, t in RULES:
        if re.search(pattern, hay):
            return zone, kind, t or tech
    if _DATASTORE_HINTS.search(hay):
        return ZONE_UNKNOWN, Kind.DATASTORE, tech
    return ZONE_UNKNOWN, Kind.UNKNOWN, tech


def apply(node: Node) -> Node:
    """Fill in zone/kind/tech on a node unless the parser already set them."""
    zone, kind, tech = classify(node.label, node.tech)
    if node.zone == ZONE_UNKNOWN:
        node.zone = zone
    if node.kind == Kind.UNKNOWN:
        node.kind = kind
    if node.tech is None:
        node.tech = tech
    return node
