# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for the traceability matrix generator (NFR-DOC-003)."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
from typing import Any

from docutils import nodes
import pytest

from docs._ext import reqlinks
from scripts import traceability

REQUIREMENTS = Path(traceability.REQUIREMENTS_DIR)


@pytest.fixture
def req_dir(tmp_path: Path) -> Path:
    """Copy the real requirement documents into a temporary folder."""
    target = tmp_path / "requirements"
    shutil.copytree(REQUIREMENTS, target)
    return target


@pytest.fixture
def library() -> traceability.Library:
    """Return the requirements manifest of the installed library."""
    return traceability.load_library()


@pytest.fixture
def manifest_data() -> dict[str, Any]:
    """Return a mutable copy of the installed library manifest."""
    text = traceability.resources.files("aioappkettle").joinpath("requirements.json")
    data: dict[str, Any] = json.loads(text.read_text("utf-8"))
    return data


def test_committed_matrix_is_current() -> None:
    assert traceability.main(["--check"]) == 0


def test_release_gate_rejects_pending_requirements_without_writing(
    req_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    legal = req_dir / "legal.md"
    text = legal.read_text("utf-8")
    row = next(line for line in text.splitlines() if line.startswith("| NFR-LEG-001 |"))
    prefix, _, suffix = row.rsplit("|", 2)
    legal.write_text(text.replace(row, f"{prefix}| Implemented (test fixture) |{suffix}"), "utf-8")
    matrix = req_dir / traceability.MATRIX_FILE
    before = matrix.read_bytes()
    assert traceability.main(["--require-verified", "--dir", str(req_dir)]) == 1
    assert "NFR-LEG-001: Implemented (test fixture)" in capsys.readouterr().err
    assert matrix.read_bytes() == before


def test_release_gate_checks_the_pinned_library(library: traceability.Library) -> None:
    _, requirements, _ = traceability.collect(REQUIREMENTS, library)
    verified = {key: replace(req, status="Verified") for key, req in requirements.items()}
    traceability.require_verified(verified, library)
    changed = dict(library.requirements)
    changed["FR-LIB-001"] = replace(changed["FR-LIB-001"], status="Implemented")
    with pytest.raises(traceability.TraceabilityError, match="FR-LIB-001: Implemented"):
        traceability.require_verified(verified, replace(library, requirements=changed))


def test_rationale_class_only_marks_requirement_column() -> None:
    def row(*values: str) -> nodes.row:
        return nodes.row("", *(nodes.entry("", nodes.paragraph(text=value)) for value in values))

    header = row("ID", "Requirement", "Rationale")
    body = row("FR-INT-001", "Statement", "Reason")
    other_header = row("Item", "Requirement", "Rationale")
    other_body = row("Other", "Statement", "Reason")
    document = nodes.document("", "")
    document += nodes.table("", nodes.thead("", header), nodes.tbody("", body))
    document += nodes.table("", nodes.thead("", other_header), nodes.tbody("", other_body))

    reqlinks._collect(SimpleNamespace(env=SimpleNamespace(docname="test")), document)

    assert "rationale-cell" in header[2]["classes"]
    assert "rationale-cell" in body[2]["classes"]
    assert "rationale-cell" not in body[1]["classes"]
    assert "rationale-cell" not in other_body[2]["classes"]
    assert "fr-int-001" in body["ids"]


def test_expand_ids_lists_and_ranges() -> None:
    assert traceability.expand_ids("UI-001, NFR-SEC-001..003") == [
        "UI-001",
        "NFR-SEC-001",
        "NFR-SEC-002",
        "NFR-SEC-003",
    ]
    with pytest.raises(traceability.TraceabilityError):
        traceability.expand_ids("NFR-SEC-003..001")
    with pytest.raises(traceability.TraceabilityError):
        traceability.expand_ids("see design")


def test_check_detects_stale_matrix(req_dir: Path) -> None:
    matrix = req_dir / traceability.MATRIX_FILE
    matrix.write_text(matrix.read_text("utf-8") + "edited\n", "utf-8")
    assert traceability.main(["--check", "--dir", str(req_dir)]) == 1
    assert traceability.main(["--dir", str(req_dir)]) == 0
    assert traceability.main(["--check", "--dir", str(req_dir)]) == 0


def test_untraced_requirement_fails(req_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    legal = req_dir / "legal.md"
    trace_row = "| NFR-LEG-005 | `strings.json` `accept_risks` | Inspection |\n"
    legal.write_text(legal.read_text("utf-8").replace(trace_row, ""), "utf-8")
    assert traceability.main(["--check", "--dir", str(req_dir)]) == 1
    assert "NFR-LEG-005 is not traced" in capsys.readouterr().err


def test_repository_scope_is_preserved_without_owner(
    req_dir: Path, library: traceability.Library
) -> None:
    needs, requirements, _ = traceability.collect(req_dir, library)
    assert "FR-LIB-001" not in requirements
    assert "NFR-PERF-002" in library.requirements
    matrix = traceability.render(needs, requirements, library)
    assert "| Owner |" not in matrix
    assert "| Requirement | Document | Source | Status |" in matrix
    assert f"## Library requirements (`aioappkettle` {library.version})" in matrix
    assert "| FR-LIB-001 | The library shall encode" in matrix


def test_library_requirements_refine_needs(req_dir: Path, library: traceability.Library) -> None:
    stakeholder = req_dir / "stakeholder.md"
    stakeholder.write_text(
        stakeholder.read_text("utf-8").replace(
            "| ID | Need |\n| --- | --- |\n",
            "| ID | Need |\n| --- | --- |\n| STK-099 | Library-only need. |\n",
            1,
        ),
        "utf-8",
    )
    with pytest.raises(traceability.TraceabilityError, match="STK-099 is not refined"):
        traceability.collect(req_dir, library)
    first = library.requirements["FR-LIB-001"]
    refined = traceability.Library(
        library.version,
        {
            **library.requirements,
            "FR-LIB-001": traceability.LibraryRequirement(
                first.req_id, first.statement, first.status, (*first.sources, "STK-099")
            ),
        },
    )
    needs, requirements, _ = traceability.collect(req_dir, refined)
    matrix = traceability.render(needs, requirements, refined)
    assert "| STK-099 | Library-only need. | FR-LIB-001 |" in matrix


def test_unknown_library_reference_fails(req_dir: Path, library: traceability.Library) -> None:
    functional = req_dir / "functional.md"
    functional.write_text(
        functional.read_text("utf-8").replace("(FR-LIB-006)", "(FR-LIB-099)", 1), "utf-8"
    )
    with pytest.raises(
        traceability.TraceabilityError, match="unknown requirement reference FR-LIB-099"
    ):
        traceability.collect(req_dir, library)


def test_local_library_id_fails(req_dir: Path, library: traceability.Library) -> None:
    functional = req_dir / "functional.md"
    functional.write_text(
        functional.read_text("utf-8").replace("| FR-INT-001 |", "| FR-LIB-001 |", 1), "utf-8"
    )
    with pytest.raises(traceability.TraceabilityError, match="invalid ID 'FR-LIB-001'"):
        traceability.collect(req_dir, library)


def test_library_need_must_exist(req_dir: Path, manifest_data: dict[str, Any]) -> None:
    manifest_data["requirements"][0]["sources"] = ["STK-099"]
    library = traceability.parse_library(manifest_data, "0.1.0")
    with pytest.raises(traceability.TraceabilityError, match="FR-LIB-001 cites unknown STK-099"):
        traceability.collect(req_dir, library)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda data: data.update(schema=2), "schema must be 1"),
        (lambda data: data.update(package="other"), "package must be"),
        (lambda data: data.update(requirements=[]), "has no requirements"),
        (lambda data: data["requirements"].append("x"), "must be an object"),
        (lambda data: data["requirements"][0].update(id="FR-INT-001"), "invalid ID"),
        (lambda data: data["requirements"].append(dict(data["requirements"][0])), "duplicate ID"),
        (lambda data: data["requirements"][0].update(owner="Integration"), "owned by Library"),
        (lambda data: data["requirements"][0].update(requirement=""), "no requirement text"),
        (lambda data: data["requirements"][0].update(status=None), "has no status"),
        (lambda data: data["requirements"][0].update(sources=["x"]), "invalid sources"),
    ],
)
def test_invalid_manifest_fails(manifest_data: dict[str, Any], change: Any, message: str) -> None:
    change(manifest_data)
    with pytest.raises(traceability.TraceabilityError, match=message):
        traceability.parse_library(manifest_data, "0.1.0")


def test_manifest_must_be_object() -> None:
    with pytest.raises(traceability.TraceabilityError, match="JSON object"):
        traceability.parse_library([], "0.1.0")


def test_manifest_file_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    broken = tmp_path / "requirements.json"
    broken.write_text("{", "utf-8")
    assert traceability.main(["--check", "--library-manifest", str(broken)]) == 1
    assert "not valid JSON" in capsys.readouterr().err
    missing = tmp_path / "missing.json"
    assert traceability.main(["--check", "--library-manifest", str(missing)]) == 1
    assert "cannot read the aioappkettle requirements manifest" in capsys.readouterr().err


def test_duplicate_local_and_library_id_fails(
    req_dir: Path, library: traceability.Library, manifest_data: dict[str, Any]
) -> None:
    manifest_data["requirements"][0]["id"] = "NFR-PERF-001"
    duplicate = traceability.parse_library(manifest_data, library.version)
    with pytest.raises(traceability.TraceabilityError, match="defined locally and by the library"):
        traceability.collect(req_dir, duplicate)


def test_obsolete_owner_column_on_needs_fails(req_dir: Path) -> None:
    stakeholder = req_dir / "stakeholder.md"
    stakeholder.write_text(
        stakeholder.read_text("utf-8").replace("| ID | Need |", "| ID | Need | Owner |", 1),
        "utf-8",
    )
    with pytest.raises(traceability.TraceabilityError, match="stakeholder needs must omit Owner"):
        traceability.collect(req_dir, traceability.load_library())


def test_obsolete_requirement_owner_column_fails(req_dir: Path) -> None:
    functional = req_dir / "functional.md"
    functional.write_text(
        functional.read_text("utf-8").replace(
            "| ID | Requirement | Rationale | Prio | Verif. | Status | Source |",
            "| ID | Requirement | Rationale | Prio | Verif. | Status | Source | Owner |",
            1,
        ),
        "utf-8",
    )
    with pytest.raises(traceability.TraceabilityError, match="requirement table must omit Owner"):
        traceability.collect(req_dir, traceability.load_library())
