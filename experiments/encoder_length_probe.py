"""Does CTranslate2's Whisper encoder accept windows shorter than 30 s, and what happens? (2026-12-09)

Question from docs/nightly/2026-12-09_gold改版與全log偵測/plan.md B2: is the 30 s window a limit of
the model or of the engine? faster-whisper always pads features to 3000 frames (`pad_or_trim`);
this script skips that and feeds 3000 / 1500 / unpadded frames straight to `model.encode`, then
decodes with the plain prompt (zh, transcribe, no timestamps). CPU only, so it can run while
another project holds the GPU; times are CPU times, not production latency.

    uv run python experiments/encoder_length_probe.py [wav]

The default wav is one of the gold clips exported by experiments/lfm3_audio.py (gitignored).
Output prints transcripts: run it locally, do not paste the text into tracked files.
Result 2026-12-09 is summarised in docs/faster-whisper-source-map.md §7.2.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import soundfile as sf
from faster_whisper import WhisperModel
from faster_whisper.audio import pad_or_trim
from faster_whisper.tokenizer import Tokenizer

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "experiments" / "results" / "lfm3_audio" / "7dec967a349853c8928f0bb27078f714_1.wav"


def main() -> int:
    wav = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    model = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8", cpu_threads=8)
    audio, sr = sf.read(str(wav), dtype="float32")
    feats = model.feature_extractor(audio)
    tok = Tokenizer(model.hf_tokenizer, True, task="transcribe", language="zh")
    prompt = tok.sot_sequence + [tok.no_timestamps]
    print(f"audio {len(audio) / sr:.2f}s, features {feats.shape}")
    for frames in (3000, 1500, int(feats.shape[1])):
        f = pad_or_trim(feats, frames)
        t = time.time()
        enc = model.encode(f)
        t_enc = time.time() - t
        t = time.time()
        res = model.model.generate(enc, [prompt], beam_size=5)
        t_dec = time.time() - t
        print(f"{frames:5d} frames: encode {t_enc:.2f}s decode {t_dec:.2f}s shape {enc.shape}")
        print("   ", tok.decode(res[0].sequences_ids[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
