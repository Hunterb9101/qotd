"""Guardrails enforcing QOTD's architecture (see "Architecture" in AGENTS.md).

The import-linter contracts live in pyproject.toml. Do not add an
``ignore_imports`` entry or a contract exception to make new code pass without
reviewing the architecture change it implies.
"""

from __future__ import annotations

from pathlib import Path

import grimp
import pytest
from importlinter import configuration
from importlinter.application.use_cases import lint_imports


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ROOT_PACKAGE = "qotd"


def test_import_linter_contracts_are_kept(capsys: pytest.CaptureFixture[str]) -> None:
    """Layers, adapter wiring, adapter ports, and feature acyclicity hold."""

    configuration.configure()
    kept = lint_imports(config_filename=str(PROJECT_ROOT / "pyproject.toml"), no_logo=True, cache_dir=None)

    report = capsys.readouterr().out
    assert kept, f"import-linter contracts are broken:\n{report}"


def _private_boundary(module: str) -> str | None:
    """Return the package that owns the first private segment of ``module``, if any.

    A segment is private when it starts with one underscore (``_send_question``),
    not two (``__main__``). This mirrors import-linter's ``private_modules``
    contract, which arrives after the pinned import-linter version.
    """

    parts = module.split(".")
    for index, part in enumerate(parts):
        if part.startswith("_") and not part.startswith("__"):
            return ".".join(parts[:index])
    return None


def test_private_modules_are_imported_only_within_their_package() -> None:
    """Outside a feature, only its ``api`` (and other public modules) may be imported."""

    graph = grimp.build_graph(ROOT_PACKAGE)
    violations = []
    for importer in sorted(graph.modules):
        for imported in sorted(graph.find_modules_directly_imported_by(importer)):
            owner = _private_boundary(imported)
            if owner is None or importer == owner or importer.startswith(f"{owner}."):
                continue
            violations.append(f"{importer} imports private {imported}; import {owner}.api instead")

    assert not violations, "Private modules imported from outside their package:\n" + "\n".join(violations)
