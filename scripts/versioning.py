# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Show, check and bump the integration version (NFR-MNT-004).

The integration (``appkettle``) has a Semantic Version ``MAJOR.MINOR.PATCH``
in its manifest. The library (``aioappkettle``) is versioned and released in
its own repository; the manifest pins it with ``aioappkettle==``, and the pin
must equal the installed library version. ``pin`` updates the pin to the
installed library. A bump turns the *Unreleased* changelog section into a
dated version section. Nothing is committed or tagged.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import datetime as dt
from importlib import metadata
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
LIBRARY = "aioappkettle"
MANIFEST_FILE = Path("custom_components/appkettle/manifest.json")
CHANGELOG = Path("CHANGELOG.md")
PARTS = ("major", "minor", "patch")
UNRELEASED = "## [Unreleased]"

_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
_MANIFEST_VERSION_RE = re.compile(r'("version":\s*")([^"]*)(")')
_PIN_RE = re.compile(r'("aioappkettle==)([^"]*)(")')
_HEADING_RE = re.compile(r"^## \[(?P<version>[^\]]+)\](?: - (?P<date>\S+))?\s*$", re.MULTILINE)


class VersionError(Exception):
    """Inconsistent or invalid version data."""


@dataclass(frozen=True)
class Versions:
    """Versions read from the repository."""

    library: str
    integration: str
    pin: str


def parse(version: str) -> tuple[int, int, int]:
    """Return the numeric parts of a ``MAJOR.MINOR.PATCH`` version."""
    match = _VERSION_RE.match(version)
    if match is None:
        raise VersionError(f"{version!r} is not MAJOR.MINOR.PATCH")
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def bumped(version: str, part: str) -> str:
    """Return ``version`` with ``part`` incremented and lower parts reset."""
    major, minor, patch = parse(version)
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    if part == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise VersionError(f"unknown part {part!r}")


def _single(pattern: re.Pattern[str], text: str, what: str) -> re.Match[str]:
    matches = list(pattern.finditer(text))
    if len(matches) != 1:
        raise VersionError(f"expected exactly one {what}, found {len(matches)}")
    return matches[0]


def installed_library() -> str:
    """Return the version of the installed ``aioappkettle`` distribution."""
    try:
        return metadata.version(LIBRARY)
    except metadata.PackageNotFoundError as err:
        raise VersionError(f"{LIBRARY} is not installed; run `make setup`") from err


def read_versions(root: Path = ROOT) -> Versions:
    """Read the installed library version, integration version and library pin."""
    library = installed_library()
    manifest = json.loads((root / MANIFEST_FILE).read_text())
    pins = [
        req.split("==", 1)[1]
        for req in manifest.get("requirements", [])
        if req.startswith("aioappkettle==")
    ]
    if len(pins) != 1:
        raise VersionError(f"expected one aioappkettle== requirement, found {len(pins)}")
    return Versions(library=library, integration=str(manifest.get("version")), pin=pins[0])


def release_changelog(text: str, version: str, date: dt.date) -> str:
    """Move the *Unreleased* entries into a new dated ``version`` section."""
    match = _single(re.compile(r"^## \[Unreleased\]\s*$", re.MULTILINE), text, UNRELEASED)
    following = _HEADING_RE.search(text, match.end())
    end = following.start() if following else len(text)
    body = text[match.end() : end].strip("\n")
    if not body.strip():
        raise VersionError("the Unreleased section is empty; nothing to release")
    released = f"{UNRELEASED}\n\n## [{version}] - {date.isoformat()}\n\n{body}\n"
    rest = text[end:]
    return text[: match.start()] + released + ("\n" + rest if rest else "")


def check_changelog(text: str, current: str, name: str) -> list[str]:
    """Return problems in one changelog for the component's ``current`` version."""
    problems: list[str] = []
    headings = list(_HEADING_RE.finditer(text))
    if not headings or headings[0].group("version") != "Unreleased":
        problems.append(f"{name}: the first section must be {UNRELEASED}")
    released = [h for h in headings if h.group("version") != "Unreleased"]
    previous: tuple[int, int, int] | None = None
    for heading in released:
        version, date = heading.group("version"), heading.group("date")
        try:
            numbers = parse(version)
            dt.date.fromisoformat(date or "")
        except ValueError, VersionError:
            problems.append(f"{name}: invalid heading {heading.group(0).strip()!r}")
            continue
        if previous is not None and numbers >= previous:
            problems.append(f"{name}: {version} is not below the section above it")
        previous = numbers
    if released and released[0].group("version") != current:
        problems.append(
            f"{name}: newest section {released[0].group('version')} differs from version {current}"
        )
    return problems


def check(root: Path = ROOT) -> list[str]:
    """Return every versioning problem in the repository."""
    try:
        versions = read_versions(root)
    except VersionError as err:
        return [str(err)]
    problems: list[str] = []
    try:
        parse(versions.integration)
    except VersionError as err:
        problems.append(f"integration version: {err}")
    if versions.pin != versions.library:
        problems.append(
            f"manifest pins aioappkettle=={versions.pin}, installed library is "
            f"{versions.library}; run `make version-pin` or install the pinned library"
        )
    if not (root / CHANGELOG).is_file():
        problems.append(f"{CHANGELOG}: missing")
    else:
        problems += check_changelog(
            (root / CHANGELOG).read_text(), versions.integration, str(CHANGELOG)
        )
    return problems


def bump(part: str, root: Path = ROOT, date: dt.date | None = None) -> str:
    """Bump the integration by ``part`` and release the changelog; return the new version."""
    if part not in PARTS:
        raise VersionError(f"unknown part {part!r}")
    if problems := check(root):
        raise VersionError("fix before bumping:\n  " + "\n  ".join(problems))
    new = bumped(read_versions(root).integration, part)
    today = date or dt.datetime.now().astimezone().date()
    changelog = release_changelog((root / CHANGELOG).read_text(), new, today)
    manifest = (root / MANIFEST_FILE).read_text()
    (root / CHANGELOG).write_text(changelog)
    (root / MANIFEST_FILE).write_text(_MANIFEST_VERSION_RE.sub(rf"\g<1>{new}\g<3>", manifest, 1))
    return new


def pin(root: Path = ROOT) -> str:
    """Set the manifest ``aioappkettle==`` pin to the installed library; return it."""
    versions = read_versions(root)
    parse(versions.library)
    manifest = (root / MANIFEST_FILE).read_text()
    (root / MANIFEST_FILE).write_text(_PIN_RE.sub(rf"\g<1>{versions.library}\g<3>", manifest))
    return versions.library


def show(root: Path = ROOT) -> str:
    """Return a human-readable summary of the versions."""
    versions = read_versions(root)
    return (
        f"library      aioappkettle {versions.library} (installed)\n"
        f"integration  appkettle    {versions.integration}"
        f" (requires aioappkettle=={versions.pin})"
    )


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("show", help="print the versions")
    sub.add_parser("check", help="fail on inconsistent versions or changelog")
    sub.add_parser("pin", help="pin the installed aioappkettle version in the manifest")
    bump_parser = sub.add_parser("bump", help="increment the integration version")
    bump_parser.add_argument("part", choices=PARTS)
    args = parser.parse_args(argv)

    try:
        if args.command == "show":
            sys.stdout.write(show() + "\n")
        elif args.command == "check":
            if problems := check():
                sys.stderr.write("Versioning problems:\n  " + "\n  ".join(problems) + "\n")
                return 1
            sys.stdout.write("Versions consistent.\n")
        elif args.command == "pin":
            sys.stdout.write(f"manifest pins aioappkettle=={pin()}; nothing committed.\n")
        else:
            new = bump(args.part)
            sys.stdout.write(f"integration version is now {new}; nothing committed or tagged.\n")
            sys.stdout.write(show() + "\n")
    except VersionError as err:
        sys.stderr.write(f"error: {err}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
