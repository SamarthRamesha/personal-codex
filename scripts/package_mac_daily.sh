#!/bin/bash
set -euo pipefail

if [ "$#" != 2 ]; then
  echo "Usage: package_mac_daily.sh DESKTOP_APP NEW_DAILY_APP" >&2
  exit 2
fi

root="$(cd "$(dirname "$0")/.." && pwd)"
desktop="$1"
daily="$2"
test -x "$desktop/Contents/MacOS/personal-codex"
test ! -e "$daily"
test ! -L "$daily"
mkdir "$daily"
contents="$daily/Contents"
runtime="$contents/Resources/runtime"
mkdir -p "$contents/MacOS" "$contents/Applications" "$runtime/app" "$runtime/scripts"
ditto "$desktop" "$contents/Applications/Personal Codex.app"
cp "$root"/app/*.py "$runtime/app/"
cp "$root/scripts/offline_workstation.py" "$root/scripts/private_backend.py" "$runtime/scripts/"
cat > "$contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleExecutable</key><string>personal-codex-daily</string>
  <key>CFBundleIdentifier</key><string>local.personalcodex.daily</string>
  <key>CFBundleName</key><string>Personal Codex Daily</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.2.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>LSUIElement</key><true/>
</dict>
</plist>
PLIST
daily_cache="$(mktemp -d "${TMPDIR:-/tmp}/personal-codex-daily-build.XXXXXX")"
trap 'rm -rf "$daily_cache"' EXIT
xcrun swiftc -swift-version 5 -target arm64-apple-macos14.0 -O -module-cache-path "$daily_cache" "$root/scripts/mac_daily_launcher.swift" \
  -o "$contents/MacOS/personal-codex-daily"
codesign --force --sign - "$daily"
codesign --verify --deep --strict "$daily"
"$contents/MacOS/personal-codex-daily" --check-layout
