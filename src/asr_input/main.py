"""Entry point for ASR input system — Terminal CLI version."""

import io
import sys
import time

print("正在載入語音模組（首次可能需要 30-60 秒）...", flush=True)

from asr_input.asr import build_engine  # noqa: E402
from asr_input.audio.capture import AudioSource, MicrophoneCapture  # noqa: E402
from asr_input.config import PROJECT_ROOT, load_config  # noqa: E402
from asr_input.output.clipboard import ClipboardOutput  # noqa: E402
from asr_input.output.history_store import HistoryStore  # noqa: E402
from asr_input.processing.hesitations import HesitationRemover  # noqa: E402
from asr_input.processing.opencc_conv import OpenCCConverter  # noqa: E402
from asr_input.processing.tw_glyphs import TaiwanGlyphNormalizer  # noqa: E402
from asr_input.processing.pipeline import ProcessingPipeline  # noqa: E402
from asr_input.processing.punct_norm import PunctuationNormalizer  # noqa: E402
from asr_input.processing.tw_terms import TaiwanTermReplacer  # noqa: E402

print("語音模組載入完成。", flush=True)


def _ensure_utf8_stdout() -> None:
    if sys.stdout.encoding != "utf-8":
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")


def build_pipeline(config: dict, *, include_output: bool = True) -> ProcessingPipeline:
    pipeline = ProcessingPipeline()
    pipeline.add(PunctuationNormalizer())
    pipeline.add(OpenCCConverter(config["processing"]["opencc_config"]))
    if config["processing"].get("tw_glyphs", True):
        pipeline.add(TaiwanGlyphNormalizer())
    if config["processing"].get("drop_hesitations", False):
        pipeline.add(HesitationRemover())
    if config["processing"].get("localize_tw_terms", False):
        # tw_dict_path 相對於專案根目錄；未設定時用 TaiwanTermReplacer 內建的預設路徑。
        dict_path = config["processing"].get("tw_dict_path")
        pipeline.add(
            TaiwanTermReplacer(PROJECT_ROOT / dict_path) if dict_path else TaiwanTermReplacer()
        )
    if include_output and config["output"]["method"] == "clipboard":
        pipeline.add(ClipboardOutput())
    return pipeline


def capture_and_transcribe(
    source: AudioSource,
    engine,
    pipeline: ProcessingPipeline,
    sample_rate: int,
    wait_fn=lambda: None,
    *,
    history: HistoryStore | None = None,
    logging_mode: str = "full",
    job_metadata: dict | None = None,
) -> tuple[str, str] | None:
    """One utterance: record -> transcribe -> post-process.

    The core path shared by the real-mic CLI and the file-driven tests. `wait_fn` is
    called between start() and stop(); for live mic it blocks until the user presses
    Enter, for a FileAudioSource it is a no-op. Returns (raw, processed), or None if
    no audio / no text was produced.

    With `history`, the utterance is stored as one job in the same database the tray
    writes (audio first, then a single segment and the final state), so CLI recordings
    show up in the log viewer, search and error scans. `logging_mode` follows the
    tray's `logging.mode`: audio is kept only for "full", and for failed jobs unless "off".
    """
    source.start()
    wait_fn()
    audio = source.stop()
    if len(audio) == 0:
        return None

    job_id = None
    if history is not None:
        job_id = history.create_pending(
            audio,
            sample_rate=sample_rate,
            received_frames=len(audio),
            persist_audio=logging_mode != "off",
            metadata={"entry_point": "cli", **(job_metadata or {})},
        )
    try:
        started = time.perf_counter()
        raw_text = engine.transcribe(audio, sample_rate)
        transcribe_sec = time.perf_counter() - started
        processed_text = pipeline.run(raw_text) if raw_text.strip() else ""
    except Exception as exc:
        if job_id is not None:
            history.fail(job_id, f"{type(exc).__name__}: {exc}")
        raise

    if job_id is not None:
        history.record_segments(
            job_id,
            [
                {
                    "start_sample": 0,
                    "end_sample": len(audio),
                    "audio_sec": round(len(audio) / sample_rate, 3),
                    "transcribe_sec": round(transcribe_sec, 3),
                    "raw": raw_text,
                    "processed": processed_text,
                    **(
                        {"decode": decode}
                        if (decode := getattr(engine, "last_decode", None))
                        else {}
                    ),
                }
            ],
        )
        history.complete(job_id, processed_text, retain_audio=logging_mode == "full")

    if not processed_text:
        return None
    return raw_text, processed_text


def main(audio_source: AudioSource | None = None) -> None:
    _ensure_utf8_stdout()
    config = load_config()
    asr_cfg = config["asr"]

    print("=== ASR Input — 台灣繁體中文語音輸入 ===")
    print(f"引擎: {asr_cfg.get('engine', 'qwen')}")
    print(f"模型: {asr_cfg['model_id']}")
    print(f"裝置: {asr_cfg['device']}")
    print()

    print("載入模型中...")
    engine = build_engine(asr_cfg, vad_cfg=config.get("vad"))
    engine.load()
    print("模型載入完成!")
    print()

    sample_rate = config["audio"]["sample_rate"]
    source = audio_source or MicrophoneCapture(sample_rate=sample_rate)
    pipeline = build_pipeline(config)
    logging_cfg = config.get("logging", {})
    logging_mode = logging_cfg.get("mode", "full")
    if logging_mode not in {"off", "errors", "full"}:
        raise ValueError(f"logging.mode must be off, errors, or full; got {logging_mode!r}")
    audio_budget_bytes = int(logging_cfg.get("max_audio_gib", 2) * 1024**3)
    history = HistoryStore()
    job_metadata = {"asr_config": asr_cfg, "vad_config": config.get("vad", {})}

    print("操作方式: 按 Enter 開始錄音，再按 Enter 停止錄音")
    print("         輸入 q 然後 Enter 退出")
    print()

    try:
        while True:
            user_input = input(">>> 按 Enter 開始錄音 (q=退出): ").strip()
            if user_input.lower() == "q":
                break

            print("    🎤 錄音中... 按 Enter 停止")
            start_time = time.time()
            result = capture_and_transcribe(
                source,
                engine,
                pipeline,
                sample_rate,
                wait_fn=input,
                history=history,
                logging_mode=logging_mode,
                job_metadata=job_metadata,
            )
            duration = time.time() - start_time
            history.enforce_audio_budget(audio_budget_bytes)

            if result is None:
                print("    (沒有收到音訊或沒有辨識到文字)")
                continue

            raw_text, processed_text = result
            print(f"    錄音 {duration:.1f} 秒")
            print(f"    原始: {raw_text}")
            print(f"    結果: {processed_text}")
            if config["output"]["method"] == "clipboard":
                print("    (已複製到剪貼簿)")
            print()

    except KeyboardInterrupt:
        print("\n中斷。")
    finally:
        print("釋放模型資源...")
        engine.unload()
        print("結束。")


if __name__ == "__main__":
    main()
