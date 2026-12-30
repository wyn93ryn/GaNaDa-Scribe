"""English words that recognition wrote as they sound in Korean.

Only names and technical terms that can't mean anything else are here, so this needs no context and no internet.
The rest is left to the readable version (polish.py), where Claude sees the sentences around a word.
"""
import re

# How it is written in Hangul (a regular expression) and in English. "_" is an optional space.
WORDS = {
    "파이썬": "Python", "파이_?토치": "PyTorch", "텐서_?플로[우어워]?(?!그)": "TensorFlow", "케라스": "Keras", "넘파이": "NumPy", "판다스": "pandas",
    "[맷매]트?_?플롯_?립": "Matplotlib", "[사싸]이킷_?런": "scikit-learn", "오픈_?[시씨]_?(?:브이|비)": "OpenCV", "주피터": "Jupyter", "코랩": "Colab",
    "깃_?허브": "GitHub", "허깅_?페이스": "Hugging Face", "쿠다(?!란)": "CUDA", "자바_?스크립트": "JavaScript", "티케이_?인터": "tkinter",
    "[챗쳇]_?지피티": "ChatGPT", "지피유": "GPU", "[시씨]피유": "CPU", "에이피아이": "API", "에이아이": "AI", "[시씨]엔엔": "CNN", "알엔엔": "RNN", "엘에스티엠": "LSTM",
    "레[즈스]넷": "ResNet", "알렉스_?넷": "AlexNet", "구글넷": "GoogLeNet", "브이지지": "VGG", "이피션트_?넷": "EfficientNet", "모바일_?넷": "MobileNet",
    "유넷": "U-Net", "이미지_?넷": "ImageNet", "엠_?니스트": "MNIST", "트랜스포머스": "Transformers", "트랜스포머": "Transformer",
    "렐루": "ReLU", "소프트_?맥스": "softmax", "시그모이드": "sigmoid", "드[롭랍]_?아웃트?": "dropout", "컨[볼벌]루션": "convolution", "맥스_?풀링": "max pooling",
    "크로스_?엔트로피스?": "cross entropy", "옵티마이저": "optimizer", "[러런]닝_?레이트": "learning rate", "배치_?사이즈": "batch size", "데이터_?로더": "DataLoader",
    "풀리_?커넥티드": "fully connected", "파인_?튜닝": "fine-tuning", "오버_?피팅": "overfitting", "언더_?피팅": "underfitting", "백본": "backbone",
}
# What may follow a word of two syllables, which could be the beginning of another word.
ENDING = (r"(?=(?:은|는|이|가|을|를|의|에|도|로|와|과|만|나|랑|하고|까지|부터|에서|에게|처럼|보다|라고|라는|란|라|이라|이라고|이라는|이란|이랑|이나|이고|이에요|예요"
          r"|요|이요|입니다|인데|이면|면|하|되|된|할|한|해|쪽|용){0,3}(?![가-힣]))")


def _pattern(sounds: str) -> str:
    short = len(re.sub(r"\[[^]]*\]|\(\?!.*?\)", lambda m: "x" if m[0][0] == "[" else "", sounds)) == 2
    return sounds.replace("_?", " ?") + (ENDING if short else "")


_ANY = re.compile("(?<![가-힣])(?:" + "|".join(f"({_pattern(sounds)})" for sounds in WORDS) + ")")
_ENGLISH = list(WORDS.values())


def to_english(text: str) -> str:
    return _ANY.sub(lambda m: _ENGLISH[m.lastindex - 1], text)
