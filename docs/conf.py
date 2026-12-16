# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Sphinx configuration for the AppKettle documentation site."""

from __future__ import annotations

import json
from pathlib import Path
import sys

__version__ = json.loads(
    (Path(__file__).parent.parent / "custom_components/appkettle/manifest.json").read_text("utf-8")
)["version"]

sys.path.insert(0, str(Path(__file__).parent / "_ext"))

project = "AppKettle for Home Assistant"
author = "Oleksiy Antonov"
copyright = "2026, Oleksiy Antonov"  # noqa: A001
release = __version__
version = __version__

extensions = [
    "myst_parser",
    "sphinxcontrib.mermaid",
    "reqlinks",
]

# Library-owned requirements are defined in the aioappkettle documentation.
_LIBRARY_DOCS = "https://oleksiyantonov.github.io/aioappkettle/requirements"
reqlinks_external = {
    "FR-LIB-": f"{_LIBRARY_DOCS}/functional.html",
    "NFR-PERF-002": f"{_LIBRARY_DOCS}/non-functional.html",
}

source_suffix = {".md": "markdown"}
root_doc = "index"
exclude_patterns = ["_build", "diagrams"]

myst_heading_anchors = 3
myst_fence_as_directive = ["mermaid"]

html_theme = "furo"
html_title = f"{project} v{release}"
html_show_sourcelink = False
html_copy_source = False
html_static_path = ["_static"]
html_css_files = ["custom.css"]
