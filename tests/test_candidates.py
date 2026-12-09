"""Candidate words from the beam's other hypotheses (B9)."""

from types import SimpleNamespace

from asr_input.asr.whisper_fw import _NBestModel, alternatives_from_calls
from asr_input.processing.candidates import build_candidates, locate


def test_spans_skip_space_and_punctuation_only_differences():
    best = "我們今天去中山站，好嗎？"
    alts = ["我們今天去中山站 好嗎？", "我們今天去宗山站，好嗎？", "我們今天去忠山站，好嗎。"]
    spans = build_candidates(best, alts)
    assert spans == [{"start": 5, "end": 6, "text": "中", "options": ["宗", "忠"]}]


def test_insertion_widens_to_previous_char_and_deletion_is_empty_option():
    spans = build_candidates("謝謝大家", ["謝謝你大家"])
    assert spans == [{"start": 1, "end": 2, "text": "謝", "options": ["謝你"]}]
    spans = build_candidates("詞表 詞表 詞表", [""] + ["詞表"])
    assert spans and spans[0]["options"] == [""]


def test_overlapping_spans_keep_the_higher_ranked_alternative():
    spans = build_candidates("這是他的書", ["這是它的書", "這事他的書", "這是她的樹"])
    starts = [(s["start"], s["end"]) for s in spans]
    assert (2, 3) in starts
    assert spans[[s["start"] for s in spans].index(2)]["options"][:2] == ["它", "她"]


def test_locate_maps_segments_into_joined_text_and_rejects_changed_spots():
    segs = ["今天天氣很好，", "我們去中山站……"]
    spans = [[], [{"start": 3, "end": 4, "text": "中", "options": ["宗"]}]]
    joined = "今天天氣很好，我們去中山站。"  # D32-style tail rewrite
    out = locate(joined, segs, spans)
    assert out == [{"start": 10, "end": 11, "text": "中", "options": ["宗"]}]
    assert locate("今天天氣很好，我們去忠山站。", segs, spans) == []


def test_alternatives_from_calls_swaps_window_text_and_skips_fallback():
    def text_of(seq):
        return "".join(seq)

    calls = [{"beam": True, "seqs": [list("中山站"), list("宗山站"), list("中山站")]}]
    assert alternatives_from_calls(calls, "去中山站吧", text_of, 4) == ["去宗山站吧"]
    calls.append({"beam": False, "seqs": [list("x")]})
    assert alternatives_from_calls(calls, "去中山站吧", text_of, 4) == []


def test_nbest_model_asks_beam_calls_for_more_and_leaves_sampling_alone():
    seen = []

    class Inner:
        is_multilingual = True

        def generate(self, features, prompts, **kw):
            seen.append(kw)
            return [SimpleNamespace(sequences_ids=[[1, 2], [1, 3]])]

    m = _NBestModel(Inner(), 5)
    assert m.is_multilingual
    m.generate(None, [[0]], beam_size=5, patience=1)
    m.generate(None, [[0]], beam_size=1, num_hypotheses=5, sampling_temperature=0.4)
    assert seen[0]["num_hypotheses"] == 5
    assert seen[1]["num_hypotheses"] == 5 and seen[1]["beam_size"] == 1
    assert [c["beam"] for c in m.calls] == [True, False]


def test_classify_picks_counts_kept_picked_other_and_misses():
    from asr_input.processing.candidates import classify_picks

    original = "明天整理詞表跟代辦清單然後推主分支"
    spans = [
        {"start": 4, "end": 6, "text": "詞表", "options": ["詞彙"]},
        {"start": 7, "end": 9, "text": "代辦", "options": ["待辦"]},
        {"start": 14, "end": 17, "text": "主分支", "options": ["煮分支"]},
    ]
    final = "明天整理詞表跟待辦清單然後推到主幹"
    r = classify_picks(original, final, spans)
    assert r == {"kept": 1, "picked": 1, "other": 1, "edits_elsewhere": 0}
    # an untouched span and an edit nowhere near any span
    r = classify_picks("今天天氣很好詞表", "今天天氣不錯詞表", [spans[0] | {"start": 6, "end": 8}])
    assert r == {"kept": 1, "picked": 0, "other": 0, "edits_elsewhere": 1}
    # deleting the span when one option is empty counts as picked
    r = classify_picks("好的嗯然後", "好的然後", [{"start": 2, "end": 3, "text": "嗯", "options": [""]}])
    assert r["picked"] == 1
