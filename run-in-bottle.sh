#!/usr/bin/env bash
# Run worker.py with the Windows Python inside the Bottles wine prefix that
# hosts the MetaTrader terminal. Arguments are passed through to worker.py:
#
#   ./run-in-bottle.sh              # continuous synchronization
#   ./run-in-bottle.sh --once       # one synchronization cycle
#   ./run-in-bottle.sh --config config.fx.json
#
# The Wine runner comes from the bottle's own configuration, so upgrading it in
# Bottles needs no change here. Both sides must use the same one: the terminal's
# wineserver owns the prefix, and a different Wine refuses to talk to it with
# "version mismatch". Set RUNNER to override, e.g. to try another runner:
#
#   RUNNER=soda-9.0-1 ./run-in-bottle.sh --once
#
# The project directory must be visible to the Bottles flatpak. Once:
#
#   flatpak override --user --filesystem="$PWD" com.usebottles.bottles
set -euo pipefail

BOTTLE="mt5-clear"
RUNNER="${RUNNER:-}"
WINDOWS_PYTHON='C:/users/rnm/AppData/Local/Programs/Python/Python311/python.exe'

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

exec flatpak run \
  --env=PROJECT_DIR="$PROJECT_DIR" \
  --env=BOTTLE="$BOTTLE" \
  --env=RUNNER="$RUNNER" \
  --env=WINDOWS_PYTHON="$WINDOWS_PYTHON" \
  --command=sh com.usebottles.bottles -c '
    set -eu
    data="$HOME/.var/app/com.usebottles.bottles/data/bottles"
    export WINEPREFIX="$data/bottles/$BOTTLE"
    export WINEDEBUG="${WINEDEBUG:--all}"

    if [ ! -d "$PROJECT_DIR" ]; then
      echo "run-in-bottle: $PROJECT_DIR is not visible inside the flatpak sandbox." >&2
      echo "run-in-bottle: run flatpak override --user --filesystem=$PROJECT_DIR com.usebottles.bottles" >&2
      exit 1
    fi

    config="$WINEPREFIX/bottle.yml"
    if [ -n "$RUNNER" ]; then
      source="RUNNER override"
    else
      RUNNER="$(sed -n "s/^Runner:[[:space:]]*//p" "$config" 2>/dev/null | head -n 1)"
      source="$config"
    fi

    if [ -z "$RUNNER" ]; then
      echo "run-in-bottle: no Runner found in $config for bottle $BOTTLE." >&2
      echo "run-in-bottle: set RUNNER=<runner> to choose one explicitly." >&2
      exit 1
    fi

    wine="$data/runners/$RUNNER/bin/wine"
    if [ ! -x "$wine" ]; then
      echo "run-in-bottle: runner $RUNNER (from $source) has no wine at $wine." >&2
      echo "run-in-bottle: available runners:" >&2
      ls -1 "$data/runners" >&2
      exit 1
    fi

    cd "$PROJECT_DIR"
    exec "$wine" "$WINDOWS_PYTHON" -u worker.py "$@"
  ' sh "$@"
