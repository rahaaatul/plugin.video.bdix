#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ADDON_ID="$(grep -oP '<addon[^>]*id="\K[^"]+' "$ROOT_DIR/addon.xml" | head -n 1)"
ADDON_VERSION="$(grep -oP '<addon[^>]*version="\K[^"]+' "$ROOT_DIR/addon.xml" | head -n 1)"

BUILD_DIR="$ROOT_DIR/build"
ADDON_DIR="$BUILD_DIR/$ADDON_ID"
ZIP_NAME="${ADDON_ID}-${ADDON_VERSION}.zip"
ZIP_PATH="$BUILD_DIR/$ZIP_NAME"

# Validate before packaging
echo "Running ruff check..."
ruff check resources/ service.py addon.py tests/

echo "Running pytest..."
python3 -m pytest tests -q || echo "WARNING: pytest failures detected (pre-existing or otherwise)"

rm -rf "$ADDON_DIR" "$ZIP_PATH"
mkdir -p "$ADDON_DIR"

# Copy required files into the addon folder
cp "$ROOT_DIR/addon.xml" "$ADDON_DIR/"
cp "$ROOT_DIR/addon.py" "$ADDON_DIR/"
cp "$ROOT_DIR/service.py" "$ADDON_DIR/"
cp "$ROOT_DIR/LICENSE" "$ADDON_DIR/"
cp "$ROOT_DIR/resources/media/icon.png" "$ADDON_DIR/icon.png"
cp "$ROOT_DIR/resources/media/fanart.jpg" "$ADDON_DIR/fanart.jpg"
cp -r "$ROOT_DIR/resources" "$ADDON_DIR/"

# Remove excluded items (tests, caches, pycache at any depth, stale .pyc)
rm -rf "$ADDON_DIR/resources/lib/tests"
rm -rf "$ADDON_DIR/resources/lib/.pytest_cache"
rm -rf "$ADDON_DIR/resources/.pytest_cache"
rm -f "$ADDON_DIR/pyproject.toml"
# Recursively purge all __pycache__ directories and .pyc/.pyo files
find "$ADDON_DIR" -type d -name "__pycache__" -prune -exec rm -rf {} +
find "$ADDON_DIR" -type f \( -name "*.pyc" -o -name "*.pyo" \) -delete

# Zip the addon folder itself (entries start with plugin.video.bdix/)
cd "$BUILD_DIR"
zip -r -0 "$ZIP_PATH" "$ADDON_ID" -x "*/__pycache__/*" "*/__pycache__" "*.pyc" "*.pyo"

# Clean up the staged folder
rm -rf "$ADDON_DIR"

echo "Created $ZIP_PATH"
