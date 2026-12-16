# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Record what the kettle sends on an open TCP session (OP-8).

Run this manually on the Home Assistant host, with the owner's approval
(SR-009). It opens one connection to TCP port 6002, sends ``KeepConnect`` and,
unless ``--no-status`` is given, one read-only status request (Across API 36).
It then only listens for ``--duration`` seconds and prints every received
frame as one JSON line, with the time since the connection was opened, and
with ``--output`` also appends it to a file. A final line states whether the
time ran out or the kettle closed the connection. No
command is sent (SR-012), so the kettle state changes only when the owner
operates it by hand.

The kettle accepts a single local client: disable the integration entry
first. The IMEI is masked unless ``--show-identifiers`` is given. Never commit
captures to the repository (NFR-SEC-003).

Example::

    python3 capture_session.py --host 192.0.2.20 --imei GD0-12345-0000 --label boil \
        --duration 300 --output boil.jsonl
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import socket
import sys
import time
from typing import Any, TextIO

SESSION_PORT = 6002
KEEP_CONNECT = b"##000bKeepConnect&&"
FRAME_PREFIX = b"##00"
FRAME_SUFFIX = b"&&"
APP_CMD_ACROSS = "62"
API_GET_STATUS = "36"
ACK_OK = 0xC8
REDACTED = "**REDACTED**"
_HEAD = 0xAA
_STUFF = 0x55
_STATUS_LENGTH = 10
_MIN_ACROSS = 16
_KEEP_IMEI_DIGITS = 4
_STATES = {0: "off_base", 1: "needs_reseat", 2: "standby", 3: "ready", 4: "heating", 5: "keep_warm"}


def build_across(api: str, serial: int) -> str:
    """Build the same request as ``aioappkettle.across.build_across`` without content."""
    message = bytes(8) + bytes([serial, int(api, 16)]) + bytes(2)
    stuffed = ((len(message) + 1).to_bytes(2, "big") + message).replace(
        bytes([_HEAD]), bytes([_HEAD, _STUFF])
    )
    check = bytes([(sum(stuffed) ^ 0xFF) & 0xFF]).replace(bytes([_HEAD]), bytes([_HEAD, _STUFF]))
    return (bytes([_HEAD]) + stuffed + check).hex().upper()


def build_status_request(imei: str, serial: int = 1) -> bytes:
    """Return the framed read-only status request (API 36)."""
    payload = {
        "app_cmd": APP_CMD_ACROSS,
        "imei": imei,
        "SubDev": "",
        "data2": build_across(API_GET_STATUS, serial),
    }
    body = json.dumps(payload, separators=(",", ":")).encode()
    return FRAME_PREFIX + f"{len(body):02x}".encode() + body + FRAME_SUFFIX


def split_frames(buffer: bytes) -> tuple[list[bytes], bytes]:
    """Split a receive buffer into complete frames and the unfinished rest."""
    frames: list[bytes] = []
    while (start := buffer.find(FRAME_PREFIX)) >= 0:
        end = buffer.find(FRAME_SUFFIX, start + len(FRAME_PREFIX))
        if end < 0:
            return frames, buffer[start:]
        frames.append(buffer[start : end + len(FRAME_SUFFIX)])
        buffer = buffer[end + len(FRAME_SUFFIX) :]
    return frames, b""


def mask_imei(imei: str) -> str:
    """Replace all but the last four characters, keeping separators visible."""
    head = imei[:-_KEEP_IMEI_DIGITS]
    return "".join("0" if char.isalnum() else char for char in head) + imei[-_KEEP_IMEI_DIGITS:]


def decode_across(text: str) -> dict[str, Any] | None:
    """Return serial, API, content and, for status data, the decoded fields."""
    try:
        raw = bytes.fromhex(text)
    except ValueError:
        return None
    if not raw or raw[0] != _HEAD:
        return None
    data = bytes([_HEAD]) + raw[1:].replace(bytes([_HEAD, _STUFF]), bytes([_HEAD]))
    if len(data) < _MIN_ACROSS:
        return None
    content = data[15:-1]
    result: dict[str, Any] = {
        "serial": data[11],
        "api": f"{data[12]:02X}",
        "content": content.hex(" "),
    }
    status = content[1:] if len(content) == _STATUS_LENGTH + 1 and content[0] == ACK_OK else content
    if result["api"] == API_GET_STATUS and len(status) >= _STATUS_LENGTH - 2:
        result["status"] = {
            "state": _STATES.get(status[1], f"unknown({status[1]})"),
            "keep_warm_s": int.from_bytes(status[2:4], "big"),
            "temperature_c": status[4],
            "target_c": status[5],
            "water_level_raw": int.from_bytes(status[6:8], "big"),
        }
    return result


def build_record(
    frame: bytes, *, label: str, elapsed: float, imei: str, show_identifiers: bool
) -> dict[str, Any]:
    """Describe one received frame; the IMEI is masked unless requested."""
    text = frame.decode("ascii", "replace")
    if not show_identifiers:
        text = text.replace(imei, mask_imei(imei))
    record: dict[str, Any] = {
        "time": datetime.now().astimezone().isoformat(timespec="seconds"),
        "elapsed_s": round(elapsed, 2),
        "label": label,
        "frame": text,
    }
    try:
        payload = json.loads(frame[len(FRAME_PREFIX) + 2 : -len(FRAME_SUFFIX)])
    except ValueError:
        return record
    if isinstance(payload, dict):
        record["app_cmd"] = payload.get("app_cmd")
        data3 = payload.get("data3")
        if isinstance(data3, str):
            record["across"] = decode_across(data3)
    return record


def _emit(record: dict[str, Any], output: TextIO | None) -> None:
    line = json.dumps(record, ensure_ascii=False)
    print(line, flush=True)  # noqa: T201
    if output is not None:
        output.write(line + "\n")
        output.flush()


def capture(args: argparse.Namespace, output: TextIO | None = None) -> int:
    """Open the session, send the read-only requests and emit every frame.

    The last line records why the capture ended: ``timeout`` after
    ``--duration`` or ``closed`` when the kettle closed the connection.
    """
    started = time.monotonic()
    frames = 0
    buffer = b""
    end = "timeout"
    with socket.create_connection((args.host, SESSION_PORT), timeout=args.connect_timeout) as sock:
        sock.sendall(KEEP_CONNECT)
        if args.status:
            sock.sendall(build_status_request(args.imei))
        deadline = started + args.duration
        while (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            try:
                chunk = sock.recv(4096)
            except TimeoutError:
                break
            if not chunk:
                end = "closed"
                break
            complete, buffer = split_frames(buffer + chunk)
            for frame in complete:
                record = build_record(
                    frame,
                    label=args.label,
                    elapsed=time.monotonic() - started,
                    imei=args.imei,
                    show_identifiers=args.show_identifiers,
                )
                _emit(record, output)
                frames += 1
    _emit(
        {
            "time": datetime.now().astimezone().isoformat(timespec="seconds"),
            "elapsed_s": round(time.monotonic() - started, 2),
            "label": args.label,
            "end": end,
            "frames": frames,
        },
        output,
    )
    return frames


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and run the capture."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--host", required=True, help="kettle IPv4 address")
    parser.add_argument("--imei", required=True, help="device ID from the discovery reply")
    parser.add_argument("--label", required=True, help="what the owner does, for example boil")
    parser.add_argument("--duration", type=float, default=120, help="seconds to listen")
    parser.add_argument("--connect-timeout", type=float, default=10, help="seconds to connect")
    parser.add_argument(
        "--no-status", dest="status", action="store_false", help="send only KeepConnect"
    )
    parser.add_argument("--show-identifiers", action="store_true", help="do not mask the IMEI")
    parser.add_argument("--output", help="also append every JSON line to this file")
    args = parser.parse_args(argv)
    if args.duration <= 0 or args.connect_timeout <= 0 or not args.imei:
        parser.error("--duration and --connect-timeout must be > 0 and --imei non-empty")
    try:
        if args.output:
            with open(args.output, "a", encoding="utf-8") as output:  # noqa: PTH123
                return 0 if capture(args, output) else 1
        return 0 if capture(args) else 1
    except OSError as err:
        print(f"cannot use {args.host}:{SESSION_PORT}: {err}", file=sys.stderr)  # noqa: T201
        return 2


if __name__ == "__main__":
    sys.exit(main())
