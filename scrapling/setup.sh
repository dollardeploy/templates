#!/bin/bash
# Runs on the server before each start, as the app user (with sudo).
# Installs the Chromium build that matches the locked patchright version.
set -euo pipefail

export PLAYWRIGHT_BROWSERS_PATH="$PWD/browsers"

# Needed by the installer itself, minimal Ubuntu images do not have it
if ! dpkg -s libatomic1 > /dev/null 2>&1; then
  sudo apt-get update
  sudo apt-get install -y libatomic1
fi

# System libraries and fonts, uses sudo itself
uv run --no-sync patchright install-deps chromium
# Full Chromium only, the separate headless shell is not used
uv run --no-sync patchright install --no-shell chromium
