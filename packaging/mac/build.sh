#!/usr/bin/env bash
# Builds "Natviu Studio.app" and the NatviuStudio-<version>-mac.dmg installer (Apple silicon).
#
#   bash packaging/mac/build.sh                 # unsigned: for testing on this Mac
#   MAC_SIGN_ID="Developer ID Application: Name (TEAMID)" \
#   MAC_NOTARY_PROFILE=natviu-notary bash packaging/mac/build.sh   # signed and notarised
#
# Needs a Python with requirements.txt + requirements-build.txt installed (PYTHON, default python3).
# MAC_NOTARY_PROFILE is a profile saved once with `xcrun notarytool store-credentials`.
# MAC_SELFTEST_RAW=<photo> runs the program's self-test on that RAW before signing.
set -euo pipefail
cd "$(dirname "$0")/../.."
PY=${PYTHON:-python3}
OUT=${OUT:-dist}
VER=$("$PY" -c "import studio; print(studio.__version__)")
APP="$OUT/Natviu Studio.app"
DMG="$OUT/NatviuStudio-$VER-mac.dmg"

"$PY" -m PyInstaller --noconfirm --clean --distpath "$OUT" --workpath build/pyinstaller packaging/mac/NatviuStudio.spec

# Optional check of the built program on one RAW (GitHub uses a public sample photo).
if [[ -n "${MAC_SELFTEST_RAW:-}" ]]; then
  STUDIO_DATA="$(mktemp -d)" "$APP/Contents/MacOS/Natviu Studio" --selftest "$MAC_SELFTEST_RAW"
fi

if [[ -n "${MAC_SIGN_ID:-}" ]]; then
  # Inside out: every library and program first, the bundle last.
  find "$APP/Contents" -type f \( -name "*.dylib" -o -name "*.so" -o -perm -u+x \) -print0 |
    xargs -0 -n 50 codesign --force --timestamp --options runtime \
      --entitlements packaging/mac/entitlements.plist -s "$MAC_SIGN_ID" 2>/dev/null || true
  codesign --force --timestamp --options runtime --entitlements packaging/mac/entitlements.plist \
    -s "$MAC_SIGN_ID" "$APP"
  codesign --verify --deep --strict "$APP"
else
  codesign --force --deep -s - "$APP"     # ad-hoc: runs on this Mac only
fi

# The installer: the program and a shortcut to Applications, to drag one onto the other.
STAGE=$(mktemp -d)
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
rm -f "$DMG"
hdiutil create -volname "Natviu Studio" -srcfolder "$STAGE" -fs HFS+ -format ULMO -ov "$DMG" >/dev/null
rm -rf "$STAGE"

if [[ -n "${MAC_SIGN_ID:-}" ]]; then
  codesign --force --timestamp -s "$MAC_SIGN_ID" "$DMG"
  if [[ -n "${MAC_NOTARY_PROFILE:-}" ]]; then
    xcrun notarytool submit "$DMG" --keychain-profile "$MAC_NOTARY_PROFILE" --wait
    xcrun stapler staple "$DMG"
  fi
fi
echo "Ready: $DMG ($(du -h "$DMG" | cut -f1))"
