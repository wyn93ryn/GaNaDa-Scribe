import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "src/lesson_stt/static/keywords.js"


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_which_words_are_coloured():
    cases = [
        ("신경망, 로스", "신경망은 크로스 엔트로피 로스를 씁니다", ["신경망", "로스"]),  # not inside 크로스
        ("AI\nCNN", "ai로 TRAIN한 CNN은 AIR가 아님", ["ai", "CNN"]),
        ("배치 사이즈", "배치사이즈와 배치 사이즈", ["배치사이즈", "배치 사이즈"]),
        ("학습, 학습률", "학습률과 학습", ["학습률", "학습"]),  # the longer one first
        ("학습률, 신경망", "차등학습률과 합성곱신경망을", ["학습률", "신경망"]),  # longer words also inside others
        ("C++, f(x)", "C++로 f(x)를", ["C++", "f(x)"]),
        (" , ,\n", "아무것도 없음", None),
    ]
    program = SCRIPT.read_text(encoding="utf-8") + """
console.log(JSON.stringify(JSON.parse(process.argv[1]).map(([words, text]) => { const p = keywordPattern(words); return p && text.match(p); })))"""
    out = subprocess.run(["node", "-e", program, json.dumps([c[:2] for c in cases])], capture_output=True, encoding="utf-8", check=True).stdout
    assert json.loads(out) == [c[2] for c in cases]
