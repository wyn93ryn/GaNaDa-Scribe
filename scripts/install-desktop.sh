#!/bin/sh
# Installs Korean Lesson STT as an Ubuntu app for this user. No administrator rights needed.
# Run again after changing the code. "--uninstall" removes the app and keeps your lessons.
set -eu
project=$(cd "$(dirname "$0")/.." && pwd)
data=${XDG_DATA_HOME:-"$HOME/.local/share"}
entry="$data/applications/korean-lesson-stt.desktop"
icon="$data/icons/hicolor/scalable/apps/korean-lesson-stt.svg"
command -v uv >/dev/null || { echo "uv is not installed. See https://docs.astral.sh/uv/" >&2; exit 1; }

if [ "${1:-}" = "--uninstall" ]; then
  uv tool uninstall lesson-stt
  rm -f "$entry" "$icon"
  echo "Removed the app. Your lessons are still in ~/.local/share/korean-lesson-stt."
  exit
fi
command -v ffmpeg >/dev/null || { echo "ffmpeg is not installed. Run: sudo apt install ffmpeg" >&2; exit 1; }

# The tested versions, except yt-dlp, which must stay free to follow YouTube's changes.
versions=$(mktemp)
trap 'rm -f "$versions"' EXIT
uv export --quiet --project "$project" --frozen --no-dev --no-emit-project --no-hashes |
  grep -v '^yt-dlp' > "$versions"
uv tool install --quiet --python 3.12 --force --reinstall-package lesson-stt --constraints "$versions" "$project"

mkdir -p "$(dirname "$entry")" "$(dirname "$icon")"
cp "$project/scripts/icon.svg" "$icon"
cat > "$entry" <<EOF
[Desktop Entry]
Type=Application
Name=Korean Lesson STT
Comment=Korean transcripts for YouTube lessons
Exec="$(uv tool dir --bin)/lesson-stt" --app
Icon=$icon
Terminal=false
Categories=Education;
StartupWMClass=chrome-localhost__-Default
EOF
echo "Installed. Open Korean Lesson STT from your app menu."
