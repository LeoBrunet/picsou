#!/usr/bin/env bash
# Construit Picsou.app et l'installe dans ~/Applications. Option : --no-install
set -euo pipefail
HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(cd -- "$HERE/.." && pwd)
APP="$HERE/build/Picsou.app"
DEST="$HOME/Applications/Picsou.app"
ID=se.leobrunet.picsou

command -v xcrun >/dev/null || { echo "Xcode est nécessaire." >&2; exit 1; }
mkdir -p "$APP/Contents/MacOS"
xcrun --sdk macosx swiftc -swift-version 5 -O -parse-as-library \
  -target "$(uname -m)-apple-macos14.0" -o "$APP/Contents/MacOS/Picsou" "$HERE"/Sources/*.swift

PLIST="$APP/Contents/Info.plist"
rm -f "$PLIST"
plutil -create xml1 "$PLIST"
add() { plutil -insert "$1" "-$2" "$3" "$PLIST"; }
add CFBundleExecutable string Picsou
add CFBundleIdentifier string "$ID"
add CFBundleName string Picsou
add CFBundlePackageType string APPL
add CFBundleDevelopmentRegion string fr
add CFBundleShortVersionString string 1.0
add CFBundleVersion string 1
add LSMinimumSystemVersion string 14.0
add LSApplicationCategoryType string public.app-category.finance
add NSHighResolutionCapable bool true
add NSAppTransportSecurity json '{"NSAllowsLocalNetworking":true}'
add PicsouRoot string "$ROOT"
codesign --force --sign - "$APP"

[ "${1:-}" = --no-install ] && { echo "Construit : $APP"; exit 0; }
mkdir -p "$HOME/Applications"
if [ -e "$DEST" ]; then
  # Ne jamais remplacer une autre app du même nom.
  found=$(plutil -extract CFBundleIdentifier raw "$DEST/Contents/Info.plist" 2>/dev/null || true)
  [ "$found" = "$ID" ] || { echo "$DEST est une autre app : déplace-la d'abord." >&2; exit 1; }
  osascript -e "tell application id \"$ID\" to quit" >/dev/null 2>&1 || true
  rm -rf "$DEST"
fi
ditto "$APP" "$DEST"
open "$DEST"
echo "Installé : $DEST"
