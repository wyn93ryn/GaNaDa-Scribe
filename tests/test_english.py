import pytest

from lesson_stt.accuracy import score
from lesson_stt.english import WORDS, to_english


@pytest.mark.parametrize("heard, english", [
    ("파이썬에서 넘파이를 씁니다.", "Python에서 NumPy를 씁니다."),
    ("파이 토치하고 텐서 플로우는", "PyTorch하고 TensorFlow는"),
    ("크로스 엔트로피니까 러닝 레이트를", "cross entropy니까 learning rate를"),
    ("쿠다로 코랩이라고 렐루까지", "CUDA로 Colab이라고 ReLU까지"),
    ("드랍 아웃트, 레즈넷18의 백본.", "dropout, ResNet18의 backbone."),
    ("트랜스포머스와 트랜스포머", "Transformers와 Transformer"),
])
def test_sure_english_is_written_in_english(heard, english):
    assert to_english(heard) == english


@pytest.mark.parametrize("text", [
    "브레이크 댄스처럼 움직여요.", "이미지 컨버트를 합니다.", "아담한 집이에요.", "크로스로 놓고", "컴퓨터 데이터 모델 클래스",
    "코랩스는 무너진다", "쿠다란 상자", "합성곱 신경망의 학습률", "PyTorch와 CNN", ""])
def test_the_rest_is_left_alone(text):
    assert to_english(text) == text


def test_the_script_of_a_word_is_no_mistake():
    assert score([("파이토치로 학습합니다.", "PyTorch로 학습합니다.")]) == 1
    assert all(to_english(english) == english for english in WORDS.values())
