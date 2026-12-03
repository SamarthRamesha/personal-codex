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
cp "$root/THIRD_PARTY_NOTICES.txt" "$contents/Resources/THIRD_PARTY_NOTICES.txt"
python3 - "$root" "$contents/Info.plist" <<'PY_META'
from pathlib import Path
import json,plistlib,subprocess,sys
root=Path(sys.argv[1])
version=json.loads((root/'desktop/package.json').read_text())['version']
source=subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip()
subprocess.run(['git','-C',str(root),'diff','--quiet','HEAD','--','app','scripts','desktop','THIRD_PARTY_NOTICES.txt','third_party'],check=True)
Path(sys.argv[2]).write_bytes(plistlib.dumps({
 'CFBundleExecutable':'personal-codex-daily','CFBundleIdentifier':'local.personalcodex.daily',
 'CFBundleName':'Personal Codex','CFBundleDisplayName':'Personal Codex','CFBundlePackageType':'APPL',
 'CFBundleShortVersionString':version,'CFBundleVersion':'5','LSMinimumSystemVersion':'14.0',
 'LSUIElement':True,'PersonalCodexSourceCommit':source,
}))
PY_META

daily_cache="$(mktemp -d "${TMPDIR:-/tmp}/personal-codex-daily-build.XXXXXX")"
trap 'rm -rf "$daily_cache"' EXIT
xcrun swiftc -swift-version 5 -target arm64-apple-macos14.0 -O -module-cache-path "$daily_cache" "$root/scripts/mac_daily_launcher.swift" \
  -o "$contents/MacOS/personal-codex-daily"
codesign --force --sign - "$daily"
codesign --verify --deep --strict "$daily"
"$contents/MacOS/personal-codex-daily" --check-layout
"$contents/MacOS/personal-codex-daily" --self-test-python
