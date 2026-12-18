"""faster-whisper on CPU (int8), loaded once."""
import os
import subprocess
import threading
from pathlib import Path

import numpy as np

from . import config

_model = None
_lock = threading.Lock()


def model():
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            _model = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8",
                                  cpu_threads=config.WHISPER_THREADS or (os.cpu_count() or 2))
        return _model


def decode16k(path: Path) -> np.ndarray:
    """Decode any media to 16 kHz mono float32 with the ffmpeg binary (avoids PyAV version issues)."""
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000",
                        "-f", "f32le", "-"], capture_output=True, timeout=config.FFMPEG_TIMEOUT_SECONDS)
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


def transcribe(path: Path, words: bool = True, offset: float = 0.0, language: str | None = None):
    audio = decode16k(path)
    if audio.size < 16000:
        return [], language
    segs, info = model().transcribe(audio, beam_size=1, vad_filter=True, word_timestamps=words,
                                    language=language, condition_on_previous_text=False)
    out = []
    for s in segs:
        out.append({
            "start": s.start + offset, "end": s.end + offset, "text": s.text.strip(),
            "words": [{"start": w.start + offset, "end": w.end + offset, "word": w.word.strip()}
                      for w in (s.words or []) if w.word.strip()],
        })
    return out, info.language


def loudness(path: Path, offset: float = 0.0) -> list[tuple[float, float]]:
    """Per-second loudness in dB as [(t, db)]. Cheap: decodes 8 kHz mono."""
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "8000",
                        "-f", "s16le", "-"], capture_output=True, timeout=config.FFMPEG_TIMEOUT_SECONDS)
    a = np.frombuffer(p.stdout, dtype=np.int16).astype(np.float32)
    n = len(a) // 8000
    if n == 0:
        return []
    rms = np.sqrt(np.mean(a[: n * 8000].reshape(n, 8000) ** 2, axis=1))
    db = 20 * np.log10(rms + 1.0)
    return [(offset + i, float(db[i])) for i in range(n)]
