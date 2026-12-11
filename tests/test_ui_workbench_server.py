"""Tests for localhost WorkbenchServer auth, CORS, REST endpoints, SSE, and audio slicing."""

from __future__ import annotations

import json
import sqlite3
import struct
import urllib.error
import urllib.request
import wave
from pathlib import Path

from asr_input.ui.events import UIActions, UIEventBus
from asr_input.ui.history_repo import UIHistoryRepository
from asr_input.ui.workbench_server import WorkbenchServer


def _seed_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "history.sqlite3"
    wav_path = tmp_path / "audio" / "j1.wav"
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(struct.pack("<" + "h" * 8000, *(i % 300 for i in range(8000))))

    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE schema_meta (version INTEGER NOT NULL);
            INSERT INTO schema_meta(version) VALUES (2);
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY, created_at TEXT NOT NULL, completed_at TEXT,
                state TEXT NOT NULL, sample_rate INTEGER NOT NULL,
                received_frames INTEGER NOT NULL, audio_path TEXT,
                text TEXT, error TEXT, metadata_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE segments (
                job_id TEXT NOT NULL, segment_index INTEGER NOT NULL,
                start_sample INTEGER, end_sample INTEGER, audio_sec REAL,
                transcribe_sec REAL, raw_text TEXT, processed_text TEXT,
                fallback INTEGER NOT NULL DEFAULT 0,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                PRIMARY KEY(job_id, segment_index)
            );
            CREATE TABLE corpus_labels (
                job_id TEXT NOT NULL, segment_index INTEGER NOT NULL DEFAULT -1,
                label TEXT NOT NULL, source TEXT NOT NULL,
                reason TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
                PRIMARY KEY(job_id, segment_index, label)
            );
            CREATE TABLE asr_attempts (
                job_id TEXT NOT NULL, segment_index INTEGER NOT NULL,
                attempt_index INTEGER NOT NULL, kind TEXT NOT NULL,
                audio_sec REAL, transcribe_sec REAL, raw_text TEXT,
                processed_text TEXT, adopted INTEGER NOT NULL DEFAULT 0,
                settings_json TEXT NOT NULL DEFAULT '{}',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                PRIMARY KEY(job_id, segment_index, attempt_index)
            );
            CREATE TABLE corrections (
                id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT,
                original_text TEXT NOT NULL, replacement_text TEXT NOT NULL,
                context_text TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'candidate',
                source TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE app_settings (
                key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "INSERT INTO jobs VALUES ('j1', '2026-12-05T01:00:00+00:00', "
            "'2026-12-05T01:00:02+00:00', 'completed', 16000, 8000, ?, "
            "'測試代辦清單', NULL, '{}')",
            (str(wav_path),),
        )
        conn.execute(
            "INSERT INTO segments VALUES ('j1', 0, 0, 4000, 0.25, 0.1, "
            "'測試代辦清單', '測試代辦清單', 0, '{}')"
        )
    return db_path


def _request(url: str, *, method: str = "GET", headers: dict | None = None, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status, dict(resp.headers), resp.read()


def test_workbench_server_auth_origin_and_full_api_lifecycle(tmp_path):
    db_path = _seed_db(tmp_path)
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text("processing:\n  opencc_config: s2t\n", encoding="utf-8")
    dict_path = tmp_path / "tw_dict.yaml"
    dict_path.write_text('"平臺": "平台"\n', encoding="utf-8")

    bus = UIEventBus()
    copied = []
    reloaded = []
    actions = UIActions(
        copy_text=lambda text: copied.append(text) or {"ok": True},
        reload_runtime_settings=lambda: reloaded.append(True) or {"ok": True},
    )
    server = WorkbenchServer(
        bus=bus,
        actions=actions,
        repo=UIHistoryRepository(db_path),
        config_path=cfg_path,
        tw_dict_path=dict_path,
        port=0,
    )
    server.start()
    try:
        hdrs = {"X-ASR-Token": server.token}

        # 1. Unauthorized requests must return 401
        try:
            _request(f"{server.base_url}/api/stats")
            raise AssertionError("Expected 401")
        except urllib.error.HTTPError as exc:
            assert exc.code == 401

        # 2. Cross-origin POST must return 403
        try:
            _request(
                f"{server.base_url}/api/action",
                method="POST",
                headers={**hdrs, "Origin": "https://evil.example"},
                body={"action": "toggle_recording"},
            )
            raise AssertionError("Expected 403")
        except urllib.error.HTTPError as exc:
            assert exc.code == 403

        # 3. Authenticated HTML entry sets cookie and embeds token
        status, resp_hdrs, raw_html = _request(server.auth_url)
        assert status == 200
        assert "SameSite=Strict" in resp_hdrs.get("Set-Cookie", "")
        assert server.token in raw_html.decode("utf-8")

        # 4. Stats, Jobs, Detail, Audio clip, Edit -> Promote to tw_dict
        _, _, stats_raw = _request(f"{server.base_url}/api/stats", headers=hdrs)
        assert json.loads(stats_raw)["total_jobs"] == 1

        _, _, clip_bytes = _request(
            f"{server.base_url}/api/audio/clip?job_id=j1&segment_index=0",
            headers=hdrs,
        )
        assert clip_bytes.startswith(b"RIFF")

        _request(
            f"{server.base_url}/api/jobs/j1/edit",
            method="POST",
            headers=hdrs,
            body={"final_text": "測試待辦清單", "copy": True},
        )
        assert copied == ["測試待辦清單"]

        _, _, corr_raw = _request(f"{server.base_url}/api/corrections", headers=hdrs)
        corr_data = json.loads(corr_raw)
        assert len(corr_data["groups"]) == 1
        ids = corr_data["groups"][0]["ids"]

        _, _, prev_raw = _request(
            f"{server.base_url}/api/corrections/preview-rule",
            method="POST",
            headers=hdrs,
            body={"source": "代辦", "target": "待辦"},
        )
        assert json.loads(prev_raw)["match_count"] == 0  # already edited to 待辦

        _request(
            f"{server.base_url}/api/corrections/promote",
            method="POST",
            headers=hdrs,
            body={"source": "代辦", "target": "待辦", "ids": ids},
        )
        assert "代辦" in dict_path.read_text(encoding="utf-8")
        assert reloaded == [True]

        # 5. Post-processing lab preview & Settings update + Architecture
        _, _, lab_raw = _request(
            f"{server.base_url}/api/postprocess/preview",
            method="POST",
            headers=hdrs,
            body={"raw": "测试代辦", "options": {"fix_misrecognitions": True}},
        )
        assert json.loads(lab_raw)["final"] == "測試待辦"

        _request(
            f"{server.base_url}/api/settings",
            method="POST",
            headers=hdrs,
            body={"updates": {"ui.overlay.opacity": 0.88}},
        )
        assert len(reloaded) == 2

        _, _, arch_raw = _request(f"{server.base_url}/api/architecture", headers=hdrs)
        assert len(json.loads(arch_raw)["stages"]) == 6

        # 6. SSE stream pushes initial state snapshot
        req = urllib.request.Request(f"{server.base_url}/api/events", headers=hdrs)
        with urllib.request.urlopen(req, timeout=5) as sse_resp:
            line = sse_resp.readline().decode("utf-8")
            assert line.startswith("data: ")
    finally:
        server.stop()


def test_rejected_post_with_body_still_gets_its_status(tmp_path):
    """A 401/403 must reach the client even when the request carried a body.

    The server used to answer without reading the body; closing a socket with unread bytes
    makes Windows reset the connection, so the client saw a connection error instead of the
    status (about two runs in ten of the lifecycle test, roadmap D 2026-12-07). A large body
    makes the reset likely: before the fix this test failed 1 run in 3 (2026-12-09).
    """
    server = WorkbenchServer(
        bus=UIEventBus(),
        actions=UIActions(),
        repo=UIHistoryRepository(_seed_db(tmp_path)),
        config_path=tmp_path / "config.yaml",
        tw_dict_path=tmp_path / "tw_dict.yaml",
        port=0,
    )
    server.start()
    try:
        body = {"action": "toggle_recording", "pad": "x" * 512 * 1024}
        cases = [
            ({"X-ASR-Token": server.token, "Origin": "https://evil.example"}, 403),
            ({}, 401),
        ]
        for headers, code in cases:
            for _ in range(5):
                try:
                    _request(
                        f"{server.base_url}/api/action", method="POST", headers=headers, body=body
                    )
                    raise AssertionError(f"Expected {code}")
                except urllib.error.HTTPError as exc:
                    assert exc.code == code
    finally:
        server.stop()


def test_index_page_injects_the_token_as_valid_script(tmp_path):
    server = WorkbenchServer(repo=UIHistoryRepository(_seed_db(tmp_path)), port=0)
    server.start()
    try:
        _status, _headers, body = _request(f"{server.base_url}/?token={server.token}")
        html = body.decode("utf-8")
        assert f"window.__ASR_TOKEN__ = {json.dumps(server.token)};" in html
    finally:
        server.stop()
