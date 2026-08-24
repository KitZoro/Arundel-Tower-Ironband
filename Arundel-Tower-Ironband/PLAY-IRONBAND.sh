#!/usr/bin/env bash
set -u
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is required." >&2
  exit 1
fi
if ! python3 -c 'import pygame' >/dev/null 2>&1; then
  echo "pygame is not installed."
  echo "Install it with: python3 -m pip install --user pygame"
  echo
  read -r -p "Press Enter to close..." _ || true
  exit 1
fi
exec python3 "$HERE/arundel_tower_ironband.py"
