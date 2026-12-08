"""Offline speech recognition with Whisper (faster-whisper), run on this PC.

When the offline engine is chosen (Settings > Voice), the recorded sentence is
transcribed locally: the audio never leaves the computer and no internet is
needed. The audio is held in memory only, as with the online engine.

The multilingual Whisper "small" model (about 480 MB) is downloaded once, when
the user asks for it, into ``models/whisper/<size>`` in the project folder. Whisper
understands English well; Tamil works but is less accurate than Google's
online recogniser, which is why online stays the default and offline is
also used automatically when the internet is down.
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Any

from backend.memory.database import BASE_DIR

log = logging.getLogger("aion.offline_speech")

MODEL_NAME = os.getenv("AION_WHISPER_MODEL", "small")
MODEL_DIR = Path(os.getenv("AION_WHISPER_DIR") or (BASE_DIR / "models" / "whisper"))
APPROX_SIZE_MB = {"tiny": 75, "base": 145, "small": 480, "medium": 1500}.get(MODEL_NAME, 500)

_model = None
_lock = threading.Lock()
_download = {"state": "idle", "error": None}  # idle | downloading | ready | error


def installed() -> bool:
    try:
        import faster_whisper  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        return False


def _model_path() -> Path | None:
    """The downloaded model folder (contains model.bin), if present."""
    folder = MODEL_DIR / MODEL_NAME
    return folder if (folder / "model.bin").exists() else None


def ready() -> bool:
    return installed() and _model_path() is not None


def status() -> dict[str, Any]:
    state = "ready" if ready() else _download["state"]
    return {"installed": installed(), "model": MODEL_NAME, "size_mb": APPROX_SIZE_MB, "state": state,
            "error": _download["error"], "folder": str(MODEL_DIR)}


def _download_now() -> None:
    try:
        from faster_whisper.utils import download_model

        (MODEL_DIR / MODEL_NAME).mkdir(parents=True, exist_ok=True)
        download_model(MODEL_NAME, output_dir=str(MODEL_DIR / MODEL_NAME))
        _download.update(state="ready", error=None)
    except Exception as exc:  # noqa: BLE001
        log.exception("Whisper model download failed")
        _download.update(state="error", error=f"The download failed ({exc}). Check the internet and try again.")


def start_download() -> dict[str, Any]:
    """Downloads the model once, in the background (the user asked for it in Settings)."""
    if not installed():
        return {**status(), "state": "error", "error": "faster-whisper is not installed."}
    if ready() or _download["state"] == "downloading":
        return status()
    _download.update(state="downloading", error=None)
    threading.Thread(target=_download_now, name="whisper-download", daemon=True).start()
    return status()


def _load():
    global _model
    with _lock:
        if _model is None:
            path = _model_path()
            if path is None:
                raise RuntimeError("The offline speech model is not downloaded yet (Settings > Voice).")
            from faster_whisper import WhisperModel

            _model = WhisperModel(str(path), device="cpu", compute_type="int8")
        return _model


def transcribe(pcm: bytes, rate: int, language: str) -> str:
    """16-bit mono PCM in memory -> text. ``language`` like "ta-IN"."""
    import numpy as np  # type: ignore

    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    if rate != 16_000:  # Whisper expects 16 kHz (AION records at 16 kHz)
        raise ValueError("Offline recognition needs 16 kHz audio.")
    model = _load()
    lang = (language or "en").split("-")[0]
    segments, _ = model.transcribe(audio, language=lang, beam_size=1, vad_filter=False,
                                   condition_on_previous_text=False)
    text = " ".join(s.text.strip() for s in segments).strip()
    del audio
    return text
