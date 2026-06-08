#!/usr/bin/env python3
"""Minimal MCP (Model Context Protocol) server for c4parse — pure stdlib.

Exposes one tool, ``convert_diagram``, over the MCP stdio transport
(newline-delimited JSON-RPC 2.0). VS Code Copilot *agent mode* (and any other
MCP client) can call it to turn an architecture diagram into security-analysis
text — the diagram is read and converted **locally**; only the resulting text
is ever handed to the model, never the image.

No third-party packages: for source-format diagrams this runs with nothing
installed, which is what you want in a locked-down environment. (The optional
raster-image path still needs the image extras + Tesseract.)

Run directly for a smoke test, or point an MCP client at:
    command: python3
    args:    ["<this-file>"]
"""
import json
import pathlib
import sys
import traceback

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from c4parse import __version__, convert  # noqa: E402
from c4parse.render import render  # noqa: E402

PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "convert_diagram",
        "description": (
            "Convert a C4 / cloud architecture diagram into a data-flow-diagram "
            "text document (nodes by trust zone, directional flows, "
            "trust-boundary crossings, plus a STRIDE prompt) for security "
            "review. Reads the file locally; returns text only — no image is "
            "sent. Supports Mermaid, draw.io, PlantUML/C4-PlantUML, Structurizr "
            "DSL, Visio .vsdx (reliable), SVG and PNG/JPG (best-effort)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Absolute path to the diagram file "
                                   "(.drawio/.mmd/.puml/.dsl/.png/...).",
                },
                "format": {
                    "type": "string",
                    "enum": ["auto", "mermaid", "drawio", "plantuml",
                             "structurizr", "vsdx", "svg", "image"],
                    "description": "Optional parser override (default: auto).",
                },
            },
            "required": ["path"],
        },
    }
]


def _send(msg: dict) -> None:
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def _result(req_id, result) -> None:
    _send({"jsonrpc": "2.0", "id": req_id, "result": result})


def _error(req_id, code, message) -> None:
    _send({"jsonrpc": "2.0", "id": req_id,
           "error": {"code": code, "message": message}})


def _tool_text(text: str, is_error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _call_tool(name: str, args: dict) -> dict:
    if name != "convert_diagram":
        return _tool_text(f"Unknown tool: {name}", is_error=True)
    path = (args or {}).get("path")
    if not path:
        return _tool_text("Missing required argument: path", is_error=True)
    p = pathlib.Path(path).expanduser()
    if not p.exists():
        return _tool_text(f"No such file: {p}", is_error=True)
    fmt = (args or {}).get("format", "auto")
    try:
        diagram = convert(p, fmt=fmt)
    except (ValueError, RuntimeError) as exc:
        return _tool_text(f"Could not convert {p.name}: {exc}", is_error=True)
    return _tool_text(render(diagram))


def handle(msg: dict) -> None:
    method = msg.get("method")
    req_id = msg.get("id")
    is_request = req_id is not None

    if method == "initialize":
        client_version = (msg.get("params") or {}).get("protocolVersion")
        _result(req_id, {
            "protocolVersion": client_version or PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "c4parse", "version": __version__},
        })
    elif method == "tools/list":
        _result(req_id, {"tools": TOOLS})
    elif method == "tools/call":
        params = msg.get("params") or {}
        _result(req_id, _call_tool(params.get("name"),
                                   params.get("arguments") or {}))
    elif method == "ping":
        _result(req_id, {})
    elif method and method.startswith("notifications/"):
        pass  # notifications carry no id and need no response
    elif is_request:
        _error(req_id, -32601, f"Method not found: {method}")


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        try:
            handle(msg)
        except Exception:  # never let one bad message kill the server
            traceback.print_exc(file=sys.stderr)
            if msg.get("id") is not None:
                _error(msg["id"], -32603, "Internal error")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
