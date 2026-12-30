"""The fonts on this computer that can show Korean, for the Settings page."""
import re
import subprocess

from . import system

# The other regional versions of the CJK fonts look the same in Korean.
OTHER_REGION = re.compile(r" CJK (HK|JP|SC|TC)$")

# The first, a rare and the last syllable. Fontconfig's own `:lang=ko` also wants signs that Pretendard doesn't have.
LINUX = ("fc-list", ":charset=ac00 bdc1 d7a3", "family")
MAC = ("osascript", "-l", "JavaScript", "-e", """
ObjC.import("AppKit");
const manager = $.NSFontManager.sharedFontManager, found = [];
for (const family of ObjC.deepUnwrap(manager.availableFontFamilies)) {
  const font = manager.fontWithFamilyTraitsWeightSize(family, 0, 5, 12);
  if (font.isNil()) continue;
  const has = font.coveredCharacterSet;
  if ([0xac00, 0xbdc1, 0xd7a3].every((c) => has.longCharacterIsMember(c))) found.push(family);
}
found.join("\\n");
""")
WINDOWS = ("powershell", "-NoProfile", "-NonInteractive", "-Command", """
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName PresentationCore
foreach ($family in [Windows.Media.Fonts]::SystemFontFamilies) {
  foreach ($face in $family.GetTypefaces()) {
    $glyphs = $null
    if ($face.TryGetGlyphTypeface([ref]$glyphs)) {
      $map = $glyphs.CharacterToGlyphMap
      if ($map.ContainsKey(0xac00) -and $map.ContainsKey(0xbdc1) -and $map.ContainsKey(0xd7a3)) { $family.Source }
      break
    }
  }
}
""")


def korean_fonts() -> list[str]:
    command = MAC if system.MAC else WINDOWS if system.WINDOWS else LINUX
    try:
        listed = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
                                timeout=30, **system.HIDDEN).stdout
    except (OSError, subprocess.SubprocessError):
        return []  # the page then offers only the default
    families = {line.split(",")[0].strip() for line in listed.splitlines()}
    return sorted((f for f in families if f and not f.startswith(".") and not OTHER_REGION.search(f)), key=str.casefold)
