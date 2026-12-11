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

# Icône : celle de l'app Picsou officielle (desktop/src-tauri/icons/, Picsou 1.3.10) :
# Assets.car pour macOS 26, icon.icns pour les versions précédentes.
mkdir -p "$APP/Contents/Resources"
cp "$HERE/Resources/AppIcon.icns" "$HERE/Resources/Assets.car" "$APP/Contents/Resources/"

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
add CFBundleIconFile string AppIcon
add CFBundleIconName string Icon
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
  # Attendre la vraie fin de l'ancienne app : sinon macOS refuse de relancer (erreur -600).
  for _ in $(seq 1 20); do pgrep -f "$DEST/Contents/MacOS/Picsou" >/dev/null || break; sleep 0.5; done
  rm -rf "$DEST"
fi
ditto "$APP" "$DEST"
# Fait relire l'icône à macOS, qui garde sinon celle (vide) de l'ancienne version en cache.
touch "$DEST"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$DEST" 2>/dev/null || true
for _ in 1 2 3; do open "$DEST" 2>/dev/null && break; sleep 1; done
echo "Installé : $DEST"
