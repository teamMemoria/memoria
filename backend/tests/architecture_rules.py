"""Static dependency guard used by tests; resolves imports without importing code."""

import ast
from importlib.util import resolve_name

IO_MODULES = (
    "pathlib",
    "os",
    "io",
    "time",
    "subprocess",
    "socket",
    "httpx",
    "requests",
    "urllib.request",
    "shutil",
    "tempfile",
    "sqlite3",
    "asyncio",
)
OUTER_MODULES = (
    "sqlalchemy",
    "fastapi",
    "pydantic",
    "backend.schemas",
    "backend.providers",
    "backend.services",
    "backend.frameworks",
    "backend.interface_adapters",
    "backend.db",
    "backend.core",
    "backend.data",
)


def imported_from(node, package):
    """The absolute module an ``ImportFrom`` reads from, resolving ``.`` and ``..``."""
    if node.level:
        return resolve_name("." * node.level + (node.module or ""), package)
    return node.module or ""


def imported_modules(source, module):
    """Every module or name a file imports, as absolute dotted paths.

    ``import a.b`` gives ``a.b``. ``from a import b`` gives ``a`` and ``a.b``,
    so ``from backend import frameworks`` is seen as ``backend.frameworks``.
    Relative imports are resolved against ``module``.
    """
    package = module.rpartition(".")[0]
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for value in node.names:
                yield value.name
        elif isinstance(node, ast.ImportFrom):
            name = imported_from(node, package)
            yield name
            for value in node.names:
                yield name + "." + value.name


def violations(source, module, *, layer="core", forbidden_imports=None):
    """Reject forbidden imports and file/clock calls, including common aliases."""
    tree = ast.parse(source)
    package = module.rpartition(".")[0]
    forbidden = forbidden_imports
    if forbidden is None:
        forbidden = IO_MODULES + (
            OUTER_MODULES + ("ml",) if layer != "ml" else ("backend",)
        )
    if ".entities." in module:
        forbidden += ("backend.use_cases",)
    aliases = {}
    errors = []

    def blocked(name):
        return any(
            name == prefix or name.startswith(prefix + ".") for prefix in forbidden
        )

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for value in node.names:
                aliases[value.asname or value.name.split(".")[0]] = (
                    value.name if value.asname else value.name.split(".")[0]
                )
                if blocked(value.name):
                    errors.append("import " + value.name)
        elif isinstance(node, ast.ImportFrom):
            name = imported_from(node, package)
            for value in node.names:
                path = name + "." + value.name
                aliases[value.asname or value.name] = path
                if blocked(name) or blocked(path):
                    errors.append("import " + path)

    def path(node):
        if isinstance(node, ast.Name):
            return aliases.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            return path(node.value) + "." + node.attr
        return ""

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = path(node.func)
        if name in {
            "open",
            "builtins.open",
            "eval",
            "exec",
            "builtins.eval",
            "builtins.exec",
        }:
            errors.append("call " + name)
        if name.startswith("datetime.") and name.rsplit(".", 1)[-1] in {
            "now",
            "utcnow",
            "today",
            "fromtimestamp",
            "utcfromtimestamp",
        }:
            errors.append("clock " + name)
        if name in {"__import__", "builtins.__import__", "importlib.import_module"}:
            # Dynamic imports belong at execution edges; no string/path escape hatch.
            errors.append("dynamic import")
        root = node.func
        while isinstance(root, ast.Attribute):
            root = root.value
        if isinstance(root, ast.Name) and root.id in aliases and blocked(name):
            errors.append("call " + name)
    return errors
