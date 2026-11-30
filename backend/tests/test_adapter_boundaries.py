"""Import rules for the adapter layer and the ML helpers.

``test_architecture.py`` covers ``entities/`` and ``use_cases/``. These tests
cover the layer around them: adapters must not reach into frameworks, and the
``ml`` package may only be used by the modules listed here.
"""

import ast
from pathlib import Path

import pytest

from tests.architecture_rules import violations

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend/src/backend"

# The modules allowed to import ``ml``. Composition and storage live in
# frameworks; the rest are the pilot's dataset adapters. A new module that needs
# ``ml`` should be added here on purpose, in a reviewed change.
ML_IMPORTERS = {
    "frameworks/data_access/assessment_storage.py",
    "frameworks/data_access/scoring_setup.py",
    "interface_adapters/abcd/call_checks.py",
    "interface_adapters/abcd/followup_checks.py",
    "interface_adapters/abcd/fulfilment_checks.py",
    "interface_adapters/abcd/scorer.py",
    "interface_adapters/draft_examples.py",
    "interface_adapters/drafts.py",
    "interface_adapters/policy_evidence.py",
    "interface_adapters/policy_review.py",
}

# ML helpers that the scorer runs. They must stay pure: no files, network,
# environment or clock, and nothing from the backend.
PURE_ML_METRICS = ["prepare", "luna", "followup_task", "resolution_claims", "score"]


def imported_modules(path: Path):
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module or ""


def imports_package(path: Path, package: str) -> bool:
    return any(
        name == package or name.startswith(package + ".")
        for name in imported_modules(path)
    )


def test_adapters_do_not_import_frameworks():
    for path in (BACKEND / "interface_adapters").rglob("*.py"):
        assert not imports_package(path, "backend.frameworks"), path


def test_only_the_listed_modules_import_ml():
    importers = {
        str(path.relative_to(BACKEND))
        for path in BACKEND.rglob("*.py")
        if imports_package(path, "ml")
    }
    assert importers <= ML_IMPORTERS, importers - ML_IMPORTERS


@pytest.mark.parametrize("name", PURE_ML_METRICS)
def test_ml_metrics_have_no_io_dependencies(name):
    path = ROOT / "ml/metrics" / f"{name}.py"
    assert not violations(path.read_text(), f"ml.metrics.{name}", layer="ml"), path


def test_the_rules_reject_a_violation(tmp_path):
    # A guard that never fails proves nothing.
    adapter = tmp_path / "adapter.py"
    adapter.write_text("from backend.frameworks.database import models\n")
    assert imports_package(adapter, "backend.frameworks")
    assert violations("import pathlib\n", "ml.metrics.example", layer="ml")
