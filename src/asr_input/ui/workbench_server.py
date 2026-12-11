"""Localhost HTTP + SSE server powering the ASR Input Workbench SPA."""

from __future__ import annotations

import json
import queue
import re
import secrets
import threading
import time
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from asr_input.processing.pipeline import fix_misrecognitions_enabled
from asr_input.ui.config_editor import read_settings_view, update_config_yaml
from asr_input.ui.corrections import add_tw_dict_rule, load_tw_dict, remove_tw_dict_rule
from asr_input.ui.events import UIActions, UIEventBus
from asr_input.ui.history_repo import UIHistoryRepository
from asr_input.ui.postprocess_lab import run_postprocess_trace

STATIC_DIR = Path(__file__).resolve().parent / "static"
COOKIE_NAME = "asr_workbench_token"
_LOCAL_ORIGIN_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
_MAX_BODY = 2 * 1024 * 1024


class _WorkbenchThreadingServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address, RequestHandlerClass, app_ctx: WorkbenchServer) -> None:
        self.app_ctx = app_ctx
        super().__init__(server_address, RequestHandlerClass)


class WorkbenchServer:
    """Secure localhost-only HTTP + SSE server for History, Corrections, Settings, and Live HUD."""

    def __init__(
        self,
        *,
        bus: UIEventBus | None = None,
        actions: UIActions | None = None,
        repo: UIHistoryRepository | None = None,
        config_path: Path | None = None,
        tw_dict_path: Path | None = None,
        host: str = "127.0.0.1",
        port: int = 0,
        token: str | None = None,
    ) -> None:
        if host not in {"127.0.0.1", "localhost"}:
            raise ValueError("WorkbenchServer must bind to localhost/127.0.0.1 only")
        from asr_input.config import DEFAULT_CONFIG_PATH, PROJECT_ROOT
        from asr_input.paths import logs_dir

        self.bus = bus or UIEventBus()
        self.actions = actions or UIActions()
        self.repo = repo or UIHistoryRepository(logs_dir() / "history.sqlite3")
        self.config_path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
        self.tw_dict_path = (
            Path(tw_dict_path) if tw_dict_path else (PROJECT_ROOT / "data" / "tw_dict.yaml")
        )
        self.host = host
        self.requested_port = int(port)
        self.token = token or secrets.token_urlsafe(24)

        self._httpd: _WorkbenchThreadingServer | None = None
        self._thread: threading.Thread | None = None
        self._sse_stop = threading.Event()

    @property
    def is_running(self) -> bool:
        return self._httpd is not None and self._thread is not None and self._thread.is_alive()

    @property
    def port(self) -> int:
        if self._httpd is None:
            return self.requested_port
        return int(self._httpd.server_address[1])

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def auth_url(self) -> str:
        return f"{self.base_url}/?token={self.token}"

    def start(self) -> str:
        if self.is_running:
            return self.auth_url
        self._sse_stop.clear()
        self._httpd = _WorkbenchThreadingServer(
            (self.host, self.requested_port),
            _WorkbenchRequestHandler,
            self,
        )
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            name="asr-workbench-http",
            daemon=True,
        )
        self._thread.start()
        return self.auth_url

    def stop(self, *, timeout: float = 3.0) -> None:
        self._sse_stop.set()
        httpd, self._httpd = self._httpd, None
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

    def build_architecture_payload(self) -> dict[str, Any]:
        settings = read_settings_view(self.config_path)
        raw = settings.get("raw_config") or {}
        asr = raw.get("asr") or {}
        vad = raw.get("vad") or {}
        streaming = raw.get("streaming") or {}
        proc = raw.get("processing") or {}
        logging_cfg = raw.get("logging") or {}
        return {
            "stages": [
                {
                    "id": "capture",
                    "name": "麥克風擷取與監看",
                    "module": "recording.py",
                    "decision": "D23",
                    "summary": "PortAudio callback 持續計數與無資料流／靜音警示，不依賴特定硬體寫死。",
                    "active_params": {
                        "sample_rate": (raw.get("audio") or {}).get("sample_rate", 16000),
                        "no_data_warning_sec": (raw.get("microphone") or {}).get(
                            "no_data_warning_sec", 1.0
                        ),
                        "no_data_error_sec": (raw.get("microphone") or {}).get(
                            "no_data_error_sec", 3.0
                        ),
                    },
                },
                {
                    "id": "vad",
                    "name": "ONNX Silero VAD 串流切段",
                    "module": "audio/streaming_vad.py",
                    "decision": "D13 / D31",
                    "summary": "純 ONNX 推論不載入 PyTorch（啟動 ~0.4s）；短於下限併入下一段。",
                    "active_params": {
                        "backend": vad.get("backend", "onnx"),
                        "threshold": vad.get("threshold", 0.5),
                        "min_segment_sec": streaming.get("min_segment_sec", 1.5),
                        "hold_max_gap_ms": streaming.get("hold_max_gap_ms", 3000),
                    },
                },
                {
                    "id": "asr",
                    "name": "本地 ASR 引擎辨識",
                    "module": "asr/whisper_fw.py",
                    "decision": "D1 / D4 / D8 / D22",
                    "summary": "faster-whisper sequential 搭配短句繁中 initial_prompt 與保留 fallback 階梯。",
                    "active_params": {
                        "engine": asr.get("engine", "whisper"),
                        "model_id": asr.get("model_id", "large-v3-turbo"),
                        "device": asr.get("device", "cuda"),
                        "compute_type": asr.get("compute_type", "float16"),
                    },
                },
                {
                    "id": "hallucination",
                    "name": "幻覺防護與多層挽救",
                    "module": "streaming.py",
                    "decision": "D14 / D15 / D16 / D25 / D29 / D30",
                    "summary": "以絕對轉錄秒數偵測偏慢幻覺，依序 RMS 正規化、降靜音重切、極短／回吐／純呃捨棄。",
                    "active_params": {
                        "hallucination_threshold_sec": streaming.get(
                            "hallucination_threshold_sec", 1.5
                        ),
                        "min_hallucination_audio_sec": streaming.get(
                            "min_hallucination_audio_sec", 3.0
                        ),
                        "fallback_rms_target": streaming.get("fallback_rms_target", 0.05),
                    },
                },
                {
                    "id": "processing",
                    "name": "文字後處理與輸出",
                    "module": "processing/*",
                    "decision": "D5 / D6 / D27 / D28 / D32",
                    "summary": "密集段智慧逗號、OpenCC s2t 字形轉換、台灣標準字形補正、選配詞表與接縫整理。",
                    "active_params": {
                        "opencc_config": proc.get("opencc_config", "s2t"),
                        "tw_glyphs": proc.get("tw_glyphs", True),
                        "drop_hesitations": proc.get("drop_hesitations", False),
                        "fix_misrecognitions": fix_misrecognitions_enabled(proc),
                        "junction_ellipsis_to_comma": streaming.get(
                            "junction_ellipsis_to_comma", True
                        ),
                    },
                },
                {
                    "id": "storage_ui",
                    "name": "無損紀錄與三層操作介面",
                    "module": "history_store.py / ui/*",
                    "decision": "D26 / 三層介面",
                    "summary": "SQLite + 無損 FLAC 保存可重現證據；Tray + 浮動字幕條 + 本機工作台共用 UIEventBus。",
                    "active_params": {
                        "logging_mode": logging_cfg.get("mode", "full"),
                        "max_audio_gib": logging_cfg.get("max_audio_gib", 2),
                        "overlay_enabled": ((raw.get("ui") or {}).get("overlay") or {}).get(
                            "enabled", True
                        ),
                    },
                },
            ]
        }


class _WorkbenchRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Keep console / start_tray output quiet during normal UI traffic.
        return

    @property
    def ctx(self) -> WorkbenchServer:
        return self.server.app_ctx  # type: ignore[attr-defined]

    def _parsed(self):
        return urlparse(self.path)

    def _has_valid_token(self, query: dict[str, list[str]]) -> bool:
        expected = self.ctx.token
        q_tok = (query.get("token") or [""])[0]
        if q_tok and secrets.compare_digest(q_tok, expected):
            return True
        hdr_tok = self.headers.get("X-ASR-Token", "")
        if hdr_tok and secrets.compare_digest(hdr_tok, expected):
            return True
        raw_cookie = self.headers.get("Cookie", "")
        if raw_cookie:
            jar = cookies.SimpleCookie()
            try:
                jar.load(raw_cookie)
            except cookies.CookieError:
                return False
            morsel = jar.get(COOKIE_NAME)
            if morsel is not None and secrets.compare_digest(morsel.value, expected):
                return True
        return False

    def _is_safe_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if origin:
            parsed_origin = urlparse(origin)
            if parsed_origin.hostname not in _LOCAL_ORIGIN_HOSTS:
                return False
        fetch_site = self.headers.get("Sec-Fetch-Site")
        return not (fetch_site and fetch_site not in {"same-origin", "none"})

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _discard_body(self) -> None:
        """Read an unwanted request body before answering with an error.

        Closing the socket with unread bytes makes Windows send a reset, so the client sees a
        connection error instead of the 401/403 (the flaky workbench test, roadmap D 2026-12-07).
        A body over the size cap is not read; the connection is closed after the reply instead.
        """
        length = int(self.headers.get("Content-Length") or "0")
        if 0 < length <= _MAX_BODY:
            self.rfile.read(length)
        elif length > _MAX_BODY:
            self.close_connection = True

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            return {}
        if length > _MAX_BODY:
            self.close_connection = True
            raise ValueError("Payload too large")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def do_GET(self) -> None:
        parsed = self._parsed()
        path = parsed.path
        query = parse_qs(parsed.query)

        if path == "/" or path == "/index.html":
            if not self._has_valid_token(query):
                html = (
                    "<!doctype html><html lang='zh-Hant'><meta charset='utf-8'>"
                    "<body style='background:#0f131b;color:#f1f5f9;font-family:sans-serif;padding:32px'>"
                    "<h2>未授權的本機連線 (401)</h2>"
                    "<p>請從 ASR Input 系統匣選單「開啟操作工作台」或 CLI 提供的含 token 網址開啟。</p>"
                    "</body></html>"
                ).encode("utf-8")
                self._send_bytes(401, html, "text/html; charset=utf-8")
                return
            index_file = STATIC_DIR / "index.html"
            # Only the value side: replacing every "__ASR_TOKEN__" also rewrote the property
            # name and left `window."…" = "…"`, a syntax error (auth still worked via the cookie).
            html_text = index_file.read_text(encoding="utf-8").replace(
                "= __ASR_TOKEN__;", f"= {json.dumps(self.ctx.token)};"
            )
            cookie_header = f"{COOKIE_NAME}={self.ctx.token}; HttpOnly; SameSite=Strict; Path=/"
            self._send_bytes(
                200,
                html_text.encode("utf-8"),
                "text/html; charset=utf-8",
                {"Set-Cookie": cookie_header, "Cache-Control": "no-store"},
            )
            return

        if path.startswith("/static/"):
            rel = path[len("/static/") :]
            target = (STATIC_DIR / rel).resolve()
            if not target.is_relative_to(STATIC_DIR.resolve()) or not target.is_file():
                self._send_json(404, {"error": "Not found"})
                return
            ctype = (
                "text/css; charset=utf-8"
                if target.suffix == ".css"
                else "application/javascript; charset=utf-8"
                if target.suffix == ".js"
                else "application/octet-stream"
            )
            self._send_bytes(200, target.read_bytes(), ctype, {"Cache-Control": "no-store"})
            return

        if not self._has_valid_token(query):
            self._send_json(401, {"error": "Unauthorized"})
            return

        try:
            self._handle_api_get(path, query)
        except FileNotFoundError as exc:
            self._send_json(404, {"error": str(exc)})
        except PermissionError as exc:
            self._send_json(403, {"error": str(exc)})
        except Exception as exc:
            self._send_json(500, {"error": f"{type(exc).__name__}: {exc}"})

    def do_POST(self) -> None:
        parsed = self._parsed()
        path = parsed.path
        query = parse_qs(parsed.query)

        if not self._has_valid_token(query):
            self._discard_body()
            self._send_json(401, {"error": "Unauthorized"})
            return
        if not self._is_safe_origin():
            self._discard_body()
            self._send_json(403, {"error": "Forbidden origin"})
            return

        try:
            body = self._read_json_body()
            self._handle_api_post(path, body)
        except KeyError as exc:
            self._send_json(404, {"error": str(exc)})
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
        except PermissionError as exc:
            self._send_json(403, {"error": str(exc)})
        except Exception as exc:
            self._send_json(500, {"error": f"{type(exc).__name__}: {exc}"})

    def _handle_api_get(self, path: str, query: dict[str, list[str]]) -> None:
        if path == "/api/state":
            self._send_json(
                200,
                {
                    "snapshot": self.ctx.bus.snapshot.to_dict(),
                    "events": self.ctx.bus.recent_events(40),
                },
            )
            return

        if path == "/api/events":
            self._stream_sse()
            return

        if path == "/api/stats":
            self._send_json(200, self.ctx.repo.get_stats())
            return

        if path == "/api/jobs":
            res = self.ctx.repo.list_jobs(
                q=(query.get("q") or [""])[0],
                date_from=(query.get("date_from") or [""])[0],
                date_to=(query.get("date_to") or [""])[0],
                tag=(query.get("tag") or [""])[0],
                page=int((query.get("page") or ["1"])[0]),
                page_size=int((query.get("page_size") or ["30"])[0]),
            )
            self._send_json(200, res)
            return

        m_job = re.fullmatch(r"/api/jobs/([^/]+)", path)
        if m_job:
            detail = self.ctx.repo.get_job_detail(m_job.group(1))
            if detail is None:
                self._send_json(404, {"error": "Job not found"})
                return
            self._send_json(200, detail)
            return

        if path == "/api/audio/clip":
            job_id = (query.get("job_id") or [""])[0]
            if not job_id:
                self._send_json(400, {"error": "job_id is required"})
                return
            seg_raw = (query.get("segment_index") or [None])[0]
            s_raw = (query.get("start") or [None])[0]
            e_raw = (query.get("end") or [None])[0]
            wav_bytes = self.ctx.repo.slice_audio_wav_bytes(
                job_id,
                start_sample=int(s_raw) if s_raw is not None else None,
                end_sample=int(e_raw) if e_raw is not None else None,
                segment_index=int(seg_raw) if seg_raw is not None else None,
            )
            self._send_wav_with_range(wav_bytes)
            return

        if path == "/api/corrections":
            status = (query.get("status") or [None])[0]
            self._send_json(
                200,
                {
                    "groups": self.ctx.repo.aggregate_correction_candidates(),
                    "items": self.ctx.repo.list_corrections(status=status),
                },
            )
            return

        if path == "/api/tw-dict":
            self._send_json(
                200,
                {
                    "path": str(self.ctx.tw_dict_path),
                    "rules": load_tw_dict(self.ctx.tw_dict_path),
                },
            )
            return

        if path == "/api/settings":
            self._send_json(200, read_settings_view(self.ctx.config_path))
            return

        if path == "/api/architecture":
            self._send_json(200, self.ctx.build_architecture_payload())
            return

        self._send_json(404, {"error": f"Unknown endpoint: {path}"})

    def _handle_api_post(self, path: str, body: dict[str, Any]) -> None:
        if path == "/api/action":
            action = str(body.get("action") or "")
            if not action:
                raise ValueError("action is required")
            args = body.get("args") or []
            kwargs = body.get("kwargs") or {}
            if not isinstance(args, list) or not isinstance(kwargs, dict):
                raise ValueError("args must be list and kwargs must be object")
            res = self.ctx.actions.dispatch(action, *args, **kwargs)
            self._send_json(200, res)
            return

        m_edit = re.fullmatch(r"/api/jobs/([^/]+)/edit", path)
        if m_edit:
            job_id = m_edit.group(1)
            new_text = str(body.get("final_text") if "final_text" in body else body.get("text", ""))
            res = self.ctx.repo.save_job_edit(job_id, new_text)
            if body.get("copy"):
                self.ctx.actions.dispatch("copy_text", new_text)
            self._send_json(200, res)
            return

        m_copy = re.fullmatch(r"/api/jobs/([^/]+)/copy", path)
        if m_copy:
            detail = self.ctx.repo.get_job_detail(m_copy.group(1))
            if detail is None:
                raise KeyError("Job not found")
            text = detail["final_text"] or detail["text"]
            res = self.ctx.actions.dispatch("copy_text", text)
            self._send_json(200, {"text": text, **res})
            return

        m_corr = re.fullmatch(r"/api/corrections/(\d+)/decide", path)
        if m_corr:
            cid = int(m_corr.group(1))
            status = str(body.get("status") or "")
            self.ctx.repo.decide_correction(cid, status)
            self._send_json(200, {"ok": True, "id": cid, "status": status})
            return

        if path == "/api/corrections/preview-rule":
            src = str(body.get("source") or "")
            tgt = str(body.get("target") or "")
            limit = int(body.get("limit") or 2000)
            self._send_json(200, self.ctx.repo.preview_dict_rule_impact(src, tgt, limit=limit))
            return

        if path == "/api/corrections/promote":
            src = str(body.get("source") or "")
            tgt = str(body.get("target") or "")
            ids = body.get("ids") or []
            added = add_tw_dict_rule(self.ctx.tw_dict_path, src, tgt)
            for cid in ids:
                self.ctx.repo.decide_correction(int(cid), "confirmed")
            reload_res = self.ctx.actions.dispatch("reload_runtime_settings")
            self._send_json(
                200,
                {
                    "ok": True,
                    "added": added,
                    "confirmed_ids": list(ids),
                    "rules": load_tw_dict(self.ctx.tw_dict_path),
                    "runtime": reload_res,
                },
            )
            return

        if path == "/api/tw-dict":
            op = str(body.get("op") or "add")
            src = str(body.get("source") or "")
            tgt = str(body.get("target") or "")
            if op == "remove":
                changed = remove_tw_dict_rule(self.ctx.tw_dict_path, src)
            else:
                changed = add_tw_dict_rule(self.ctx.tw_dict_path, src, tgt)
            reload_res = self.ctx.actions.dispatch("reload_runtime_settings")
            self._send_json(
                200,
                {
                    "ok": True,
                    "changed": changed,
                    "rules": load_tw_dict(self.ctx.tw_dict_path),
                    "runtime": reload_res,
                },
            )
            return

        if path == "/api/postprocess/preview":
            raw_text = str(body.get("raw") or "")
            options = body.get("options") or {}
            trace = run_postprocess_trace(
                raw_text,
                options,
                tw_dict_path=self.ctx.tw_dict_path,
            )
            self._send_json(200, trace)
            return

        if path == "/api/settings":
            updates = body.get("updates")
            if not isinstance(updates, dict):
                raise ValueError("updates must be an object")
            res = update_config_yaml(self.ctx.config_path, updates)
            reload_res = self.ctx.actions.dispatch("reload_runtime_settings")
            res["runtime"] = reload_res
            self._send_json(200, res)
            return

        self._send_json(404, {"error": f"Unknown endpoint: {path}"})

    def _send_wav_with_range(self, wav_bytes: bytes) -> None:
        total = len(wav_bytes)
        range_hdr = self.headers.get("Range")
        if range_hdr and range_hdr.startswith("bytes="):
            spec = range_hdr[6:].split(",", 1)[0].strip()
            start_s, _, end_s = spec.partition("-")
            start = int(start_s) if start_s else 0
            end = int(end_s) if end_s else total - 1
            start = max(0, min(start, max(0, total - 1)))
            end = max(start, min(end, max(0, total - 1)))
            chunk = wav_bytes[start : end + 1]
            self._send_bytes(
                206,
                chunk,
                "audio/wav",
                {
                    "Accept-Ranges": "bytes",
                    "Content-Range": f"bytes {start}-{end}/{total}",
                },
            )
            return
        self._send_bytes(200, wav_bytes, "audio/wav", {"Accept-Ranges": "bytes"})

    def _stream_sse(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=64)

        def on_snap(snap) -> None:
            payload = snap.to_dict()
            try:
                q.put_nowait(payload)
            except queue.Full:
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
                try:
                    q.put_nowait(payload)
                except queue.Full:
                    pass

        unsub = self.ctx.bus.subscribe(on_snap, include_levels=True, emit_initial=True)
        last_ping = time.monotonic()
        try:
            while not self.ctx._sse_stop.is_set():
                try:
                    item = q.get(timeout=0.5)
                    msg = f"data: {json.dumps(item, ensure_ascii=False)}\n\n".encode("utf-8")
                    self.wfile.write(msg)
                    self.wfile.flush()
                    last_ping = time.monotonic()
                except queue.Empty:
                    if time.monotonic() - last_ping >= 15.0:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        last_ping = time.monotonic()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            unsub()
