"""Audio-aware judge for transcription quality, sent to an OpenRouter chat model.

The judge hears the segment audio and reads up to three anonymised candidate
transcripts. It returns a reference transcript plus a verdict and error types per
candidate. Candidates are shuffled and lettered so the judge cannot tell which one
is production; the letter→source mapping is kept by the caller.

Only pure helpers live here (request building, reply parsing). Network calls,
segment selection and file output are in `scripts/api_judge.py`.
"""

from __future__ import annotations

import base64
import json
import random
import re
from typing import Any

import numpy as np

from asr_input.asr.openrouter import encode_wav

LETTERS = "ABC"
VERDICTS = ("可用", "有錯", "無法判斷")
ERROR_TYPES = ("同音字", "漏字", "多字", "幻覺", "重複", "截斷", "英文", "其他")

SYSTEM_PROMPT = f"""你是中文語音辨識的評審。說話者用台灣華語，常夾雜英文技術詞。
你會聽到一段音訊，並看到幾個候選逐字稿（A、B、C，順序隨機，任何一個都可能是錯的）。

請以音訊為準：
1. reference：寫出音訊實際說的內容。繁體中文、台灣用字、全形標點；英文詞照原樣保留。
   「呃」「嗯」這類贅詞可以省略。音訊裡有多人說話時，只寫主要說話者（最靠近麥克風的人），
   並把 multiple_speakers 設為 true。
2. 對每個候選給 verdict：
   - 可用：意思和音訊一致。標點、全半形、贅詞的差異不算錯
   - 有錯：有字詞錯誤，讀者會誤解或需要手動修改
   - 無法判斷：音訊聽不清楚，無法確定
3. 有錯時列出 errors，從這些類型選：{"、".join(ERROR_TYPES)}。
   幻覺指音訊裡沒說、卻出現在逐字稿的內容（包括靜音時冒出的字句）。
4. note：一句話說明，20 字以內。
5. audio：音訊狀態，選「清楚」「不清楚」「無語音」之一。

只回傳 JSON，格式：
{{"reference": "...", "audio": "清楚", "multiple_speakers": false,
 "candidates": {{"A": {{"verdict": "可用", "errors": [], "note": "..."}}, ...}}}}"""


def assign_letters(sources: list[str], rng: random.Random) -> dict[str, str]:
    """Shuffle source names onto letters A, B, C… (letter → source)."""
    order = sources[:]
    rng.shuffle(order)
    return dict(zip(LETTERS, order, strict=False))


def build_request(
    model: str,
    audio: np.ndarray,
    sample_rate: int,
    texts_by_letter: dict[str, str],
    *,
    zdr: bool = True,
) -> dict[str, Any]:
    """Build an OpenRouter chat-completions body with the audio attached."""
    lines = [f"{letter}：{text.strip() or '（空白）'}" for letter, text in texts_by_letter.items()]
    audio_b64 = base64.b64encode(encode_wav(audio, sample_rate)).decode("ascii")
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "候選逐字稿：\n" + "\n".join(lines)},
                    {"type": "input_audio", "input_audio": {"data": audio_b64, "format": "wav"}},
                ],
            },
        ],
        "provider": {"zdr": zdr, "data_collection": "deny"},
        "response_format": {"type": "json_object"},
        "temperature": 0,
        "usage": {"include": True},
    }


def parse_reply(content: str, letters: list[str]) -> dict[str, Any]:
    """Parse and normalise the judge's JSON reply.

    Raises ValueError when no JSON object can be found. Unknown verdicts become
    無法判斷 and unknown error types become 其他, so one sloppy field does not
    discard the whole answer; `problems` records what was coerced.
    """
    match = re.search(r"\{.*\}", content, re.DOTALL)
    if not match:
        raise ValueError("no JSON object in reply")
    data = json.loads(match.group(0))

    problems: list[str] = []
    raw_candidates = data.get("candidates") or {}
    candidates = {}
    for letter in letters:
        c = raw_candidates.get(letter)
        if not isinstance(c, dict):
            problems.append(f"{letter}: missing")
            candidates[letter] = {"verdict": "無法判斷", "errors": [], "note": ""}
            continue
        verdict = c.get("verdict")
        if verdict not in VERDICTS:
            problems.append(f"{letter}: verdict {verdict!r}")
            verdict = "無法判斷"
        errors = []
        for e in c.get("errors") or []:
            if e in ERROR_TYPES:
                errors.append(e)
            else:
                problems.append(f"{letter}: error type {e!r}")
                errors.append("其他")
        candidates[letter] = {"verdict": verdict, "errors": errors, "note": str(c.get("note", ""))}

    return {
        "reference": str(data.get("reference", "")),
        "audio": str(data.get("audio", "")),
        "multiple_speakers": bool(data.get("multiple_speakers", False)),
        "candidates": candidates,
        "problems": problems,
    }


def unmask(parsed: dict[str, Any], letters_to_sources: dict[str, str]) -> dict[str, dict]:
    """Map the judge's per-letter verdicts back to source names."""
    return {src: parsed["candidates"][letter] for letter, src in letters_to_sources.items()}
