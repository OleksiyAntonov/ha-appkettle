# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for the manual session capture helper (OP-8, SR-012, NFR-SEC-003)."""

from __future__ import annotations

import json
from pathlib import Path
import socket
import threading

import pytest

from aioappkettle.across import Api, build_across
from aioappkettle.const import APP_CMD_ACROSS, KEEP_CONNECT
from aioappkettle.frame import encode_frame
from scripts import capture_session

IMEI = "GD0-12345-abcd"
STATUS = bytes.fromhex("c8 00 04 00 00 2c 64 05 0a 00 00")


def _reply_frame(api: str, content: bytes) -> bytes:
    data3 = build_across(api, 1, content)
    return encode_frame({"app_cmd": "63", "imei": IMEI, "data3": data3})


def test_requests_match_library() -> None:
    assert capture_session.KEEP_CONNECT == KEEP_CONNECT
    assert capture_session.build_across("36", 7) == build_across(Api.GET_STATUS, 7)
    expected = encode_frame(
        {
            "app_cmd": APP_CMD_ACROSS,
            "imei": IMEI,
            "SubDev": "",
            "data2": build_across(Api.GET_STATUS, 1),
        }
    )
    assert capture_session.build_status_request(IMEI) == expected


def test_record_decodes_status_and_masks_imei() -> None:
    record = capture_session.build_record(
        _reply_frame("36", STATUS),
        label="boil",
        elapsed=1.234,
        imei=IMEI,
        show_identifiers=False,
    )
    assert IMEI not in json.dumps(record)
    assert "000-00000-abcd" in record["frame"]
    assert record["elapsed_s"] == 1.23
    assert record["across"]["api"] == "36"
    assert record["across"]["status"] == {
        "state": "heating",
        "keep_warm_s": 0,
        "temperature_c": 44,
        "target_c": 100,
        "water_level_raw": 1290,
    }


def test_record_keeps_unknown_frames() -> None:
    record = capture_session.build_record(
        KEEP_CONNECT, label="idle", elapsed=0, imei=IMEI, show_identifiers=True
    )
    assert record["frame"] == KEEP_CONNECT.decode()
    assert "across" not in record


@pytest.mark.usefixtures("socket_enabled")
def test_capture_sends_only_read_only_requests(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    server = socket.create_server(("127.0.0.1", 0))
    monkeypatch.setattr(capture_session, "SESSION_PORT", server.getsockname()[1])
    received: list[bytes] = []

    def serve() -> None:
        conn, _ = server.accept()
        with conn:
            expected = len(KEEP_CONNECT) + len(capture_session.build_status_request(IMEI))
            while sum(map(len, received)) < expected:
                received.append(conn.recv(4096))
            # Split one frame across two writes to exercise buffering.
            frame = _reply_frame("36", STATUS)
            conn.sendall(KEEP_CONNECT + frame[:10])
            conn.sendall(frame[10:])

    thread = threading.Thread(target=serve)
    thread.start()
    try:
        result = capture_session.main(
            [
                "--host",
                "127.0.0.1",
                "--imei",
                IMEI,
                "--label",
                "test",
                "--duration",
                "5",
                "--output",
                str(tmp_path / "capture.jsonl"),
            ]
        )
    finally:
        thread.join()
        server.close()
    assert result == 0
    assert b"".join(received) == KEEP_CONNECT + capture_session.build_status_request(IMEI)
    out = capsys.readouterr().out
    assert (tmp_path / "capture.jsonl").read_text(encoding="utf-8") == out
    lines = [json.loads(line) for line in out.splitlines()]
    assert [line.get("across", {}).get("api") for line in lines[:-1]] == [None, "36"]
    assert lines[-1]["end"] == "closed"
    assert lines[-1]["frames"] == 2


@pytest.mark.usefixtures("socket_enabled")
def test_unreachable_host_returns_error(monkeypatch: pytest.MonkeyPatch) -> None:
    server = socket.create_server(("127.0.0.1", 0))
    port = server.getsockname()[1]
    server.close()
    monkeypatch.setattr(capture_session, "SESSION_PORT", port)
    assert capture_session.main(["--host", "127.0.0.1", "--imei", IMEI, "--label", "x"]) == 2
