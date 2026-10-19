import base64
import io
import json
import random
import wave

import numpy as np
import pytest

from asr_input.eval.api_judge import assign_letters, build_request, parse_reply, unmask


def test_request_carries_audio_and_zdr():
    body = build_request("m/x", np.zeros(160, dtype=np.float32), 16000, {"A": "你好", "B": ""})

    assert body["provider"] == {"zdr": True, "data_collection": "deny"}
    text, audio = body["messages"][1]["content"]
    assert "A：你好" in text["text"]
    assert "B：（空白）" in text["text"]
    with wave.open(io.BytesIO(base64.b64decode(audio["input_audio"]["data"]))) as wav:
        assert wav.getnframes() == 160


def test_parse_reply_coerces_unknown_values():
    reply = (
        "```json\n"
        + json.dumps(
            {
                "reference": "提案",
                "candidates": {
                    "A": {"verdict": "有錯", "errors": ["同音字", "怪類型"], "note": "題案"},
                    "B": {"verdict": "差不多"},
                },
            },
            ensure_ascii=False,
        )
        + "\n```"
    )

    parsed = parse_reply(reply, ["A", "B", "C"])

    assert parsed["reference"] == "提案"
    assert parsed["candidates"]["A"]["errors"] == ["同音字", "其他"]
    assert parsed["candidates"]["B"]["verdict"] == "無法判斷"
    assert parsed["candidates"]["C"]["verdict"] == "無法判斷"
    assert len(parsed["problems"]) == 3


def test_parse_reply_without_json_raises():
    with pytest.raises(ValueError):
        parse_reply("sorry", ["A"])


def test_unmask_maps_letters_back_to_sources():
    perm = assign_letters(["production", "qwen"], random.Random(1))
    parsed = parse_reply(
        json.dumps({"candidates": {L: {"verdict": "可用"} for L in perm}}), list(perm)
    )

    assert set(unmask(parsed, perm)) == {"production", "qwen"}
