"""Measure FLAC vs WAV encode time and size on real log recordings (D26).

Picks the wavs at the 10/50/90/99/100th size percentiles under data/logs/audio/, encodes
each 5 times into memory as FLAC and as WAV (both PCM16), and prints the medians. Prints
only durations, times and size ratios, no transcript content.

2026-10-13 the numbers in docs/decisions.md D26 came from this exact loop, run inline
before the migration; after the migration most recordings are .flac, so pass --glob
'data/logs/wav_backup_2026-10-13/*.wav' to rerun on the same originals.

Usage:
    python experiments/measure_flac_encode.py [--glob PATTERN]
"""

import argparse
import glob
import io
import os
import statistics
import time

import soundfile as sf


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--glob", default="data/logs/audio/*.wav")
    args = parser.parse_args()

    files = sorted(glob.glob(args.glob), key=os.path.getsize)
    if not files:
        raise SystemExit(f"no files match {args.glob}")
    pick = [files[int(q * (len(files) - 1))] for q in (0.1, 0.5, 0.9, 0.99, 1.0)]
    for path in pick:
        data, sr = sf.read(path, dtype="int16")
        flac_times, wav_times = [], []
        for _ in range(5):
            flac = io.BytesIO()
            started = time.perf_counter()
            sf.write(flac, data, sr, format="FLAC", subtype="PCM_16")
            flac_times.append(time.perf_counter() - started)
            wav = io.BytesIO()
            started = time.perf_counter()
            sf.write(wav, data, sr, format="WAV", subtype="PCM_16")
            wav_times.append(time.perf_counter() - started)
        print(
            f"{len(data) / sr:7.1f}s audio  flac {statistics.median(flac_times) * 1000:6.1f} ms"
            f"  wav {statistics.median(wav_times) * 1000:5.1f} ms"
            f"  ratio {len(flac.getvalue()) / len(wav.getvalue()):.2f}"
        )


if __name__ == "__main__":
    main()
