"""Tests for UIEventBus, UIStateSnapshot, and UIActions."""

from __future__ import annotations

from asr_input.ui.events import LEVEL_BAR_COUNT, LevelMeter, UIActions, UIEventBus


def test_level_meter_reads_decibels_above_tracked_noise_floor():
    meter = LevelMeter()
    assert meter.level(0.0) == 0.0
    assert meter.level(-0.1) == 0.0
    # Steady room noise settles as the floor and reads as silence.
    for _ in range(20):
        assert meter.level(0.0075) == 0.0
    # Speech ~7 dB above the floor is partway up; ~20 dB above is full scale.
    assert 0.2 < meter.level(0.0165) < 0.7
    assert meter.level(0.08) == 1.0
    # A quieter block pulls the floor down at once.
    meter.level(0.002)
    assert meter.floor_db is not None and meter.floor_db < -50
    # The floor never sinks below the configured minimum (muted-but-not-zero device).
    meter.level(1e-6)
    assert meter.floor_db == -60.0


def test_event_bus_level_ring_buffer_and_subscriber_filtering():
    bus = UIEventBus()
    all_snaps = []
    state_only_snaps = []

    unsub_all = bus.subscribe(all_snaps.append, include_levels=True, emit_initial=True)
    unsub_state = bus.subscribe(state_only_snaps.append, include_levels=False, emit_initial=False)

    assert len(all_snaps) == 1
    assert state_only_snaps == []

    bus.begin_session()
    bus.push_level(0.005, vad_speaking=True, capture_elapsed_sec=1.2)
    bus.push_level(0.05, vad_speaking=True, capture_elapsed_sec=1.4)

    assert len(all_snaps) == 4
    assert len(state_only_snaps) == 1
    latest = bus.snapshot
    assert len(latest.level_bars) == LEVEL_BAR_COUNT
    assert latest.level_bars[-1] == 1.0
    assert latest.vad_speaking is True
    assert latest.capture_elapsed_sec == 1.4

    unsub_all()
    unsub_state()
    bus.update(phase="idle", recording=False)
    assert len(all_snaps) == 4


def test_event_bus_isolates_failing_subscriber():
    bus = UIEventBus()
    seen = []

    def broken(_snap):
        raise RuntimeError("boom")

    bus.subscribe(broken)
    bus.subscribe(lambda s: seen.append(s.phase))

    bus.update(phase="recording", recording=True)

    assert seen == ["recording"]


def test_event_bus_tracks_live_segments_rejections_and_preview():
    bus = UIEventBus()
    bus.begin_session()

    bus.record_segment_event(
        {
            "kind": "segment",
            "index": 1,
            "text": "測試第一句，",
            "accumulated": "測試第一句，",
            "audio_sec": 1.8,
            "transcribe_sec": 0.3,
        }
    )
    bus.record_segment_event(
        {
            "kind": "rejected",
            "index": 1,
            "text": "",
            "accumulated": "測試第一句，",
            "audio_sec": 0.4,
            "transcribe_sec": 2.1,
            "rejected": True,
            "rejected_reason": "short_segment_hallucination",
        }
    )

    assert bus.snapshot.transcribed_segment_count == 1
    assert bus.snapshot.rejected_segment_count == 1
    assert bus.snapshot.accumulated_text == "測試第一句，"

    bus.set_pending_preview({"job_id": "job1", "text": "測試第一句，請確認。"})
    assert bus.snapshot.phase == "preview"
    assert bus.snapshot.pending_preview["job_id"] == "job1"

    bus.finish_result({"job_id": "job1", "text": "測試第一句，已複製。"}, phase="copied")
    assert bus.snapshot.pending_preview is None
    assert bus.snapshot.last_result["text"] == "測試第一句，已複製。"
    assert bus.snapshot.to_dict()["seq"] == bus.snapshot.seq
    assert len(bus.recent_events()) >= 4


def test_ui_actions_dispatch_handles_missing_and_present_handlers():
    actions = UIActions(copy_text=lambda text: {"ok": True, "len": len(text)})

    assert actions.dispatch("copy_text", "你好") == {"ok": True, "len": 2}
    missing = actions.dispatch("cancel_recording")
    assert missing["ok"] is False
    assert missing["reason"] == "unavailable"
