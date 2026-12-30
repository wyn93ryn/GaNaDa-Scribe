"""The fonts on this computer that can show Korean, for the Settings page."""
import re
import subprocess

# The other regional versions of the CJK fonts look the same in Korean.
OTHER_REGION = re.compile(r" CJK (HK|JP|SC|TC)$")

# The first, a rare and the last syllable. Fontconfig's own `:lang=ko` also wants signs that Pretendard doesn't have.
HANGUL = ":charset=ac00 bdc1 d7a3"


def korean_fonts() -> list[str]:
    try:
        listed = subprocess.run(["fc-list", HANGUL, "family"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []  # the page then offers only the default
    families = {line.split(",")[0].strip() for line in listed.splitlines()}
    return sorted((f for f in families if f and not OTHER_REGION.search(f)), key=str.casefold)
