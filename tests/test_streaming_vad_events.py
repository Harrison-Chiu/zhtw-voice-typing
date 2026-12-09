import numpy as np
import pytest

from asr_input.audio.streaming_vad import StreamingVAD


class ProbabilityModel:
    def __init__(self, probabilities):
        self.probabilities = iter(probabilities)

    def __call__(self, tensor, sample_rate):
        return np.array(next(self.probabilities), dtype=np.float32)

    def reset_states(self):
        pass


def make_vad(probabilities, *, min_speech_ms=1, min_energy=0.005):
    segments = []
    events = []
    vad = StreamingVAD(
        on_speech_segment=lambda audio, probs: segments.append((audio, probs)),
        on_decision_event=events.append,
        sample_rate=16000,
        min_speech_ms=min_speech_ms,
        silence_trigger_ms=32,
        silence_min_ms=32,
        speech_pad_ms=0,
        min_energy=min_energy,
    )
    vad.load(ProbabilityModel(probabilities))
    return vad, segments, events


def test_emit_event_has_exact_offsets_and_probability_summary():
    vad, segments, events = make_vad([0.9, 0.1])

    vad.feed(np.concatenate([np.ones(512, dtype=np.float32), np.zeros(512)]))

    assert len(segments) == 1
    event = events[0]
    assert (event.kind, event.start_sample, event.end_sample) == ("emit", 0, 512)
    assert event.reason == "靜音"
    assert event.probability_count == 1
    assert event.probability_mean == pytest.approx(0.9)


def test_low_energy_and_short_segments_are_visible_discards():
    low_vad, _, low_events = make_vad([0.9, 0.1])
    low_vad.feed(np.zeros(1024, dtype=np.float32))

    short_vad, _, short_events = make_vad([0.9, 0.1], min_speech_ms=100)
    short_vad.feed(
        np.concatenate([np.ones(512, dtype=np.float32), np.zeros(512, dtype=np.float32)])
    )

    assert low_events[0].kind == "discard"
    assert low_events[0].reason == "low_energy"
    assert short_events[0].kind == "discard"
    assert short_events[0].reason == "too_short"


def test_subwindow_tail_is_logged_instead_of_disappearing():
    vad, _, events = make_vad([])

    vad.feed(np.ones(100, dtype=np.float32))
    vad.flush()

    assert len(events) == 1
    assert events[0].reason == "unprocessed_tail_below_silero_window"
    assert (events[0].start_sample, events[0].end_sample) == (0, 100)


def make_hold_vad(probabilities):
    segments = []
    events = []
    vad = StreamingVAD(
        on_speech_segment=lambda audio, probs: segments.append((audio, probs)),
        on_decision_event=events.append,
        sample_rate=16000,
        min_speech_ms=1,
        silence_trigger_ms=32,
        silence_min_ms=32,
        speech_pad_ms=0,
        min_segment_sec=0.1,  # 1600 samples, a bit over 3 windows
        hold_max_gap_ms=100,
    )
    vad.load(ProbabilityModel(probabilities))
    return vad, segments, events


def feed_windows(vad, probabilities):
    vad.feed(
        np.concatenate(
            [np.full(512, 1.0 if p >= 0.5 else 0.0, dtype=np.float32) for p in probabilities]
        )
    )


def test_short_segment_is_held_and_merged_with_next_speech():
    probs = [0.9, 0.1, 0.9, 0.9, 0.9, 0.9, 0.1]
    vad, segments, events = make_hold_vad(probs)
    feed_windows(vad, probs)

    assert len(segments) == 1
    assert (
        len(segments[0][0]) == 6 * 512
    )  # short part + pause + next speech, trailing silence trimmed
    assert [e.kind for e in events] == ["hold", "emit"]
    assert (events[0].start_sample, events[0].end_sample) == (0, 512)


def test_short_segment_is_emitted_alone_after_long_pause():
    probs = [0.9] + [0.1] * 5
    vad, segments, events = make_hold_vad(probs)
    feed_windows(vad, probs)

    assert len(segments) == 1
    assert len(segments[0][0]) == 512
    assert [e.kind for e in events] == ["hold", "emit"]


def test_segment_at_lower_bound_is_not_held():
    probs = [0.9] * 4 + [0.1]
    vad, segments, events = make_hold_vad(probs)
    feed_windows(vad, probs)

    assert len(segments) == 1
    assert [e.kind for e in events] == ["emit"]


def make_cap_vad(probabilities, max_total_sec):
    segments = []
    events = []
    vad = StreamingVAD(
        on_speech_segment=lambda audio, probs: segments.append((audio, probs)),
        on_decision_event=events.append,
        sample_rate=16000,
        min_speech_ms=1,
        silence_trigger_ms=1000,  # pauses below 1 s never cut
        silence_min_ms=1000,
        speech_pad_ms=0,
        max_segment_sec=1.0,  # speech-only cap: 1 s of speech
        max_total_sec=max_total_sec,
    )
    vad.load(ProbabilityModel(probabilities))
    return vad, segments, events


def test_total_cap_counts_pauses_that_the_speech_cap_ignores():
    # 0.32 s speech + 0.32 s pause, repeated: 1 s of speech takes ~2 s of audio
    pattern = ([0.9] * 10 + [0.1] * 10) * 6
    vad, segments, events = make_cap_vad(pattern, 0.0)
    feed_windows(vad, pattern)
    no_cap_len = len(segments[0][0]) / 16000
    assert no_cap_len > 1.5  # speech cap alone lets pauses push the segment well past 1 s

    vad, segments, events = make_cap_vad(pattern, 1.2)
    feed_windows(vad, pattern)
    assert segments, "total cap should emit"
    first = len(segments[0][0]) / 16000
    assert first <= 1.2 + 512 / 16000
    assert events[0].reason == "上限"


def test_total_cap_off_by_default():
    vad = StreamingVAD(on_speech_segment=lambda a, p: None, sample_rate=16000)
    assert vad._max_total_samples == 0


def test_pause_progress_rises_toward_the_cut_and_resets_on_speech():
    vad, segments, _ = make_cap_vad([0.9] * 10 + [0.1] * 15 + [0.9] * 2, 0.0)
    assert vad.pause_progress == 0.0
    feed_windows(vad, [0.9] * 10)
    assert vad.pause_progress == 0.0  # speaking
    feed_windows(vad, [0.1] * 15)  # 15 x 32 ms = 0.48 s of a 1.0 s trigger
    assert vad.pause_progress == pytest.approx(0.48, abs=0.01)
    assert not segments
    feed_windows(vad, [0.9] * 2)
    assert vad.pause_progress == 0.0


def test_pause_progress_uses_the_merge_gap_while_a_short_segment_is_held():
    probs = [0.9] * 10 + [0.1] * 47
    segments = []
    vad = StreamingVAD(
        on_speech_segment=lambda audio, p: segments.append(audio),
        sample_rate=16000,
        min_speech_ms=1,
        silence_trigger_ms=500,
        silence_min_ms=500,
        speech_pad_ms=0,
        min_energy=0.0,
        min_segment_sec=1.5,  # 0.32 s of speech is too short to cut: it waits up to 3 s
        hold_max_gap_ms=3000,
    )
    vad.load(ProbabilityModel(probs))
    feed_windows(vad, probs)  # 47 x 32 ms = 1.5 s of pause, past the 0.5 s trigger
    assert not segments
    assert vad.pause_progress == pytest.approx(0.5, abs=0.01)


def test_total_cap_cuts_at_the_quietest_recent_window_and_carries_the_rest():
    # speech with one short dip, then speech that runs into the 2 s total cap
    pattern = [0.9] * 40 + [0.1] * 3 + [0.9] * 40
    segments = []
    events = []
    vad = StreamingVAD(
        on_speech_segment=lambda audio, probs: segments.append((audio, probs)),
        on_decision_event=events.append,
        sample_rate=16000,
        min_speech_ms=1,
        silence_trigger_ms=1000,
        silence_min_ms=1000,
        speech_pad_ms=0,
        max_segment_sec=30.0,
        max_total_sec=2.0,  # 62.5 windows
        cap_search_sec=1.0,  # look back 31 windows: the dip at 40-42 is inside
    )
    vad.load(ProbabilityModel(pattern))
    feed_windows(vad, pattern)
    assert len(segments) == 1
    audio, probs = segments[0]
    assert probs[-1] < 0.5  # ends in the dip, not mid-speech
    assert len(audio) <= 43 * 512
    assert vad.in_speech  # the rest is carried into the next segment
    emit = [e for e in events if e.kind == "emit"][0]
    assert emit.end_sample - emit.start_sample == len(audio)
