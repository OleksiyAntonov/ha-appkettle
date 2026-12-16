# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for the development bundle builder (NFR-CMP-005)."""

from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
import sys

import pytest

from scripts import build_dev_bundle


def test_rewrite_imports() -> None:
    source = "from aioappkettle import A\nfrom aioappkettle.const import (\n    B,\n)\nimport os\n"
    assert build_dev_bundle.rewrite_imports(source) == (
        "from .aioappkettle import A\nfrom .aioappkettle.const import (\n    B,\n)\nimport os\n"
    )


def test_bundle_is_self_contained(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "stale.txt").write_text("old", encoding="utf-8")

    target = build_dev_bundle.build(tmp_path / "out")

    assert not (tmp_path / "out" / "stale.txt").exists()
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    source = json.loads(
        (build_dev_bundle.INTEGRATION_DIR / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["version"] == f"{source['version']}+dev"
    assert manifest["requirements"] == []
    assert manifest["loggers"] == ["custom_components.appkettle.aioappkettle"]
    assert not list(target.rglob("__pycache__"))
    assert (target / "aioappkettle" / "client.py").is_file()
    assert not (target / "aioappkettle" / "requirements.json").exists()
    for module in target.glob("*.py"):
        assert "from aioappkettle" not in module.read_text(encoding="utf-8")

    # The embedded library resolves without the top-level aioappkettle package.
    spec = importlib.util.spec_from_file_location(
        "bundled_appkettle", target / "__init__.py", submodule_search_locations=[str(target)]
    )
    assert spec is not None
    assert spec.loader is not None
    package = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "bundled_appkettle", package)
    spec.loader.exec_module(package)
    library = importlib.import_module("bundled_appkettle.aioappkettle")
    assert package.AppKettleClient is library.AppKettleClient
    assert library.AppKettleClient.__module__ == "bundled_appkettle.aioappkettle.client"


def test_main_writes_bundle(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert build_dev_bundle.main(["--output", str(tmp_path / "b")]) == 0
    assert (
        tmp_path / "b" / "custom_components" / "appkettle" / "aioappkettle" / "client.py"
    ).is_file()
    assert "Bundle written to" in capsys.readouterr().out


def test_manifest_requirement_matches_library_version() -> None:
    import aioappkettle  # noqa: PLC0415

    manifest = json.loads(
        (build_dev_bundle.INTEGRATION_DIR / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["requirements"] == [f"aioappkettle=={aioappkettle.__version__}"]
