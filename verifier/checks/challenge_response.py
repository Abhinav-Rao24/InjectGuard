"""Challenge-response: does the recording say what the server asked for?

Speech recognition is a small offline Vosk model. In digits mode the recognised
number words must reproduce the issued digit string in order; in phrase mode the
recognised words must cover the issued phrase. This is the check that a replayed
recording of a different session cannot pass, because it never contained the
content the server just chose.
"""
from __future__ import annotations

import json
import re
import wave
from pathlib import Path

_DIGIT_WORDS = {
    "zero": "0", "oh": "0", "o": "0", "one": "1", "two": "2", "to": "2", "too": "2", "three": "3",
    "four": "4", "for": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}

_MODEL = None


def _load_model(model_path: str):
    global _MODEL
    if _MODEL is None:
        from vosk import Model  # imported lazily so tests can run without it

        _MODEL = Model(model_path)
    return _MODEL


def transcribe(wav_path: Path, model_path: str) -> str:
    from vosk import KaldiRecognizer

    model = _load_model(model_path)
    with wave.open(str(wav_path), "rb") as wf:
        rec = KaldiRecognizer(model, wf.getframerate())
        rec.SetWords(False)
        chunks: list[str] = []
        while True:
            data = wf.readframes(4000)
            if not data:
                break
            if rec.AcceptWaveform(data):
                chunks.append(json.loads(rec.Result()).get("text", ""))
        chunks.append(json.loads(rec.FinalResult()).get("text", ""))
    return " ".join(c for c in chunks if c).strip()


def _normalise(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def digits_from_text(text: str) -> str:
    out = []
    for tok in _normalise(text):
        if tok in _DIGIT_WORDS:
            out.append(_DIGIT_WORDS[tok])
        elif tok.isdigit():
            out.append(tok)
    return "".join(out)


def lcs_ratio(expected: list[str], got: list[str]) -> float:
    if not expected:
        return 0.0
    prev = [0] * (len(got) + 1)
    for e in expected:
        cur = [0]
        for j, g in enumerate(got, start=1):
            cur.append(prev[j - 1] + 1 if e == g else max(prev[j], cur[j - 1]))
        prev = cur
    return prev[-1] / len(expected)


def run(wav_path: Path, mode: str, content: str, model_path: str) -> dict:
    text = transcribe(wav_path, model_path)
    if mode == "digits":
        got = digits_from_text(text)
        expected = re.sub(r"\D", "", content)
        exact = got == expected
        # Partial credit: the longest common subsequence over digit characters.
        score = 1.0 if exact else lcs_ratio(list(expected), list(got))
        return {
            "name": "challenge_response",
            "passed": exact,
            "score": round(score, 4),
            "transcript": text,
            "expected": expected,
            "recognised": got,
            "mode": mode,
        }
    expected_tokens = _normalise(content)
    got_tokens = _normalise(text)
    ratio = lcs_ratio(expected_tokens, got_tokens)
    passed = ratio >= 0.45 and len(expected_tokens) >= 3
    return {
        "name": "challenge_response",
        "passed": passed,
        "score": round(ratio, 4),
        "transcript": text,
        "expected": content,
        "mode": mode,
    }
