"""Bounded, fail-closed reader for the local Fair MP UI export. No game socket."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import unquote_to_bytes

from . import policy

TAIL = 9_000_000
MAX_AGE = 90
# Standard Civ VI print format: "[123.456] Civ6FairMP: C6MP1|...".
# Do not treat names, chat messages or other mods' output as control lines.
PREFIX = re.compile(rb"^(?:\[[^]\r\n]{1,48}\]\s*)?Civ6FairMP:\s*C6MP1\|")
ERRORS = {"closed", "loading", "not_network_player", "capture_failed", "too_large"}
YIELDS = {"YIELD_" + k: "number" for k in ("FOOD", "PRODUCTION", "GOLD", "SCIENCE", "CULTURE", "FAITH")}


class Unavailable(Exception):
    """Only fixed public reason codes, never game text."""


def default_log() -> Path:
    relative = Path("Firaxis Games/Sid Meier's Civilization VI/Logs/Lua.log")
    standard = Path.home() / "AppData/Local" / relative
    preferred = Path(os.environ.get("LOCALAPPDATA", standard.parents[3])) / relative
    return standard if not preferred.exists() and standard.exists() else preferred


def latest(data: bytes) -> tuple[bytes, int]:
    """A partial or rejected new frame invalidates all older frames."""
    seq = None
    chunks = []
    error = "no_export"
    size = 0
    end = -1
    offset = 0
    for line in data.split(b"\n"):
        offset += len(line) + 1
        if b"C6MP1|" not in line:
            continue
        match = PREFIX.match(line)
        if not match:
            continue
        record = line[match.end():].rstrip(b"\r")
        fields = record.split(b"|", 3)
        kind = fields[0]
        if kind == b"X":
            code = record[2:].decode("ascii", "ignore")
            error = code if code in ERRORS else "invalid_frame"
            seq = None
            end = -1
        elif kind == b"B" and re.fullmatch(rb"B\|\d{1,12}\|[1-9]\d{0,6}", record):
            seq, size = fields[1], int(fields[2])
            end, chunks, error = -1, [], "incomplete_frame"
        elif (kind == b"D" and seq and len(fields) == 4 and fields[1] == seq
              and fields[2] == str(len(chunks) + 1).encode()
              and len(chunks) < 9000 and 1 <= len(fields[3]) <= 680):
            chunks.append(fields[3])
        elif (seq and len(chunks) and record == b"E|" + seq + b"|" + str(len(chunks)).encode()
              and offset <= len(data)):
            seq = None
            end = offset
        else:
            error, seq, end = "invalid_frame", None, -1
    if end < 0:
        raise Unavailable(error)
    wire = b"".join(chunks)
    if size > 6_000_000 or len(wire) != size or re.search(rb"%(?![a-fA-F0-9]{2})", wire):
        raise Unavailable("invalid_frame")
    return unquote_to_bytes(wire), end


def project(payload: bytes) -> dict:
    data = json.loads(payload.decode("utf-8"), object_pairs_hook=policy._unique_object,
                      parse_constant=policy._reject_constant)
    if (not isinstance(data, dict) or data.get("ok") is not True or data.get("mode") != "network"
            or type(data.get("schema")) is not int or data["schema"] != 1):
        raise policy.PolicyError()
    # A deterministic page cursor. Never a capability to submit a game action.
    snapshot = hashlib.sha256(payload).hexdigest()[:24]
    data["session"] = snapshot
    result = policy.public_player(data)
    if not all(k in data for k in ("player", "cities", "units", "tiles")):
        raise policy.PolicyError()
    w, h = (policy.integer(data[k], 1, 4096) for k in ("width", "height"))
    if w*h > 100000:
        raise policy.PolicyError()
    result.update(snapshot_id=snapshot, width=w, height=h, wrap_x=data.get("wrap_x") is True)
    tiles = policy._array(data["tiles"], w*h)
    visible, seen = [], set()
    base = {k: data[k] for k in ("session", "player_id", "turn", "active_turn")}
    for start in range(0, len(tiles), 256):
        batch = tiles[start:start+256]
        public = policy.public_map({**base, "tiles": batch})["tiles"]
        for raw, tile in zip(batch, public, strict=True):
            if not tile["visible"]:
                continue
            xy = tile["x"], tile["y"]
            if xy in seen or xy[0] >= w or xy[1] >= h:
                raise policy.PolicyError()
            seen.add(xy)
            if "yields" in raw:
                tile["yields"] = policy._project(raw["yields"], YIELDS)
            if "city" in tile:
                tile["city"] = {k: v for k, v in tile["city"].items()
                                if k in ("owner_id", "id", "name", "population", "x", "y")}
            visible.append(tile)
    result["tiles"] = visible
    if "civilizations" in data:
        contacts = []
        for c in policy._array(data["civilizations"], 64):
            if not isinstance(c, dict) or c.get("met") is not True:
                continue
            item = policy._project(c, {"id":"int", "civilization":"identifier",
                                       "leader":"identifier", "at_war":"bool"})
            policy.integer(item["id"], 0, 63)
            contacts.append(item)
        result["civilizations"] = contacts
    if "own_resources" in data:
        result["own_resources"] = [
            policy._project(v, {"id": "identifier", "amount": "number"})
            for v in policy._array(data["own_resources"], 1024)
            if isinstance(v, dict) and v.get("unlocked") is True]
    for kind in ("research", "civic"):
        if kind in data:
            result[kind] = policy.public_options(
                {**base, "kind": kind, "options": data[kind]}, kind, None)["options"]
    return result


class Reader:
    def __init__(self, path: Path):
        self.path = path
        self._signature = self._frame = self._value = None
        self._seen_at = 0.0

    def read(self) -> dict:
        try:
            with self.path.open("rb") as f:
                st = os.fstat(f.fileno())
                signature = (st.st_ino, st.st_size, st.st_mtime_ns)
                if time.time() - st.st_mtime > MAX_AGE:
                    raise Unavailable("stale_log")
                if self._signature != signature:
                    start = max(0, st.st_size - TAIL)
                    f.seek(start)
                    buf = f.read(TAIL)
                    if start:
                        # Ignore a line cut at the start of the tail.
                        cut = buf.find(b"\n")+1
                        start, buf = start+cut, buf[cut:]
                    payload, end = latest(buf)
                    frame = (st.st_ino, start+end, payload)
                    if self._frame != frame:
                        value = project(payload)
                        self._value = value
                        self._frame = frame
                        self._seen_at = time.monotonic()
                    self._signature = signature
            if self._value is None or time.monotonic()-self._seen_at > MAX_AGE:
                raise Unavailable("stale_export")
            return self._value
        except FileNotFoundError:
            raise Unavailable("log_not_found") from None
        except OSError:
            raise Unavailable("log_unreadable") from None
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
            raise Unavailable("invalid_snapshot") from None
