# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Capture raw AppKettle discovery replies for protocol verification (OP-2).

Run this manually on the Home Assistant host, with the owner's approval
(SR-009), while the kettle is in a known state. It sends only the read-only
discovery probe (SR-012) to UDP port 15103 and prints every reply as one JSON
line. No TCP connection is opened and no command is sent.

Identifiers (IMEI, Wi-Fi name, router details) are masked unless
``--show-identifiers`` is given. Never commit captures to the repository
(NFR-SEC-003).

Example::

    python3 capture_discovery.py --interface eth0 --host 192.0.2.20 --label on-base-idle
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import socket
import sys
import time
from typing import Any

DISCOVERY_PORT = 15103
PROBE_PREFIX = b"Probe#"
REDACTED = "**REDACTED**"
_MASKED_JSON_KEYS = ("AP_ssid", "devRouter")
_KEEP_IMEI_DIGITS = 4
_DARWIN_IP_BOUND_IF = 25  # Darwin <netinet/in.h>; not exported by Python.


def build_probe(now: datetime) -> bytes:
    """Build the same probe as ``aioappkettle.discovery.build_probe``."""
    return f"Probe#{now.strftime('%Y-%m-%d-%H-%M-%S')}-1".encode()


def mask_text(text: str) -> str:
    """Mask the IMEI and Wi-Fi/router values in a decoded reply."""
    parts = text.split("#")
    imei = parts[0]
    if len(imei) > _KEEP_IMEI_DIGITS:
        # Keep separators such as "-" so that the identifier format stays visible.
        head = "".join("0" if char.isalnum() else char for char in imei[:-_KEEP_IMEI_DIGITS])
        text = text.replace(imei, head + imei[-_KEEP_IMEI_DIGITS:])
    if len(parts) > 6:  # noqa: PLR2004 - JSON is the seventh field
        try:
            details = json.loads("#".join(parts[6:]))
        except ValueError:
            return text
        if isinstance(details, dict):
            for key in _MASKED_JSON_KEYS:
                value = details.get(key)
                if isinstance(value, str) and value:
                    text = text.replace(value, REDACTED)
                elif value is not None:
                    text = text.replace(json.dumps(value, separators=(",", ":")), f'"{REDACTED}"')
    return text


def build_record(
    payload: bytes,
    sender: tuple[str, int],
    *,
    label: str,
    local_port: int,
    show_identifiers: bool,
) -> dict[str, Any]:
    """Describe one received datagram; masking applies to text and hex alike."""
    try:
        text: str | None = payload.decode("ascii")
    except UnicodeDecodeError:
        text = None
    if text is not None and not show_identifiers:
        text = mask_text(text)
        payload = text.encode("ascii", "replace")
    elif text is None and not show_identifiers:
        payload = b""
    record: dict[str, Any] = {
        "time": datetime.now().astimezone().isoformat(timespec="seconds"),
        "label": label,
        "sender": sender[0] if show_identifiers else REDACTED,
        "sender_port": sender[1],
        "local_port": local_port,
        "length": len(payload) if text is not None else None,
        "text": text,
        "hex": payload.hex(" ") if payload else None,
    }
    if text is None and not show_identifiers:
        record["note"] = "binary reply hidden; rerun with --show-identifiers"
    if text is not None:
        parts = text.split("#")
        record["fields"] = parts[:6]
        record["details"] = "#".join(parts[6:]) or None
    return record


def _bind_to_interface(sock: socket.socket, interface: str) -> None:
    index = socket.if_nametoindex(interface)
    if sys.platform == "linux" and hasattr(socket, "SO_BINDTODEVICE"):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, interface.encode() + b"\0")
    elif sys.platform == "darwin":
        sock.setsockopt(socket.IPPROTO_IP, _DARWIN_IP_BOUND_IF, index)
    else:
        raise OSError("interface-bound discovery capture is supported only on Linux and macOS")


def _open_socket(interface: str, broadcast: bool) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        _bind_to_interface(sock, interface)
        if broadcast:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        # A unicast bind would miss broadcast replies. The kernel has already
        # restricted this socket to the explicitly selected interface.
        sock.bind(("0.0.0.0", DISCOVERY_PORT))  # noqa: S104
    except OSError:
        sock.close()
        raise
    return sock


def capture(args: argparse.Namespace) -> int:
    """Send probes and print replies; return the number of replies."""
    target = args.broadcast or args.host
    sock = _open_socket(args.interface, bool(args.broadcast))
    replies = 0
    try:
        for attempt in range(args.repeat):
            if attempt:
                time.sleep(args.interval)
            sock.sendto(build_probe(datetime.now().astimezone()), (target, DISCOVERY_PORT))
            deadline = time.monotonic() + args.listen
            while (remaining := deadline - time.monotonic()) > 0:
                sock.settimeout(remaining)
                try:
                    payload, sender = sock.recvfrom(4096)
                except TimeoutError:
                    break
                if payload.startswith(PROBE_PREFIX):
                    continue
                if args.host and sender[0] != args.host:
                    continue
                record = build_record(
                    payload,
                    sender,
                    label=args.label,
                    local_port=DISCOVERY_PORT,
                    show_identifiers=args.show_identifiers,
                )
                print(json.dumps(record, ensure_ascii=False), flush=True)  # noqa: T201
                replies += 1
    finally:
        sock.close()
    print(f"{replies} replies captured", file=sys.stderr)  # noqa: T201
    return replies


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and run the capture."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--host", help="kettle IPv4 address (unicast probe)")
    target.add_argument("--broadcast", help="broadcast address, for example 192.0.2.255")
    parser.add_argument("--interface", required=True, help="kettle-facing interface")
    parser.add_argument("--label", required=True, help="kettle state, for example on-base-idle")
    parser.add_argument("--repeat", type=int, default=1, help="number of probes (default 1)")
    parser.add_argument("--interval", type=float, default=10, help="seconds between probes")
    parser.add_argument("--listen", type=float, default=5, help="seconds to wait for replies")
    parser.add_argument(
        "--show-identifiers", action="store_true", help="do not mask IMEI, address and Wi-Fi"
    )
    args = parser.parse_args(argv)
    if args.repeat < 1 or args.interval < 0 or args.listen <= 0:
        parser.error("--repeat must be >= 1, --interval >= 0 and --listen > 0")
    try:
        return 0 if capture(args) else 1
    except OSError as exc:
        parser.exit(1, f"Discovery capture on {args.interface} (UDP {DISCOVERY_PORT}): {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
