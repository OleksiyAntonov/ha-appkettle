# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Build a development bundle of the integration for manual testing (NFR-CMP-005).

Home Assistant installs the ``requirements`` declared in ``manifest.json``
from PyPI, so a plain copy can only test a library version that is already
published. This script copies the integration and embeds the installed
library (the sibling ``aioappkettle`` checkout in development, which may be
unreleased) as the ``appkettle.aioappkettle`` subpackage: integration imports
are rewritten to relative imports and the bundled manifest declares no
requirements. Its version gets the SemVer build suffix ``+dev`` (for example
``0.1.0+dev``) so that Home Assistant shows it apart from a release. The
source tree stays unchanged.

The bundle is built locally for testing only and must never be published as
a release.

Example::

    python3 scripts/build_dev_bundle.py --output dist/dev-bundle
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import sys

import aioappkettle

ROOT = Path(__file__).resolve().parent.parent
INTEGRATION_DIR = ROOT / "custom_components" / "appkettle"
LIBRARY_DIR = Path(aioappkettle.__file__).resolve().parent
DEFAULT_OUTPUT = ROOT / "dist" / "dev-bundle"
LIBRARY = "aioappkettle"
DEV_SUFFIX = "+dev"
_IMPORT = re.compile(rf"^(\s*)from {LIBRARY}(\.[\w.]+)?( import )", re.MULTILINE)
_IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc")
# The requirements manifest is library traceability data, not runtime code.
_LIBRARY_IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "requirements.json")


def rewrite_imports(source: str) -> str:
    """Turn absolute library imports into imports of the embedded subpackage."""
    return _IMPORT.sub(rf"\1from .{LIBRARY}\2\3", source)


def build(
    output: Path,
    integration_dir: Path = INTEGRATION_DIR,
    library_dir: Path = LIBRARY_DIR,
) -> Path:
    """Write the bundle to ``output`` and return the bundled integration folder."""
    target = output / "custom_components" / "appkettle"
    if output.exists():
        shutil.rmtree(output)
    shutil.copytree(integration_dir, target, ignore=_IGNORE)
    shutil.copytree(library_dir, target / LIBRARY, ignore=_LIBRARY_IGNORE)

    for module in target.glob("*.py"):
        source = module.read_text(encoding="utf-8")
        rewritten = rewrite_imports(source)
        if rewritten != source:
            module.write_text(rewritten, encoding="utf-8")

    manifest_path = target / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["version"] = f"{manifest['version']}{DEV_SUFFIX}"
    manifest["requirements"] = []
    manifest["loggers"] = [f"custom_components.appkettle.{LIBRARY}"]
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    leftovers = [
        str(path.relative_to(output))
        for path in target.glob("*.py")
        if re.search(
            rf"^\s*(from|import) {LIBRARY}\b", path.read_text(encoding="utf-8"), re.MULTILINE
        )
    ]
    if leftovers:
        msg = f"absolute {LIBRARY} imports left in: {', '.join(leftovers)}"
        raise RuntimeError(msg)
    return target


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--output", type=Path, default=DEFAULT_OUTPUT, help="bundle folder (replaced)"
    )
    args = parser.parse_args(argv)
    target = build(args.output)
    print(f"Bundle written to {target}")  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
