"""The validator must not share code with the solver, otherwise both could contain the same bug."""

import ast
from pathlib import Path


def imported_modules(source):
    """Top-level names of all absolute imports, wherever they appear in the file."""
    modules = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            modules.add(node.module.split(".")[0])
    return modules


def test_import_finder_sees_every_form():
    source = "import a.b\nfrom c.d import e\ndef f():\n    import g as h\n"
    assert imported_modules(source) == {"a", "c", "g"}


def test_validator_never_imports_timetabling():
    files = sorted(Path("src/validator").rglob("*.py"))
    assert files
    for path in files:
        assert "timetabling" not in imported_modules(path.read_text(encoding="utf-8")), path
