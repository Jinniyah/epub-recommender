"""common/ is shared with other tools, so it must never import app code (ADR-010)."""
import ast
from pathlib import Path

import pytest

import epub_recommender

PACKAGE = Path(epub_recommender.__file__).parent
SHARED = "epub_recommender.common"


def app_imports(source: str, module: str, is_package: bool = False) -> list[str]:
    """The app modules that `source` imports, when it is the code of `module` (dotted name)."""
    package = module.split(".") if is_package else module.split(".")[:-1]
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            parents = package[: len(package) - node.level + 1] if node.level else []
            base = ".".join([*parents, *([node.module] if node.module else [])])
            found += [f"{base}.{alias.name}" for alias in node.names]
    return [name for name in found
            if name.split(".")[0] == "epub_recommender" and name != SHARED and not name.startswith(SHARED + ".")]


def test_common_never_imports_app_code():
    files = list((PACKAGE / "common").rglob("*.py"))
    assert files
    offenders = {}
    for file in files:
        parts = file.relative_to(PACKAGE.parent).with_suffix("").parts
        is_package = parts[-1] == "__init__"
        module = ".".join(parts[:-1] if is_package else parts)
        if bad := app_imports(file.read_text(encoding="utf-8"), module, is_package):
            offenders[module] = bad
    assert offenders == {}


@pytest.mark.parametrize("line", [
    "import epub_recommender.config",
    "from epub_recommender import config",
    "from epub_recommender.config import load",
    "from .. import config",
    "from ..config import load",
    "def later():\n    from ..config import load",
])
def test_every_way_of_importing_app_code_is_caught(line):
    assert app_imports(line, f"{SHARED}.names")


@pytest.mark.parametrize("line", [
    "import json",
    "from . import names",
    "from .names import parse",
    "from epub_recommender.common import names",
    "import epub_recommender.common.names",
])
def test_common_may_import_itself_and_libraries(line):
    assert app_imports(line, f"{SHARED}.csv_files") == []
