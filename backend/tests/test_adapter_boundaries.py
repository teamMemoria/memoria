"""Import rules for the adapter layer and the ML helpers.

``test_architecture.py`` covers ``entities/`` and ``use_cases/``. These tests
cover the layer around them: adapters must not reach into frameworks, and the
``ml`` package may only be used by the modules listed here.
"""

from pathlib import Path

import pytest
from ml import metrics

from tests.architecture_rules import imported_modules, violations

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


# Modules outside data/ allowed to import from it. data/ holds CLI scripts and the
# demo profiles file; the app reads them only at composition. drafts.py still
# reads Layer 2 claims through data/value_claims.py (a follow-up from #202).
DATA_IMPORTERS = {
    "main.py",
    "interface_adapters/drafts.py",
}


def module_name(path: Path) -> str:
    return "backend." + ".".join(path.relative_to(BACKEND).with_suffix("").parts)


def imports_package(source: str, module: str, package: str) -> bool:
    """Whether ``source`` imports ``package`` in any form, relative ones included."""
    return any(
        name == package or name.startswith(package + ".")
        for name in imported_modules(source, module)
    )


def file_imports(path: Path, package: str) -> bool:
    return imports_package(path.read_text(), module_name(path), package)


def test_adapters_do_not_import_frameworks():
    for path in (BACKEND / "interface_adapters").rglob("*.py"):
        assert not file_imports(path, "backend.frameworks"), path


def test_only_the_listed_modules_import_data_scripts():
    importers = {
        str(path.relative_to(BACKEND))
        for path in BACKEND.rglob("*.py")
        if path.relative_to(BACKEND).parts[0] != "data"
        and file_imports(path, "backend.data")
    }
    assert importers <= DATA_IMPORTERS, importers - DATA_IMPORTERS


def test_only_the_listed_modules_import_ml():
    importers = {
        str(path.relative_to(BACKEND))
        for path in BACKEND.rglob("*.py")
        if file_imports(path, "ml")
    }
    assert importers <= ML_IMPORTERS, importers - ML_IMPORTERS


@pytest.mark.parametrize("name", PURE_ML_METRICS)
def test_ml_metrics_have_no_io_dependencies(name):
    path = Path(metrics.__file__).parent / f"{name}.py"
    assert not violations(path.read_text(), f"ml.metrics.{name}", layer="ml"), path


ADAPTER = "backend.interface_adapters.example"


@pytest.mark.parametrize(
    "source",
    [
        "import backend.frameworks.database\n",
        "from backend.frameworks.database import models\n",
        "from backend import frameworks\n",
        "from ..frameworks.database import models\n",
        "from .. import frameworks\n",
    ],
)
def test_the_adapter_guard_sees_every_import_form(source):
    assert imports_package(source, ADAPTER, "backend.frameworks")


@pytest.mark.parametrize(
    "source",
    [
        "from backend.entities import checks\n",
        "from . import ports\n",
        "from ..entities.checks import CheckOutcome\n",
    ],
)
def test_the_adapter_guard_allows_inner_layers(source):
    assert not imports_package(source, ADAPTER, "backend.frameworks")


def test_the_ml_guard_sees_package_imports():
    assert imports_package("import ml.wording\n", ADAPTER, "ml")
    assert imports_package("from ml import wording\n", ADAPTER, "ml")


def test_the_io_rule_rejects_a_violation():
    # A guard that never fails proves nothing.
    assert violations("import pathlib\n", "ml.metrics.example", layer="ml")
