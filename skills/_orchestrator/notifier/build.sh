#!/bin/bash
# Build the app that posts the dashboard's Mac notifications: build.sh <where/Orchestrator.app>
# A notification shows the icon of the app that sent it, and osascript can only send as Script Editor.
# Drop an icon.png (1024x1024) beside this script to give the notifications your own icon.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$1
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
app=$work/Orchestrator.app
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
icon_key=""
if [ -f "$here/icon.png" ]; then
  mkdir -p "$work/icon.iconset"
  for size in 16 32 128 256 512; do
    sips -s format png -z $size $size "$here/icon.png" --out "$work/icon.iconset/icon_${size}x${size}.png" >/dev/null
    sips -s format png -z $((size * 2)) $((size * 2)) "$here/icon.png" --out "$work/icon.iconset/icon_${size}x${size}@2x.png" >/dev/null
  done
  iconutil -c icns "$work/icon.iconset" -o "$app/Contents/Resources/icon.icns"
  icon_key="<key>CFBundleIconFile</key><string>icon</string>"
fi
cat >"$app/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>local.orchestrator.dashboard</string>
  <key>CFBundleName</key><string>Orchestrator</string>
  <key>CFBundleExecutable</key><string>Orchestrator</string>
  $icon_key
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSUIElement</key><true/>
</dict></plist>
PLIST
swiftc -O -o "$app/Contents/MacOS/Orchestrator" "$here/main.swift"
codesign --force --sign - "$app"
mkdir -p "$(dirname "$out")"
rm -rf "$out"
mv "$app" "$out"
