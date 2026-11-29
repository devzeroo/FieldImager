"""Static checks on the source tree (SDD 6.2, SR-014)."""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src" / "fieldimager"
FORBIDDEN_IN_UI = (
    "fieldimager.devices",
    "fieldimager.protection",
    "fieldimager.imaging",
    "fieldimager.daemon",  # the UI reaches the daemon only through its socket (ADR-007)
    "fieldimager.sim",
)


def python_files(root: Path):
    return sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts)


def imported_modules(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


@pytest.mark.req("ADR-007")
def test_ui_does_not_import_device_code():
    offenders = []
    for path in python_files(SRC / "ui"):
        for module in imported_modules(ast.parse(path.read_text(encoding="utf-8"))):
            if module.startswith(FORBIDDEN_IN_UI):
                offenders.append(f"{path.relative_to(SRC)} imports {module}")
    assert offenders == []


@pytest.mark.req("SR-014")
def test_no_shell_is_ever_used():
    offenders = []
    for path in python_files(SRC):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = ast.unparse(node.func)
            if name in (
                "os.system",
                "os.popen",
                "subprocess.getoutput",
                "subprocess.getstatusoutput",
            ):
                offenders.append(f"{path.relative_to(SRC)}:{node.lineno} calls {name}")
            for kw in node.keywords:
                if kw.arg == "shell" and not (
                    isinstance(kw.value, ast.Constant) and kw.value.value is False
                ):
                    offenders.append(f"{path.relative_to(SRC)}:{node.lineno} uses shell=")
    assert offenders == []


#: Modules that open the SOURCE. They may only ever open devices read-only.
SOURCE_READERS = (
    "devices/sysfs.py",
    "devices/blkid.py",
    "devices/manager.py",
    "protection",
    "imaging/pipeline.py",
)


@pytest.mark.req("SR-001")
def test_source_code_never_opens_devices_for_writing():
    offenders = []
    for entry in SOURCE_READERS:
        base = SRC / entry
        files = [base] if base.is_file() else python_files(base)
        for path in files:
            text = path.read_text(encoding="utf-8")
            for flag in ("O_RDWR", "O_WRONLY", "SG_IO", '"w"', '"r+', '"wb"', '"a"'):
                if flag in text:
                    offenders.append(f"{path.relative_to(SRC)} uses {flag}")
    assert offenders == []
