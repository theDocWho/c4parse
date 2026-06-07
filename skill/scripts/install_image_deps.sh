#!/usr/bin/env bash
#
# Install the OPTIONAL raster-image dependencies from your organisation's
# internal PyPI mirror (Artifactory / Nexus / DevPI), never public PyPI.
#
# You do NOT need this for source-format diagrams (Mermaid/draw.io/PlantUML/
# Structurizr) — those run with zero installs.
#
# Usage:
#   export C4PARSE_INDEX_URL="https://artifactory.mycorp.com/api/pypi/pypi/simple"
#   ./install_image_deps.sh
#
# Optional extra knobs (export before running):
#   C4PARSE_TRUSTED_HOST   host to pass to pip --trusted-host (self-signed TLS)
#   C4PARSE_FIND_LINKS     dir/URL of pre-downloaded wheels for fully air-gapped
#                          installs (uses --no-index --find-links)
#
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REQ="$HERE/requirements-image.txt"

# --- Fully air-gapped: install from a local wheelhouse, no index at all -------
if [ -n "${C4PARSE_FIND_LINKS:-}" ]; then
  echo "Installing from local wheelhouse: $C4PARSE_FIND_LINKS (no index)"
  exec python3 -m pip install --no-index \
    --find-links "$C4PARSE_FIND_LINKS" -r "$REQ"
fi

# --- Internal mirror ----------------------------------------------------------
INDEX_URL="${C4PARSE_INDEX_URL:-${PIP_INDEX_URL:-}}"
if [ -z "$INDEX_URL" ]; then
  cat <<'MSG'
No internal index configured.

If your machine's pip is ALREADY pointed at your corporate mirror (via a global
pip.conf / PIP_INDEX_URL), you can just run:

    python3 -m pip install -r requirements-image.txt

Otherwise set your internal mirror first, e.g.:

    export C4PARSE_INDEX_URL="https://artifactory.mycorp.com/api/pypi/pypi/simple"
    ./install_image_deps.sh

For a fully air-gapped host, point at a local wheelhouse instead:

    export C4PARSE_FIND_LINKS=/path/to/wheels
    ./install_image_deps.sh
MSG
  exit 1
fi

ARGS=(--index-url "$INDEX_URL")
if [ -n "${C4PARSE_TRUSTED_HOST:-}" ]; then
  ARGS+=(--trusted-host "$C4PARSE_TRUSTED_HOST")
fi

echo "Installing image deps from: $INDEX_URL"
python3 -m pip install "${ARGS[@]}" -r "$REQ"
echo
echo "Done. Remember the Tesseract BINARY is a separate OS package (not pip)."
echo "Verify with: tesseract --version"
