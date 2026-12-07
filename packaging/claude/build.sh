#!/bin/sh
# Builds the Claude Desktop extension: dist/natviu-studio.mcpb (one file; the user double-clicks it).
# The extension holds only a small launcher (plugin/launcher.js) that runs the installed Natviu Studio
# with --mcp; Studio itself is not inside. Needs Node (npx). Usage: sh packaging/claude/build.sh
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
OUT=${OUT:-$ROOT/dist}
VER=$(cd "$ROOT" && python3 -c "import re;print(re.search(r'\"(.+?)\"', open('studio/__init__.py').read().split('__version__')[1]).group(1))")
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
cp "$HERE/desktop/manifest.json" "$HERE/desktop/icon.png" "$STAGE/"
mkdir -p "$STAGE/server"
cp "$HERE/plugin/launcher.js" "$STAGE/server/index.js"
# the extension's version follows Studio's
sed -i.bak "s/\"version\": \"[^\"]*\"/\"version\": \"$VER\"/" "$STAGE/manifest.json" && rm "$STAGE/manifest.json.bak"
mkdir -p "$OUT"
npx -y @anthropic-ai/mcpb@2.1.2 validate "$STAGE/manifest.json"
npx -y @anthropic-ai/mcpb@2.1.2 pack "$STAGE" "$OUT/natviu-studio.mcpb"
echo "$OUT/natviu-studio.mcpb"
