#!/bin/sh
# Installs GaNaDa-Scribe as a Mac app for this user. No administrator rights needed.
# Run again after changing the code. "--uninstall" removes the app and keeps your lessons.
set -eu
project=$(cd "$(dirname "$0")/.." && pwd)
app="$HOME/Applications/GaNaDa-Scribe.app"
data="$HOME/Library/Application Support/GaNaDa-Scribe"
command -v uv >/dev/null || { echo "uv is not installed. See https://docs.astral.sh/uv/" >&2; exit 1; }

if [ "${1:-}" = "--uninstall" ]; then
  uv tool uninstall lesson-stt
  rm -rf "$app"
  echo "Removed the app. Your lessons are still in $data."
  exit
fi
[ "$(uname -m)" = arm64 ] || { echo "This needs a Mac with Apple silicon (M1 or newer)." >&2; exit 1; }
[ "$(sw_vers -productVersion | cut -d. -f1)" -ge 14 ] || { echo "This needs macOS 14 or newer." >&2; exit 1; }
command -v ffmpeg >/dev/null || { echo "ffmpeg is not installed. With Homebrew (https://brew.sh), run: brew install ffmpeg" >&2; exit 1; }
command -v node >/dev/null || echo "Node.js is not installed, and YouTube downloads need it. With Homebrew, run: brew install node" >&2
if pgrep -f "$(uv tool dir)/lesson-stt/" >/dev/null; then
  echo "GaNaDa-Scribe is running. Close its window, wait until its work is done, and run this again." >&2
  exit 1
fi

# The tested versions, except yt-dlp, which must stay free to follow YouTube's changes.
versions=$(mktemp)
trap 'rm -f "$versions"' EXIT
uv export --quiet --project "$project" --frozen --no-dev --no-emit-project --no-hashes |
  grep -v '^yt-dlp' > "$versions"
uv tool install --quiet --python 3.12 --force --reinstall-package lesson-stt --constraints "$versions" "$project"

rm -rf "$app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
cp "$project/scripts/icon.icns" "$app/Contents/Resources/icon.icns"
cat > "$app/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>GaNaDa-Scribe</string>
  <key>CFBundleIdentifier</key><string>io.github.wyn93ryn.ganada-scribe</string>
  <key>CFBundleExecutable</key><string>GaNaDa-Scribe</string>
  <key>CFBundleIconFile</key><string>icon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$(uv version --project "$project" --short)</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>LSUIElement</key><true/>
  <key>LSArchitecturePriority</key><array><string>arm64</string></array>
  <key>LSRequiresNativeExecution</key><true/>
</dict></plist>
EOF
# It starts the app and ends, so that opening it again shows the window again. "set -m" gives the app a process group
# of its own, as macOS stops everything in the group of a program that has ended. A script has no processor type, so
# without "arch" (and the two keys above) macOS may run all of it as an Intel program.
cat > "$app/Contents/MacOS/GaNaDa-Scribe" <<EOF
#!/bin/sh
set -m
mkdir -p "\$HOME/Library/Logs"
nohup arch -arm64 "$(uv tool dir --bin)/lesson-stt" --app </dev/null >>"\$HOME/Library/Logs/GaNaDa-Scribe.log" 2>&1 &
EOF
chmod +x "$app/Contents/MacOS/GaNaDa-Scribe"
echo "Installed. Open GaNaDa-Scribe from Spotlight, or from the Applications folder in your home folder."
