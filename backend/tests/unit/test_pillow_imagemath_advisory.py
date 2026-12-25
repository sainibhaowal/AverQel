from __future__ import annotations

import ast
import importlib.util
import json
from datetime import date
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.unit_no_db

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = REPO_ROOT / "backend"
ADVISORY_ID = "GHSA-rr9w-vmjp-9cg9"
VULNERABLE_MODULES = {"PIL.ImageMath", "PIL._imagingmath"}


def _sandbox_server_module() -> ModuleType:
    server_path = BACKEND_ROOT / "services" / "sandbox-executor" / "server.py"
    spec = importlib.util.spec_from_file_location("averqel_sandbox_executor_server", server_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _is_vulnerable_import(node: ast.AST) -> bool:
    if isinstance(node, ast.Import):
        return any(alias.name in VULNERABLE_MODULES for alias in node.names)
    if isinstance(node, ast.ImportFrom):
        if node.module in VULNERABLE_MODULES:
            return True
        return node.module == "PIL" and any(
            alias.name in {"ImageMath", "_imagingmath"} for alias in node.names
        )
    if isinstance(node, ast.Call):
        function = node.func
        is_dynamic_import = isinstance(function, ast.Name) and function.id == "__import__"
        is_module_import = isinstance(function, ast.Attribute) and function.attr == "import_module"
        if is_dynamic_import or is_module_import:
            return any(
                isinstance(argument, ast.Constant)
                and isinstance(argument.value, str)
                and argument.value in VULNERABLE_MODULES
                for argument in node.args[:1]
            )
    return False


def test_backend_application_does_not_import_pillow_imagemath() -> None:
    violations: list[str] = []
    for source_path in (BACKEND_ROOT / "app").rglob("*.py"):
        tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
        if any(_is_vulnerable_import(node) for node in ast.walk(tree)):
            violations.append(source_path.relative_to(REPO_ROOT).as_posix())

    assert violations == []


def test_pillow_exception_is_version_scoped_and_expires_for_review() -> None:
    exception_path = REPO_ROOT / ".github" / "security-audit-exceptions.json"
    exceptions = json.loads(exception_path.read_text(encoding="utf-8"))

    assert set(exceptions) == {ADVISORY_ID}
    exception = exceptions[ADVISORY_ID]
    assert exception["package"] == "pillow"
    assert exception["affected_version"] == "13.0.0"

    requirement_lines = (BACKEND_ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert sum(line.lower() == "pillow==13.0.0" for line in requirement_lines) == 1

    review_by = date.fromisoformat(exception["review_by"])
    days_until_review = (review_by - date.today()).days
    assert 0 < days_until_review <= 21

    gate_script = (REPO_ROOT / ".github" / "scripts" / "run-backend-gate.sh").read_text(
        encoding="utf-8"
    )
    workflow = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert gate_script.count(f"--ignore-vuln {ADVISORY_ID}") == 2
    assert workflow.count(f"--ignore-vuln {ADVISORY_ID}") == 2


def test_imagemath_failure_is_confined_to_one_sandbox_child() -> None:
    server = _sandbox_server_module()
    proof_of_concept = """
from PIL import Image, ImageMath
minimum = Image.new("I", (1, 1), -(2**31))
minus_one = Image.new("I", (1, 1), -1)
ImageMath.lambda_eval(lambda args: args["minimum"] / args["minus_one"], minimum=minimum, minus_one=minus_one)
"""

    first = server._run({"language": "python", "code": proof_of_concept, "timeout_seconds": 5})
    second = server._run(
        {
            "language": "python",
            "code": "print('sandbox service remains usable')",
            "timeout_seconds": 5,
        }
    )

    assert first["status"] in {"completed", "failed"}
    assert second["status"] == "completed"
    assert second["stdout"].strip() == "sandbox service remains usable"
