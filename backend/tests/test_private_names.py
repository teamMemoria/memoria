"""App modules must not import another module's private (``_name``) helpers.

A leading underscore means "only this module uses it". If another module needs
it, it becomes part of the interface and loses the underscore.
"""

import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "src/backend"


def private_imports(path: Path):
    for node in ast.walk(ast.parse(path.read_text())):
        if not isinstance(node, ast.ImportFrom):
            continue
        ours = node.level or (node.module or "").split(".")[0] in {"backend", "ml"}
        for alias in node.names:
            if ours and alias.name.startswith("_") and not alias.name.startswith("__"):
                yield alias.name


def test_app_modules_do_not_import_private_names():
    found = {
        (str(path.relative_to(BACKEND)), name)
        for path in BACKEND.rglob("*.py")
        for name in private_imports(path)
    }
    assert not found, sorted(found)


def test_the_check_sees_private_imports(tmp_path):
    module = tmp_path / "module.py"
    module.write_text(
        "from backend.entities.assessments import _helper\nfrom . import _local\n"
    )
    assert list(private_imports(module)) == ["_helper", "_local"]
    module.write_text("from backend.entities import checks\nfrom x import _y\n")
    assert list(private_imports(module)) == []
