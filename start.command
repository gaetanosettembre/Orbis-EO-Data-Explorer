#!/bin/bash
# Start Orbis on macOS: double-click this file in Finder (or run ./start.command).
# Installs uv if you agree, builds the web interface when needed (source checkouts only),
# starts the server and opens the browser.
# Extra arguments go to `orbis serve`, e.g. ./start.command --port 8080
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

fail() {
  echo
  echo "$1"
  [ -t 0 ] && read -r -p "Press Enter to close this window."
  exit 1
}

if ! command -v uv >/dev/null 2>&1; then
  echo "Orbis needs uv, a free tool by Astral that downloads Python and the libraries Orbis"
  echo "uses. It installs into your user folder (~/.local/bin) and needs no administrator"
  echo "rights. More: https://docs.astral.sh/uv/"
  echo
  [ -t 0 ] || fail "uv is not installed. See https://docs.astral.sh/uv/getting-started/installation/"
  read -r -p "Install uv now? [Y/n] " answer
  case "$answer" in
    [nN]*) fail "Orbis cannot start without uv." ;;
  esac
  curl -LsSf https://astral.sh/uv/install.sh | sh || fail "Installing uv failed. See the messages above."
  command -v uv >/dev/null 2>&1 || fail "uv was installed but cannot be found. Open a new window and try again."
  echo
fi
uv run --locked --no-dev python scripts/ensure_frontend.py ||
  fail "Orbis could not prepare the web interface."
uv run --locked --no-dev orbis serve --open "$@" || fail "Orbis stopped with an error."
