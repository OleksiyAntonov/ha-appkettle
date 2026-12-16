# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Catalog metadata and brand assets (NFR-CMP-004)."""

from __future__ import annotations

import json
from pathlib import Path
import struct

import pytest

INTEGRATION_DIR = Path(__file__).parents[3] / "custom_components" / "appkettle"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _png_size(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    assert header[:8] == PNG_SIGNATURE
    assert header[12:16] == b"IHDR"
    return struct.unpack(">II", header[16:24])


@pytest.mark.parametrize(
    ("name", "size"),
    [
        ("icon.png", 256),
        ("icon@2x.png", 512),
        ("dark_icon.png", 256),
        ("dark_icon@2x.png", 512),
    ],
)
def test_brand_icons(name: str, size: int) -> None:
    assert _png_size(INTEGRATION_DIR / "brand" / name) == (size, size)


def test_manifest_catalog_fields() -> None:
    manifest = json.loads((INTEGRATION_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["categories"] == ["appliances_cleaning.cooking"]
    assert manifest["connectivity"] == ["network"]
