# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""English and German must cover every user-facing string.

Covers NFR-I18N-001, FR-INT-007 (localized boil rejection advice) and UI-005.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
from typing import Any

import pytest

from custom_components.appkettle import config_flow

COMPONENT = Path(__file__).parents[3] / "custom_components" / "appkettle"


def _keys(node: Any, prefix: str = "") -> set[str]:
    if isinstance(node, dict):
        return {key for name, value in node.items() for key in _keys(value, f"{prefix}{name}.")}
    assert isinstance(node, str), prefix
    assert node.strip(), f"empty text at {prefix}"
    return {prefix.rstrip(".")}


def _load(name: str) -> Any:
    return json.loads((COMPONENT / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("language", ["en", "de"])
def test_translation_is_complete(language: str) -> None:
    assert _keys(_load(f"translations/{language}.json")) == _keys(_load("strings.json"))


@pytest.mark.parametrize("file", ["strings.json", "translations/en.json", "translations/de.json"])
def test_initial_setup_links_pairing_guide(file: str) -> None:
    config = _load(file)["config"]["step"]
    for step in ("user", "connection"):
        description = config[step]["description"]
        assert "]({pairing_guide_url})" in description
        assert "https://" not in description


FILES = ("strings.json", "translations/en.json", "translations/de.json")
SECTIONS = {"AppKettleConfigFlow": "config", "AppKettleOptionsFlow": "options"}
# Validation helpers whose string returns become ``errors["base"]`` in each flow.
ERROR_SOURCES = {"config": "_async_validate", "options": "_async_read_point"}
# Aborts raised by Home Assistant helpers rather than an explicit ``reason``.
HELPER_ABORTS = {
    "_abort_if_unique_id_configured": "already_configured",
    "async_update_reload_and_abort": "reconfigure_successful",
}
FORM_FIELDS = {
    "user": config_flow.ACKNOWLEDGE_SCHEMA,
    "connection": config_flow.CONNECTION_SCHEMA,
    "reconfigure": config_flow.RECONFIGURE_SCHEMA,
}
SHOWN_BY = ("async_show_form", "async_show_menu", "async_abort")


def _string_returns(function: ast.AST) -> set[str]:
    """Return string constants a function returns, including conditional expressions."""
    return {
        value.value
        for node in ast.walk(function)
        if isinstance(node, ast.Return) and node.value is not None
        for value in ast.walk(node.value)
        if isinstance(value, ast.Constant) and isinstance(value.value, str)
    }


def _menu_options(cls: ast.ClassDef, menu: ast.expr) -> set[str]:
    """Return menu option constants, also of a list built with ``append``."""
    if isinstance(menu, ast.List):
        return {item.value for item in menu.elts if isinstance(item, ast.Constant)}
    assert isinstance(menu, ast.Name), ast.dump(menu)
    options: set[str] = set()
    for node in ast.walk(cls):
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == menu.id
            and isinstance(node.value, ast.List)
        ):
            options |= _menu_options(cls, node.value)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "append"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == menu.id
            and isinstance(node.args[0], ast.Constant)
        ):
            options.add(node.args[0].value)
    return options


def _flow_texts() -> dict[str, dict[str, Any]]:
    """Collect every step, error, abort, menu option and placeholder from the flows."""
    tree = ast.parse((COMPONENT / "config_flow.py").read_text(encoding="utf-8"))
    module = {node.name: node for node in tree.body if isinstance(node, ast.AsyncFunctionDef)}
    found: dict[str, dict[str, Any]] = {}
    for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
        section = SECTIONS[cls.name]
        methods = {node.name: node for node in cls.body if isinstance(node, ast.AsyncFunctionDef)}
        source = module.get(ERROR_SOURCES[section]) or methods[ERROR_SOURCES[section]]
        texts: dict[str, Any] = {
            "steps": {name[11:] for name in methods if name.startswith("async_step_")},
            "errors": _string_returns(source),
            "aborts": set(),
            "menu": set(),
            "placeholders": [],
        }
        for node in ast.walk(cls):
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Subscript):
                target = node.targets[0].value
                if isinstance(target, ast.Name) and target.id == "errors":
                    value = node.value
                    if isinstance(value, ast.Constant):
                        texts["errors"].add(value.value)
                    else:
                        # Only keys returned by the validation helper may be passed on.
                        assert isinstance(value, ast.Name), ast.dump(value)
                        assert value.id == "error"
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            name = node.func.attr
            if name in HELPER_ABORTS:
                texts["aborts"].add(HELPER_ABORTS[name])
            if name not in SHOWN_BY:
                continue
            keywords = {keyword.arg: keyword.value for keyword in node.keywords}
            # User-visible text comes from translations only, never from code.
            assert not {"title", "description"} & set(keywords), name
            if name == "async_abort":
                reason = keywords["reason"]
                assert isinstance(reason, ast.Constant)
                texts["aborts"].add(reason.value)
            if (menu := keywords.get("menu_options")) is not None:
                texts["menu"] |= _menu_options(cls, menu)
            if isinstance(placeholders := keywords.get("description_placeholders"), ast.Dict):
                step = keywords["step_id"]
                steps = (
                    [step.value]
                    if isinstance(step, ast.Constant)
                    else ["empty", "fill"]  # ``_async_measure`` serves both point steps
                )
                keys = {key.value for key in placeholders.keys if isinstance(key, ast.Constant)}
                texts["placeholders"] += [(item, keys) for item in steps]
        found[section] = texts
    return found


@pytest.mark.parametrize("file", FILES)
def test_every_flow_text_is_translated(file: str) -> None:
    """UI-005: every step, error, abort and menu option shown by the flows has text."""
    translations = _load(file)
    flows = _flow_texts()
    assert flows["config"]["errors"] == {
        "acknowledgement_required",
        "invalid_host",
        "cannot_connect",
        "cannot_identify",
        "unknown",
        "wrong_device",
    }
    assert flows["options"]["errors"] == {
        "no_reading",
        "off_base",
        "not_increasing",
        "not_connected",
        "not_settled",
    }
    assert flows["options"]["aborts"] == {"not_loaded", "routed_segment"}
    assert flows["options"]["menu"] == {"calibrate", "reset", "boil_limit", "boil_limit_reset"}
    for section, texts in flows.items():
        strings = translations[section]
        assert texts["steps"] == set(strings["step"]), section
        for step in texts["steps"]:
            assert strings["step"][step].get("title") or strings["step"][step]["description"]
        for kind, key in (("errors", "error"), ("aborts", "abort")):
            assert texts[kind] <= set(strings.get(key, {})), (section, kind)
        if texts["menu"]:
            assert texts["menu"] == set(strings["step"]["init"]["menu_options"])
        supplied = dict(texts["placeholders"])
        for step in texts["steps"]:
            keys = supplied.get(step, set())
            text = " ".join(
                value for value in strings["step"][step].values() if isinstance(value, str)
            )
            # Every placeholder in the text is supplied by the flow.
            used = set(re.findall(r"{(\w+)}", text))
            assert used <= keys, (section, step)
            assert bool(used) == bool(keys), (section, step)
    config = translations["config"]["step"]
    for step, form in FORM_FIELDS.items():
        assert {str(key) for key in form.schema} == set(config[step]["data"]), step
    assert set(config["pick"]["data"]) == {config_flow.CONF_KETTLE}


@pytest.mark.parametrize("file", FILES)
def test_boil_rejection_advice_is_localized(file: str) -> None:
    """FR-INT-007: the advice is translated and names no undocumented reason."""
    message = _load(file)["exceptions"]["boil_rejected"]["message"]
    assert set(re.findall(r"{(\w+)}", message)) == {"reply"}
    assert "{reply}" in message
    # Advice only: the undecoded reply code is never presented as a known cause.
    if file.endswith("de.json"):
        assert "Sockel" in message
        assert "MAX-Markierung" in message
        assert "nicht entschlüsselt" in message
    else:
        assert "seated correctly on the base" in message
        assert "not above the MAX mark" in message
        assert "has not been decoded" in message
