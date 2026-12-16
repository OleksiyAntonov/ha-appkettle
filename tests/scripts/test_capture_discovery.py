# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for the manual discovery capture helper (OP-2, SR-012, NFR-SEC-003)."""

from __future__ import annotations

from datetime import datetime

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
        capture_discovery.main(["--host", "192.0.2.20", "--label", "x", "--repeat", "0"])
