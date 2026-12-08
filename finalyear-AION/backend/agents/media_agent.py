"""MediaAgent: plays music and controls whatever media is playing.

* ``play_music`` plays songs saved on this PC first (the Music folder): the
  whole library shuffled, or the songs whose file/folder names match what was
  asked ("play Ilaiyaraaja", "play believer"). The songs are handed to the
  default music app as a playlist. When nothing on the PC matches and the plan
  allows it (``fallback_url``, a YouTube search the security gate has checked),
  the best YouTube result is opened in the default browser instead.
* ``play_youtube`` plays a song or video on YouTube directly.
* ``media_control`` presses the keyboard media keys (play/pause, next,
  previous, stop), so it works with Spotify, YouTube in a browser, Media
  Player and most other players.

Nothing is downloaded and no files are changed; the playlist is written to
AION's temporary folder.
"""

from __future__ import annotations

import ctypes
import os
import random
import re
import tempfile
import webbrowser
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote_plus, urlparse

import httpx

from backend.agents.base_agent import BaseAgent

AUDIO_EXTENSIONS = {".mp3", ".m4a", ".aac", ".wav", ".flac", ".wma", ".ogg", ".opus"}
_MAX_SCAN = 20_000
_MAX_PLAYLIST = 300

# Virtual-key codes of the media keys.
_MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}
_KEYEVENTF_KEYUP = 0x0002

_STOPWORDS = {"the", "a", "an", "song", "songs", "music", "track", "tracks", "by", "of", "some", "my", "me",
              "play", "please", "from", "on", "in", "and", "to", "for", "all"}


def youtube_search_url(query: str) -> str:
    return f"https://www.youtube.com/results?search_query={quote_plus(query.strip())}"


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[\w']+", text.lower()) if t not in _STOPWORDS]


def press_media_key(vk: int) -> None:
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, _KEYEVENTF_KEYUP, 0)


class MediaAgent(BaseAgent):
    """Plays songs from your PC or YouTube and controls playback (play, pause, next, previous)."""

    name = "MediaAgent"
    EXECUTABLE_ACTIONS = frozenset({"play_music", "play_youtube", "media_control"})

    def __init__(
        self,
        launcher: Callable[[str], None] | None = None,
        browser: Callable[[str], Any] | None = None,
        key_press: Callable[[int], None] | None = None,
        fetch: Callable[[str], str] | None = None,
    ) -> None:
        # Injectable so tests never start a real player, browser or key press.
        self._launch = launcher or os.startfile  # type: ignore[attr-defined]
        self._browse = browser or webbrowser.open
        self._key = key_press or press_media_key
        self._fetch = fetch or self._http_get

    # ------------------------------------------------------------- library
    @staticmethod
    def default_music_folder() -> str:
        return str(Path.home() / "Music")

    @staticmethod
    def scan(directory: str) -> list[Path]:
        root = Path(directory)
        if not root.is_dir():
            return []
        songs: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for name in filenames:
                if Path(name).suffix.lower() in AUDIO_EXTENSIONS:
                    songs.append(Path(dirpath) / name)
                    if len(songs) >= _MAX_SCAN:
                        return songs
        return songs

    @staticmethod
    def match(songs: list[Path], query: str, root: str) -> list[Path]:
        """Songs whose name or folder (artist/album) contains every word asked for;
        otherwise the songs that contain the most of them."""
        words = _tokens(query)
        if not words:
            return songs
        scored = []
        for song in songs:
            try:
                rel = song.relative_to(root)
            except ValueError:
                rel = song
            hay = " ".join(_tokens(" ".join(rel.with_suffix("").parts)))
            hits = sum(1 for w in words if w in hay)
            if hits:
                scored.append((hits, song))
        if not scored:
            return []
        best = max(h for h, _ in scored)
        if best < max(1, (len(words) + 1) // 2):  # too weak: fewer than half the words
            return []
        return [s for h, s in sorted(scored, key=lambda x: (-x[0], str(x[1]).lower())) if h == best]

    def _write_playlist(self, songs: list[Path]) -> Path:
        folder = Path(tempfile.gettempdir()) / "AION"
        folder.mkdir(parents=True, exist_ok=True)
        playlist = folder / "now-playing.m3u"
        lines = ["#EXTM3U"] + [str(s) for s in songs[:_MAX_PLAYLIST]]
        playlist.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return playlist

    # ------------------------------------------------------------- YouTube
    @staticmethod
    def _http_get(url: str) -> str:
        r = httpx.get(url, timeout=8, follow_redirects=True,
                      headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                               "Accept-Language": "en"})
        r.raise_for_status()
        return r.text

    def _first_video(self, query: str) -> str | None:
        """The first video id on the YouTube results page. The page is only searched
        for an 11-character id; nothing from it is followed or executed."""
        try:
            page = self._fetch(youtube_search_url(query))
        except Exception:  # noqa: BLE001 - offline / blocked: fall back to the results page
            return None
        m = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', page)
        return m.group(1) if m else None

    def _open_youtube(self, query: str) -> dict[str, Any]:
        video = self._first_video(query)
        url = f"https://www.youtube.com/watch?v={video}" if video else youtube_search_url(query)
        self._browse(url)
        return {
            "action": "play_youtube",
            "status": "COMPLETED",
            "message": (f"Playing \"{query}\" on YouTube in your browser." if video
                        else f"Opened YouTube results for \"{query}\" in your browser."),
            "source": "youtube",
            "query": query,
            "url": url,
        }

    # ------------------------------------------------------------- actions
    def play_music(self, query: str = "", directory: str | None = None, fallback_url: str | None = None,
                   shuffle: bool | None = None) -> dict[str, Any]:
        folder = directory or self.default_music_folder()
        songs = self.scan(folder)
        chosen = self.match(songs, query, folder) if query.strip() else list(songs)
        if chosen:
            if shuffle if shuffle is not None else not query.strip():
                random.shuffle(chosen)
            playlist = self._write_playlist(chosen)
            self._launch(str(playlist))
            first = chosen[0]
            what = f"\"{query}\"" if query.strip() else "your music"
            return {
                "action": "play_music",
                "status": "COMPLETED",
                "message": f"Playing {what}: {len(chosen)} song(s) from {Path(folder).name}, starting with {first.stem}.",
                "source": "local",
                "query": query,
                "now_playing": first.stem,
                "songs": [s.stem for s in chosen[:20]],
                "count": len(chosen),
                "directory": folder,
            }
        if fallback_url and query.strip():
            parsed = urlparse(fallback_url)
            if parsed.scheme == "https" and parsed.hostname in {"www.youtube.com", "youtube.com", "m.youtube.com"}:
                result = self._open_youtube(query)
                result["action"] = "play_music"
                result["message"] = f"No song matching \"{query}\" is saved on this PC. " + result["message"]
                return result
        where = Path(folder).name or folder
        hint = ("" if songs else f" Your {where} folder has no songs yet.")
        return {
            "action": "play_music",
            "status": "FAILED",
            "message": (f"I couldn't find \"{query}\" in {where}." if query.strip() else f"No songs found in {where}.")
                       + hint + " Say \"play <song> on YouTube\" to play it online.",
            "error": "No matching songs",
            "source": "local",
            "query": query,
            "count": 0,
            "directory": folder,
        }

    def play_youtube(self, query: str) -> dict[str, Any]:
        if not query.strip():
            raise ValueError("Say what to play, for example \"play lofi music on YouTube\".")
        return self._open_youtube(query)

    def media_control(self, command: str) -> dict[str, Any]:
        command = command.lower().strip()
        if command not in _MEDIA_KEYS:
            raise ValueError(f"Unknown media command '{command}'. Use play_pause, next, previous or stop.")
        self._key(_MEDIA_KEYS[command])
        words = {"play_pause": "Play/pause", "next": "Next track", "previous": "Previous track", "stop": "Stop"}
        return {"action": "media_control", "status": "COMPLETED", "command": command,
                "message": f"{words[command]} sent to the music player."}

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)
