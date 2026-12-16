# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for the version tool (NFR-MNT-004)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import re
import shutil

import pytest

from scripts import versioning

DATE = dt.date(2026, 12, 12)
LIBRARY = "0.1.0"
VERSION = "0.1.0"


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Copy the manifest and write a changelog for a fixed version into a temporary repository."""
    (tmp_path / versioning.MANIFEST_FILE).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(versioning.ROOT / versioning.MANIFEST_FILE, tmp_path / versioning.MANIFEST_FILE)
    (tmp_path / versioning.CHANGELOG).write_text(
        "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- Example change.\n\n"
        f"## [{VERSION}] - 2026-01-01\n\n### Added\n\n- Initial release.\n"
    )
    # Decouple the tests from the real versions, which change with each release.
    manifest = tmp_path / versioning.MANIFEST_FILE
    text = re.sub(r'"aioappkettle==[^"]*"', f'"aioappkettle=={LIBRARY}"', manifest.read_text())
    manifest.write_text(re.sub(r'"version": "[^"]*"', f'"version": "{VERSION}"', text, count=1))
    monkeypatch.setattr(versioning, "installed_library", lambda: LIBRARY)
    return tmp_path


def _manifest(repo: Path) -> dict[str, object]:
    return json.loads((repo / versioning.MANIFEST_FILE).read_text())


def test_repository_is_consistent() -> None:
    assert versioning.main(["check"]) == 0


@pytest.mark.parametrize(
    ("part", "expected"), [("major", "2.0.0"), ("minor", "1.3.0"), ("patch", "1.2.4")]
)
def test_bumped_resets_lower_parts(part: str, expected: str) -> None:
    assert versioning.bumped("1.2.3", part) == expected


@pytest.mark.parametrize("version", ["0.1.0.dev0", "1.2", "v1.2.3", "01.2.3a"])
def test_parse_rejects_non_semver(version: str) -> None:
    with pytest.raises(versioning.VersionError):
        versioning.parse(version)


def test_installed_library_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(versioning, "LIBRARY", "aioappkettle-not-installed")
    with pytest.raises(versioning.VersionError, match="not installed"):
        versioning.installed_library()


def test_bump_keeps_pin(repo: Path) -> None:
    assert versioning.bump("patch", repo, DATE) == "0.1.1"

    manifest = _manifest(repo)
    assert manifest["version"] == "0.1.1"
    assert manifest["requirements"] == ["aioappkettle==0.1.0"]
    assert "## [0.1.1] - 2026-12-12" in (repo / versioning.CHANGELOG).read_text()
    assert versioning.check(repo) == []


def test_second_bump_keeps_older_sections(repo: Path) -> None:
    log = repo / versioning.CHANGELOG
    versioning.bump("patch", repo, DATE)
    log.write_text(log.read_text().replace("## [Unreleased]\n", "## [Unreleased]\n\n- Fix.\n"))

    versioning.bump("minor", repo, DATE)

    text = log.read_text()
    assert text.index("## [0.2.0]") < text.index("- Fix.") < text.index("## [0.1.1]")
    assert versioning.check(repo) == []


def test_bump_refuses_empty_unreleased(repo: Path) -> None:
    versioning.bump("patch", repo, DATE)

    with pytest.raises(versioning.VersionError, match="empty"):
        versioning.bump("patch", repo, DATE)
    assert _manifest(repo)["version"] == "0.1.1"


def test_bump_refuses_stale_pin_and_unknown_part(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(versioning, "installed_library", lambda: "0.2.0")

    with pytest.raises(versioning.VersionError, match="pins"):
        versioning.bump("patch", repo, DATE)
    with pytest.raises(versioning.VersionError, match="unknown part"):
        versioning.bump("build", repo, DATE)


def test_pin_follows_installed_library(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(versioning, "installed_library", lambda: "0.2.0")
    assert any("installed library is 0.2.0" in p for p in versioning.check(repo))

    assert versioning.pin(repo) == "0.2.0"

    manifest = _manifest(repo)
    assert manifest["requirements"] == ["aioappkettle==0.2.0"]
    assert manifest["version"] == "0.1.0"
    assert versioning.check(repo) == []


def test_check_reports_problems(repo: Path) -> None:
    manifest = _manifest(repo)
    manifest["version"] = "0.1.0.dev0"
    (repo / versioning.MANIFEST_FILE).write_text(json.dumps(manifest))
    log = repo / versioning.CHANGELOG
    log.write_text(log.read_text().replace("## [Unreleased]\n", "## [Unreleased]\n\n## [0.0.9]\n"))

    problems = versioning.check(repo)

    assert any("integration version" in p for p in problems)
    assert any("invalid heading" in p for p in problems)
    log.unlink()
    assert any("missing" in p for p in versioning.check(repo))


def test_check_changelog_order_and_current() -> None:
    text = "## [Unreleased]\n\n## [0.1.0] - 2026-01-01\n\n## [0.2.0] - 2026-01-02\n"
    problems = versioning.check_changelog(text, "0.3.0", "log")
    assert any("not below" in p for p in problems)
    assert any("differs from version 0.3.0" in p for p in problems)
    assert versioning.check_changelog("## [0.1.0] - 2026-01-01\n", "0.1.0", "log") == [
        "log: the first section must be ## [Unreleased]"
    ]


def test_read_versions_requires_single_pin(repo: Path) -> None:
    manifest = _manifest(repo)
    manifest["requirements"] = []
    (repo / versioning.MANIFEST_FILE).write_text(json.dumps(manifest))
    assert versioning.check(repo) == ["expected one aioappkettle== requirement, found 0"]


def test_main_commands(
    monkeypatch: pytest.MonkeyPatch, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(versioning, "ROOT", repo)
    monkeypatch.setattr(versioning.bump, "__defaults__", (repo, None))
    monkeypatch.setattr(versioning.check, "__defaults__", (repo,))
    monkeypatch.setattr(versioning.show, "__defaults__", (repo,))
    monkeypatch.setattr(versioning.pin, "__defaults__", (repo,))

    assert versioning.main(["show"]) == 0
    assert "appkettle    0.1.0" in capsys.readouterr().out
    assert versioning.main(["pin"]) == 0
    assert "aioappkettle==0.1.0" in capsys.readouterr().out
    assert versioning.main(["bump", "patch"]) == 0
    assert "nothing committed or tagged" in capsys.readouterr().out
    assert versioning.main(["bump", "patch"]) == 1
    assert "empty" in capsys.readouterr().err
    (repo / versioning.CHANGELOG).unlink()
    assert versioning.main(["check"]) == 1
