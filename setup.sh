#!/usr/bin/env bash
# One-time setup on macOS or Linux: makes .venv and installs the build's Python packages.
# Ubuntu 23.04+ refuses a system-wide `pip install`, so everything goes in .venv.
set -eu
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
    echo "python3 not found. On Ubuntu: sudo apt install python3 python3-venv" >&2
    exit 1
fi

if [ ! -x .venv/bin/python ]; then
    fresh=no
    [ -e .venv ] || fresh=yes
    if ! python3 -m venv .venv; then
        [ "$fresh" = yes ] && rm -rf .venv   # only remove what this run half-made
        echo "Could not create .venv. On Ubuntu: sudo apt install python3-venv  (then run ./setup.sh again)" >&2
        exit 1
    fi
fi

.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt

cat <<'MSG'
Setup done. Build and install a pack with:

  .venv/bin/python -m mcpack.build ore-highlight --install

Run the tests with:

  .venv/bin/python -m unittest discover -s tests -t .

If your game folder isn't found, set MINECRAFT_DIR, for example:
  MINECRAFT_DIR=~/.minecraft .venv/bin/python -m mcpack.build ore-highlight --install
MSG
