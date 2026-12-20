"""Monitors local Roblox Player log files to detect newly joined games."""

from __future__ import annotations

import os
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

# Matches Roblox 0.6xx / 0.7xx log lines:
# ! Joining game 'uuid' place 103216309503071 at 10.x.x.x
JOIN_PLACE_RE = re.compile(r"!\s*Joining game\s+'([^']+)'\s+place\s+(\d+)", re.IGNORECASE)
# Report game_join_loadtime: placeid:103216309503071, ..., universeid:10768894927
LOADTIME_RE = re.compile(
    r"placeid:(\d+).*?universeid:(\d+)",
    re.IGNORECASE,
)
# Matches returning to the Roblox home app / disconnecting from a game
LEAVE_GAME_RE = re.compile(
    r"(returnToLuaApp|returning from game|Client:Disconnect|ShutdownClient|leaveGame|NetworkClient:Remove)",
    re.IGNORECASE,
)


@dataclass
class RobloxGameInfo:
    place_id: str
    universe_id: str
    name: str
    description: str = ""
    creator: str = ""
    playing: int = 0
    job_id: str = ""

    @property
    def game_key(self) -> str:
        return self.universe_id or self.place_id or self.name.lower()


def parse_session_from_lines(lines: list[str]) -> tuple[str, str | None, str | None, str]:
    """Parse chronological join/leave events. Returns (state, place_id, universe_id, job_id)."""
    state = "none"
    place_id: str | None = None
    universe_id: str | None = None
    job_id = ""
    for line in lines:
        if LEAVE_GAME_RE.search(line):
            state = "left"
            place_id = None
            universe_id = None
            job_id = ""
            continue
        m_join = JOIN_PLACE_RE.search(line)
        if m_join:
            state = "joined"
            job_id = m_join.group(1)
            new_place = m_join.group(2)
            if new_place != place_id:
                universe_id = None
            place_id = new_place
        m_load = LOADTIME_RE.search(line)
        if m_load:
            state = "joined"
            place_id = m_load.group(1)
            universe_id = m_load.group(2)
    return state, place_id, universe_id, job_id


def parse_join_from_lines(lines: list[str]) -> tuple[str | None, str | None, str]:
    """Extract the most recent (place_id, universe_id, job_id) from log lines."""
    _state, place_id, universe_id, job_id = parse_session_from_lines(lines)
    return place_id, universe_id, job_id


def fetch_game_metadata(place_id: str, universe_id: str | None = None, job_id: str = "") -> RobloxGameInfo:
    """Resolve official game name & description via Roblox public web APIs."""
    session = requests.Session()
    session.headers.update({"User-Agent": "BloxBar/1.0"})

    uid = universe_id
    if not uid and place_id:
        try:
            r = session.get(
                f"https://apis.roblox.com/universes/v1/places/{place_id}/universe",
                timeout=6,
            )
            if r.ok:
                data = r.json()
                if data.get("universeId"):
                    uid = str(data["universeId"])
        except Exception:
            pass

    if uid:
        try:
            r = session.get(
                f"https://games.roblox.com/v1/games?universeIds={uid}",
                timeout=6,
            )
            if r.ok:
                items = r.json().get("data", [])
                if items:
                    g = items[0]
                    return RobloxGameInfo(
                        place_id=place_id or str(g.get("rootPlaceId", "")),
                        universe_id=str(uid),
                        name=g.get("name") or f"Place {place_id}",
                        description=g.get("description") or "",
                        creator=(g.get("creator") or {}).get("name", ""),
                        playing=int(g.get("playing") or 0),
                        job_id=job_id,
                    )
        except Exception:
            pass

    return RobloxGameInfo(
        place_id=place_id,
        universe_id=uid or "",
        name=f"Roblox Place #{place_id}",
        job_id=job_id,
    )


class RobloxLogWatcher:
    """Background watcher that tails %LocalAppData%\\Roblox\\logs for game joins."""

    def __init__(
        self,
        on_game_joined: Callable[[RobloxGameInfo], None],
        on_game_left: Callable[[], None] | None = None,
        logs_dir: Path | None = None,
        poll_interval: float = 1.5,
    ) -> None:
        self._on_game_joined = on_game_joined
        self._on_game_left = on_game_left
        default_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Roblox" / "logs"
        self.logs_dir = logs_dir or default_dir
        self.poll_interval = poll_interval
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._active_log: Path | None = None
        self._file_offset: int = 0
        self._last_place_id: str | None = None
        self._last_universe_id: str | None = None
        self.current_game: RobloxGameInfo | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="RobloxLogWatcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2.0)

    def _find_latest_player_log(self) -> Path | None:
        if not self.logs_dir.exists():
            return None
        candidates: list[Path] = []
        try:
            for p in self.logs_dir.iterdir():
                if not p.is_file() or p.suffix.lower() != ".log":
                    continue
                lname = p.name.lower()
                if "crashhandler" in lname:
                    continue
                if "_player_" in lname or "player" in lname:
                    candidates.append(p)
        except OSError:
            return None
        if not candidates:
            return None
        return max(candidates, key=lambda p: p.stat().st_mtime)

    def _read_chunk(self, path: Path, initial: bool) -> list[str]:
        try:
            size = path.stat().st_size
            with path.open("rb") as f:
                if initial:
                    # Read up to last 3 MB so we catch current session quickly
                    start_pos = max(0, size - 3 * 1024 * 1024)
                    f.seek(start_pos)
                else:
                    if size < self._file_offset:
                        self._file_offset = 0
                    f.seek(self._file_offset)
                raw = f.read()
                self._file_offset = f.tell()
            return raw.decode("utf-8", errors="ignore").splitlines()
        except OSError:
            return []

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            latest = self._find_latest_player_log()
            if latest:
                switched = latest != self._active_log
                if switched:
                    self._active_log = latest
                    self._file_offset = 0
                lines = self._read_chunk(latest, initial=switched)
                if lines:
                    state, place_id, universe_id, job_id = parse_session_from_lines(lines)
                    if state == "left":
                        if self._last_place_id is not None or self.current_game is not None:
                            self._last_place_id = None
                            self._last_universe_id = None
                            self.current_game = None
                            if self._on_game_left:
                                try:
                                    self._on_game_left()
                                except Exception:
                                    pass
                    elif state == "joined" and place_id and (
                        place_id != self._last_place_id
                        or (universe_id and universe_id != self._last_universe_id)
                    ):
                        self._last_place_id = place_id
                        if universe_id:
                            self._last_universe_id = universe_id
                        info = fetch_game_metadata(place_id, universe_id, job_id)
                        self.current_game = info
                        try:
                            self._on_game_joined(info)
                        except Exception:
                            pass
            self._stop_event.wait(self.poll_interval)
