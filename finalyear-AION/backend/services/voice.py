"""Voice input and spoken replies, done by AION itself (works in the desktop
window, where the browser speech API is not available).

Listening is push-to-talk only: the microphone is opened when the user presses
the microphone button and closed as soon as they stop speaking (or after
``max_seconds``). The audio stays in memory and is then discarded; nothing is
written to disk. Two recognisers:

* online (default): sent once to Google's speech service (SpeechRecognition
  library); needs the internet, best for Tamil.
* offline: Whisper on this PC (backend/services/offline_speech.py); the audio
  never leaves the computer. Also used automatically when the internet is down
  and the offline model has been downloaded.

Spoken replies use the voices installed in Windows (SAPI / OneCore), chosen to
match the selected language when such a voice is installed.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Any

log = logging.getLogger("aion.voice")

LANGUAGES = {
    "en-IN": "English (India)", "en-US": "English (US)", "en-GB": "English (UK)",
    "ta-IN": "தமிழ் (Tamil)", "hi-IN": "हिन्दी (Hindi)", "te-IN": "తెలుగు (Telugu)",
    "ml-IN": "മലയാളം (Malayalam)", "kn-IN": "ಕನ್ನಡ (Kannada)",
}
DEFAULT_LANGUAGE = "en-IN"

_RATE = 16_000
_BLOCK = 1_600  # 0.1 s


class VoiceError(RuntimeError):
    pass


class NothingHeard(VoiceError):
    """No speech, or sounds that were not words (hands-free mode then simply listens again)."""


class VoiceService:
    def __init__(self) -> None:
        self._listen_lock = threading.Lock()
        self._stop = threading.Event()
        self._speech: "queue.Queue[tuple[str, str] | None]" = queue.Queue()
        self._speaker: threading.Thread | None = None
        self._voice_names: list[str] | None = None
        self._speaking = threading.Event()

    # ------------------------------------------------------------- listening
    @staticmethod
    def microphone() -> dict[str, Any]:
        try:
            import sounddevice as sd  # type: ignore

            dev = sd.query_devices(kind="input")
            return {"available": True, "name": str(dev.get("name", "Microphone"))}
        except Exception as exc:  # noqa: BLE001
            return {"available": False, "name": None, "error": str(exc)}

    def stop_listening(self) -> None:
        self._stop.set()

    def _record(self, max_seconds: float, wait_seconds: float) -> bytes:
        """Push-to-talk capture with simple end-of-speech detection. Returns 16-bit mono PCM."""
        import numpy as np  # type: ignore
        import sounddevice as sd  # type: ignore

        frames: list[bytes] = []
        noise: list[float] = []
        started = False
        silence = 0.0
        begin = time.monotonic()
        with sd.InputStream(samplerate=_RATE, channels=1, dtype="int16", blocksize=_BLOCK) as stream:
            while not self._stop.is_set():
                block, _ = stream.read(_BLOCK)
                level = float(np.sqrt(np.mean(block.astype(np.float32) ** 2)))
                elapsed = time.monotonic() - begin
                if len(noise) < 4:  # first 0.4 s: measure the room's background noise
                    noise.append(level)
                threshold = max(350.0, 2.8 * (sum(noise) / len(noise)))
                if level > threshold:
                    started = True
                    silence = 0.0
                elif started:
                    silence += _BLOCK / _RATE
                if started or elapsed < 0.5:
                    frames.append(block.tobytes())
                if started and silence >= 1.1:
                    break
                if not started and elapsed >= wait_seconds:
                    break
                if elapsed >= max_seconds:
                    break
        if not started:
            raise NothingHeard("I didn't hear anything. Press the microphone and speak.")
        return b"".join(frames)

    def listen(self, language: str = DEFAULT_LANGUAGE, max_seconds: float = 12.0,
               wait_seconds: float = 6.0, engine: str = "online") -> dict[str, Any]:
        language = language if language in LANGUAGES else DEFAULT_LANGUAGE
        if not self._listen_lock.acquire(blocking=False):
            raise VoiceError("AION is already listening.")
        self._stop.clear()
        try:
            # Never listen while AION itself is talking: it would hear its own voice.
            waited = 0.0
            while self._speaking.is_set() and waited < 30 and not self._stop.is_set():
                time.sleep(0.1)
                waited += 0.1
            if waited:
                time.sleep(0.3)
            try:
                pcm = self._record(max_seconds, wait_seconds)
            except VoiceError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise VoiceError(f"The microphone could not be opened ({exc}). "
                                 "Check Windows Settings > Privacy > Microphone.") from exc
            try:
                return self._recognise(pcm, language, engine)
            finally:
                del pcm  # the recording is not kept
        finally:
            self._stop.clear()
            self._listen_lock.release()

    @staticmethod
    def _offline(pcm: bytes, language: str, why: str) -> dict[str, Any]:
        from backend.services import offline_speech

        try:
            text = offline_speech.transcribe(pcm, _RATE, language)
        except Exception as exc:  # noqa: BLE001
            raise VoiceError(f"Offline speech recognition failed ({exc}).") from exc
        if not text or len(text.strip(" .,!?")) < 2:
            raise NothingHeard("Sorry, I couldn't make out the words. Please try again.")
        return {"text": text.strip(), "language": language, "engine": why}

    def _recognise(self, pcm: bytes, language: str, engine: str) -> dict[str, Any]:
        from backend.services import offline_speech

        if engine == "offline":
            return self._offline(pcm, language, "offline")
        import speech_recognition as sr  # type: ignore

        audio = sr.AudioData(pcm, _RATE, 2)
        try:
            text = sr.Recognizer().recognize_google(audio, language=language)
        except sr.UnknownValueError as exc:
            raise NothingHeard("Sorry, I couldn't make out the words. Please try again.") from exc
        except sr.RequestError as exc:
            if offline_speech.ready():  # no internet: fall back to the offline recogniser
                return self._offline(pcm, language, "offline (no internet)")
            raise VoiceError("Speech recognition needs an internet connection. Download the offline voice "
                             "in Settings > Voice, or type your request instead.") from exc
        finally:
            del audio
        return {"text": str(text).strip(), "language": language, "engine": "online"}

    # -------------------------------------------------------------- speaking
    @staticmethod
    def _voice_tokens():
        import win32com.client  # type: ignore

        tokens = []
        for category in (r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices",
                         r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices"):
            try:
                cat = win32com.client.Dispatch("SAPI.SpObjectTokenCategory")
                cat.SetId(category, False)
                found = cat.EnumerateTokens()
                tokens += [found.Item(i) for i in range(found.Count)]
            except Exception:  # noqa: BLE001
                continue
        return tokens

    _LANG_WORDS = {"en-IN": "English (India)", "en-US": "English (United States)", "en-GB": "English (United Kingdom)",
                   "ta-IN": "Tamil", "hi-IN": "Hindi", "te-IN": "Telugu", "ml-IN": "Malayalam", "kn-IN": "Kannada"}

    def voices(self) -> list[str]:
        if self._voice_names is None:
            from backend.services.com import ensure_com

            ensure_com()
            try:
                self._voice_names = sorted({t.GetDescription() for t in self._voice_tokens()})
            except Exception:  # noqa: BLE001
                self._voice_names = []
        return self._voice_names

    def has_voice_for(self, language: str) -> bool:
        word = self._LANG_WORDS.get(language, language)
        return any(word in v for v in self.voices())

    @property
    def speaking(self) -> bool:
        return self._speaking.is_set()

    def speak(self, text: str, language: str = DEFAULT_LANGUAGE) -> None:
        text = " ".join(str(text).split())[:600]
        if not text:
            return
        self._speaking.set()
        if self._speaker is None or not self._speaker.is_alive():
            self._speaker = threading.Thread(target=self._speak_loop, daemon=True, name="aion-voice")
            self._speaker.start()
        self._speech.put((text, language))

    def stop_speaking(self) -> None:
        try:
            while True:
                self._speech.get_nowait()
        except queue.Empty:
            pass
        self._speech.put(None)  # purge marker: interrupts the current sentence

    def _speak_loop(self) -> None:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore

        pythoncom.CoInitialize()
        voice = win32com.client.Dispatch("SAPI.SpVoice")
        tokens = self._voice_tokens()
        svsf_async, svsf_purge = 1, 2
        while True:
            if self._speech.empty():
                self._speaking.clear()
            item = self._speech.get()
            if item is None:
                voice.Speak("", svsf_async | svsf_purge)
                continue
            self._speaking.set()
            text, language = item
            word = self._LANG_WORDS.get(language, "English (India)")
            match = next((t for t in tokens if word in t.GetDescription()), None) \
                or next((t for t in tokens if "English (India)" in t.GetDescription()), None)
            try:
                if match is not None:
                    voice.Voice = match
                voice.Speak(text, svsf_async)
                while not voice.WaitUntilDone(100):
                    pythoncom.PumpWaitingMessages()
                    if not self._speech.empty() and self._speech.queue[0] is None:
                        break
            except Exception:  # noqa: BLE001
                log.exception("Speaking failed")
