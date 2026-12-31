#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")/../.."
root=$(pwd -P)
out="$root/build/kokoro-memory"
bundle="$out/kokoro-memory.app"
mkdir -p "$bundle/Contents/MacOS" "$bundle/Contents/Resources" "$out/Memory.iconset"
swiftc -swift-version 5 macos/memory/main.swift macos/memory/Network.swift -o "$bundle/Contents/MacOS/kokoro-memory" -framework Cocoa -framework WebKit
cp macos/memory/Desktop.js "$bundle/Contents/Resources/"
swift macos/memory/Icon.swift "$out/Memory.iconset"
iconutil -c icns "$out/Memory.iconset" -o "$bundle/Contents/Resources/Memory.icns"
python3 -B - "$bundle" "$root" <<'PY'
import json,plistlib,re,sys
from pathlib import Path
root=Path(sys.argv[2]).resolve()
manifest=json.loads((root/'.kokoro/shared/agents/Memory/manifest.json').read_text())
if manifest['name']!='Memory' or not re.fullmatch('[a-f0-9]{32}',manifest['sid']):
    sys.exit("Expected local Memory session")
with (Path(sys.argv[1]) / 'Contents/Info.plist').open('wb') as f:
    plistlib.dump(dict(CFBundleName='kokoro-memory',CFBundleDisplayName='kokoro-memory',
        CFBundleIdentifier='local.kokoro.memory.desktop',CFBundlePackageType='APPL',
        CFBundleExecutable='kokoro-memory',CFBundleShortVersionString='1.1',CFBundleVersion='2',
        CFBundleIconFile='Memory',NSPrincipalClass='NSApplication',NSHighResolutionCapable=True,
        NSAppTransportSecurity=dict(NSAllowsLocalNetworking=True),KoKoRoProject=str(root),
        KoKoRoLauncher=str(root/'scripts/memory-lab'),KoKoRoAgent=manifest['sid']),f)
PY
codesign --force --sign - "$bundle"
codesign --verify --strict "$bundle"
echo "$bundle"
