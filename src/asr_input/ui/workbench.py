"""Desktop app-window launcher and standalone CLI for the ASR Input Workbench."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from asr_input.ui.history_repo import UIHistoryRepository
from asr_input.ui.workbench_server import WorkbenchServer

_EDGE_PATHS = (
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)


def find_edge_executable() -> Path | None:
    for candidate in _EDGE_PATHS:
        if candidate.is_file():
            return candidate
    found = shutil.which("msedge")
    return Path(found) if found else None


def open_workbench_window(url: str, *, prefer_app_window: bool = True) -> str:
    """Open the workbench in a chromeless Edge app window, falling back to browser."""
    if prefer_app_window and sys.platform == "win32":
        edge = find_edge_executable()
        if edge is not None:
            try:
                subprocess.Popen(
                    [
                        str(edge),
                        f"--app={url}",
                        "--window-size=1260,840",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
                )
                return "edge-app"
            except OSError:
                pass
    webbrowser.open(url)
    return "browser"


def main() -> None:
    from asr_input.config import DEFAULT_CONFIG_PATH, PROJECT_ROOT
    from asr_input.paths import logs_dir

    parser = argparse.ArgumentParser(description="ASR Input 操作工作台（本機伺服器與介面）")
    parser.add_argument("--port", type=int, default=0, help="監聽埠號（預設 0 自動挑選）")
    parser.add_argument("--no-browser", action="store_true", help="只印出網址，不自動開啟視窗")
    parser.add_argument(
        "--db",
        type=Path,
        default=logs_dir() / "history.sqlite3",
        help="SQLite 歷史資料庫路徑",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help="config.yaml 路徑",
    )
    parser.add_argument(
        "--tw-dict",
        type=Path,
        default=PROJECT_ROOT / "data" / "tw_dict.yaml",
        help="tw_dict.yaml 路徑",
    )
    args = parser.parse_args()

    # Ensure utf-8 console output on Windows
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    server = WorkbenchServer(
        repo=UIHistoryRepository(args.db),
        config_path=args.config,
        tw_dict_path=args.tw_dict,
        port=args.port,
    )
    url = server.start()
    print(f"ASR Input 操作工作台已啟動：{url}", flush=True)
    if not args.no_browser and not os.environ.get("ASR_NO_BROWSER"):
        mode = open_workbench_window(url)
        print(f"已透過 {mode} 開啟視窗（按 Ctrl+C 結束）。", flush=True)

    try:
        while server.is_running:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n正在關閉操作工作台...", flush=True)
    finally:
        server.stop()


if __name__ == "__main__":
    main()
