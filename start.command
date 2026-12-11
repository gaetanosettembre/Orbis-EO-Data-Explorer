#!/bin/bash
# Start Orbis on macOS: double-click this file in Finder (or run ./start.command).
# Builds the web interface when needed, starts the server and opens the browser.
# Extra arguments go to `orbis serve`, e.g. ./start.command --port 8080
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

fail() {
  echo
  echo "$1"
  [ -t 0 ] && read -r -p "Press Enter to close this window."
  exit 1
}

command -v uv >/dev/null 2>&1 ||
  fail "uv is not installed. See https://docs.astral.sh/uv/getting-started/installation/"
uv run --locked python scripts/ensure_frontend.py || fail "Orbis could not prepare the web interface."
uv run --locked orbis serve --open "$@" || fail "Orbis stopped with an error."
