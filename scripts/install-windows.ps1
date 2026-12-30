# Installs GaNaDa-Scribe as a Windows app for this user. No administrator rights needed.
#   powershell -ExecutionPolicy Bypass -File scripts\install-windows.ps1
# Run again after changing the code. "-Uninstall" removes the app and keeps your lessons.
param([switch]$Uninstall)
$ErrorActionPreference = 'Stop'
function Fail($text) { Write-Host $text -ForegroundColor Red; exit 1 }
function Has($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }

$project = Split-Path -Parent $PSScriptRoot
$data = Join-Path $env:LOCALAPPDATA 'GaNaDa-Scribe'
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'GaNaDa-Scribe.lnk'
$icon = Join-Path $data 'icon.ico'
$notices = 'HKCU:\Software\Classes\AppUserModelId\GaNaDaScribe'
if (-not (Has uv)) { Fail 'uv is not installed. Run: winget install astral-sh.uv   Then open a new terminal.' }
$tool = Join-Path (uv tool dir) 'lesson-stt'

# Windows can't replace the files of a program that is running.
if (Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith("$tool\", 'OrdinalIgnoreCase') }) {
  Fail 'GaNaDa-Scribe is running. Close its window, wait until its work is done, and run this again.'
}
if ($Uninstall) {
  uv tool uninstall lesson-stt
  if ($LASTEXITCODE) { Fail 'The app could not be removed.' }
  Remove-Item $shortcut, $icon -ErrorAction SilentlyContinue
  Remove-Item $notices -Recurse -ErrorAction SilentlyContinue
  Write-Host "Removed the app. Your lessons are still in $data."
  exit
}
if (-not [Environment]::Is64BitOperatingSystem) { Fail 'This needs 64-bit Windows.' }
if (-not (Has ffmpeg)) { Fail 'ffmpeg is not installed. Run: winget install Gyan.FFmpeg   Then open a new terminal.' }
if (-not (Has node)) { Write-Host 'Node.js is not installed, and YouTube downloads need it. Run: winget install OpenJS.NodeJS.LTS' -ForegroundColor Yellow }
if (-not (Test-Path "$env:SystemRoot\System32\msvcp140.dll")) {
  Fail 'The Visual C++ runtime is not installed. Run: winget install Microsoft.VCRedist.2015+.x64'
}

# The tested versions, except yt-dlp, which must stay free to follow YouTube's changes.
$versions = [IO.Path]::GetTempFileName()
try {
  $all = uv export --quiet --project $project --frozen --no-dev --no-emit-project --no-hashes
  if ($LASTEXITCODE) { Fail 'The list of tested versions could not be read.' }
  $all | Where-Object { $_ -notmatch '^yt-dlp' } | Set-Content -Encoding ascii $versions
  uv tool install --quiet --python 3.12 --force --reinstall-package lesson-stt --constraints $versions $project
  if ($LASTEXITCODE) { Fail 'The app could not be installed. See the message above.' }
} finally { Remove-Item $versions }

New-Item -ItemType Directory -Force $data | Out-Null
Copy-Item (Join-Path $PSScriptRoot 'icon.ico') $icon
# pythonw has no console window.
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
$link.TargetPath = Join-Path $tool 'Scripts\pythonw.exe'
$link.Arguments = '-m lesson_stt --app'
$link.WorkingDirectory = $data
$link.IconLocation = $icon
$link.Description = 'Korean transcripts for YouTube lessons'
$link.Save()
New-Item -Force $notices | Out-Null
Set-ItemProperty $notices DisplayName 'GaNaDa-Scribe'
Set-ItemProperty $notices IconUri $icon
Write-Host 'Installed. Open GaNaDa-Scribe from the Start menu.'
