# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for the manual discovery capture helper (OP-2, SR-012, NFR-SEC-003)."""

from __future__ import annotations

from datetime import datetime
import socket
from unittest.mock import ANY, Mock, call

import pytest

from aioappkettle import build_probe
from scripts import capture_discovery

IMEI = "000000000981234"
REPLY = f'{IMEI}#a#b#V3.1#c#d#{{"AP_ssid":"example-net","devRouter":{{"ip":"x"}}}}'


def test_probe_matches_library() -> None:
    now = datetime(2026, 12, 10, 23, 5, 9)  # noqa: DTZ001
    assert capture_discovery.build_probe(now) == build_probe(now)


def test_record_masks_identifiers_in_text_and_hex() -> None:
    record = capture_discovery.build_record(
        REPLY.encode(),
        ("192.0.2.20", 15103),
        label="idle",
        local_port=15103,
        show_identifiers=False,
    )
    assert IMEI not in str(record)
    assert "example-net" not in str(record)
    assert '"ip"' not in record["text"]
    assert bytes.fromhex(record["hex"].replace(" ", "")).decode() == record["text"]
    assert record["sender"] == capture_discovery.REDACTED
    assert record["fields"][0] == "000000000001234"
    assert record["fields"][3] == "V3.1"


def test_record_masks_device_identifier_format() -> None:
    """The observed identifier format ``GD0-NNNNN-xxxx`` is masked, separators kept."""
    reply = 'GD0-98765-abcd#123456##0.4.9#&&1#0000#{"devRouter":"example-net"}'
    record = capture_discovery.build_record(
        reply.encode(),
        ("192.0.2.20", 15103),
        label="idle",
        local_port=15103,
        show_identifiers=False,
    )
    assert "98765" not in str(record)
    assert "example-net" not in str(record)
    assert record["fields"][0] == "000-00000-abcd"
    assert record["fields"][3] == "0.4.9"


def test_record_keeps_identifiers_on_request() -> None:
    record = capture_discovery.build_record(
        REPLY.encode(),
        ("192.0.2.20", 15103),
        label="idle",
        local_port=15103,
        show_identifiers=True,
    )
    assert record["text"] == REPLY
    assert record["sender"] == "192.0.2.20"


def test_binary_reply_hidden_when_masking() -> None:
    record = capture_discovery.build_record(
        b"\xff\x00",
        ("192.0.2.20", 15103),
        label="idle",
        local_port=0,
        show_identifiers=False,
    )
    assert record["hex"] is None
    assert "note" in record


def test_arguments_are_validated() -> None:
    with pytest.raises(SystemExit):
        capture_discovery.main(
            ["--interface", "eth0", "--host", "192.0.2.20", "--label", "x", "--repeat", "0"]
        )


@pytest.mark.parametrize(("platform", "mode"), [("linux", "--host"), ("darwin", "--broadcast")])
def test_capture_scopes_socket_before_sending(
    monkeypatch: pytest.MonkeyPatch, platform: str, mode: str
) -> None:
    sock = Mock(spec=socket.socket)
    sock.recvfrom.side_effect = [(REPLY.encode(), ("192.0.2.20", 15103)), TimeoutError]
    monkeypatch.setattr(capture_discovery.sys, "platform", platform)
    monkeypatch.setattr(socket, "SO_BINDTODEVICE", 25, raising=False)
    monkeypatch.setattr(socket, "if_nametoindex", lambda _: 7)
    monkeypatch.setattr(socket, "socket", Mock(return_value=sock))
    target = "192.0.2.20" if mode == "--host" else "192.0.2.255"

    assert capture_discovery.main(["--interface", "eth0", mode, target, "--label", "idle"]) == 0

    expected = (
        [call.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, b"eth0\0")]
        if platform == "linux"
        else [
            call.setsockopt(socket.IPPROTO_IP, 25, 7),
            call.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1),
        ]
    )
    expected += [call.bind(("0.0.0.0", 15103)), call.sendto(ANY, (target, 15103))]
    assert sock.mock_calls[: len(expected)] == expected
    sock.close.assert_called_once_with()


@pytest.mark.parametrize("operation", ["setsockopt", "bind"])
def test_capture_aborts_without_fallback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], operation: str
) -> None:
    sock = Mock(spec=socket.socket)
    getattr(sock, operation).side_effect = OSError("test socket error")
    monkeypatch.setattr(capture_discovery.sys, "platform", "darwin")
    monkeypatch.setattr(socket, "if_nametoindex", lambda _: 7)
    monkeypatch.setattr(socket, "socket", Mock(return_value=sock))

    with pytest.raises(SystemExit) as exc:
        capture_discovery.main(["--interface", "eth0", "--host", "192.0.2.20", "--label", "idle"])

    assert exc.value.code == 1
    assert "eth0 (UDP 15103): test socket error" in capsys.readouterr().err
    if operation == "bind":
        sock.bind.assert_called_once_with(("0.0.0.0", 15103))
    else:
        sock.bind.assert_not_called()
    sock.sendto.assert_not_called()
    sock.close.assert_called_once_with()
