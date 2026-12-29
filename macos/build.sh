#!/bin/bash
# Build a local desktop bundle bound to one checkout. Never distribute the result.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd -P)
project=$(cd "${1:-$src/..}" && pwd -P)
agent=${2:-}
if [[ ! -x "$project/nightly.sh" || ( -n "$agent" && ! "$agent" =~ ^[0-9a-f]{32}$ ) ]]; then
  echo "Usage: $0 [KoKoRo checkout [initial agent SID]]" >&2
  exit 2
fi

mkdir -p "$src/build"
cd "$src/build"
app=KoKoRo.app
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources" KoKoRo.iconset
swift "$src/Icon.swift"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" icon.png --out "KoKoRo.iconset/icon_${size}x${size}.png" >/dev/null
  sips -z "$((size*2))" "$((size*2))" icon.png --out "KoKoRo.iconset/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns KoKoRo.iconset -o "$app/Contents/Resources/KoKoRo.icns"
cp "$src/Desktop.js" "$src/DockBadge.js" "$app/Contents/Resources/"
python3 -B - "$project" "$agent" <<'PY'
import os
import plistlib
import sys

project, agent = sys.argv[1:]
with open("KoKoRo.app/Contents/Info.plist", "wb") as stream:
    plistlib.dump({
        "CFBundleName": "KoKoRo",
        "CFBundleDisplayName": "KoKoRo",
        "CFBundleExecutable": "KoKoRo",
        "CFBundleIconFile": "KoKoRo",
        "CFBundleIdentifier": "local.kokoro.desktop.preview",
        "CFBundleShortVersionString": "0.5",
        "CFBundleVersion": "5",
        "CFBundlePackageType": "APPL",
        "NSHighResolutionCapable": True,
        "NSPrincipalClass": "NSApplication",
        "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
        "KoKoRoProject": project,
        "KoKoRoLauncher": project + "/nightly.sh",
        "KoKoRoAgent": agent,
        "KoKoRoLocalProxy": os.getenv("KOKORO_DESKTOP_PROXY") == "1",
    }, stream)
PY
swiftc -swift-version 5 "$src/main.swift" "$src/Network.swift" \
  -o "$app/Contents/MacOS/KoKoRo" -framework Cocoa -framework WebKit
codesign --force --sign - "$app"
codesign --verify --strict "$app"
echo "Built $PWD/$app"
