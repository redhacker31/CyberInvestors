"""Prevent stale or incomplete release evidence from silently passing."""

import ast
import csv
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_evidence_index_covers_design():
    with (ROOT / "docs/contracts/requirements_traceability.csv").open(encoding="utf8") as stream:
        required = {r[0] for r in list(csv.reader(stream))[1:]}
    with (ROOT / "docs/verification.csv").open(encoding="utf8") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == len(required) == 60
    assert {r["Requirement"] for r in rows} == required
    for row in rows:
        assert row["Scope"] in {"Offline", "Partial", "Deferred"}
        path, _, name = row["Evidence"].partition("::")
        assert (ROOT / path).is_file(), row["Requirement"]
        if name:
            nodes = ast.parse((ROOT / path).read_text(encoding="utf8")).body
            assert name in {node.name for node in nodes if isinstance(node, ast.FunctionDef)}


def test_release_versions_agree():
    import ast

    code = ast.parse((ROOT / "nifds/research/protocol.py").read_text())
    CODE = next(
        x.value.value
        for x in code.body
        if isinstance(x, ast.Assign) and getattr(x.targets[0], "id", "") == "CODE"
    )

    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    root = ast.parse((ROOT / "apps/api/main.py").read_text())
    assert [
        kw.value.value
        for n in ast.walk(root)
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "FastAPI"
        for kw in n.keywords
        if kw.arg == "version"
    ] == [version]
    assert CODE == "cyberinvestors-" + version
    assert (
        yaml.safe_load((ROOT / "docs/contracts/openapi.yaml").read_text(encoding="utf8"))["info"][
            "version"
        ]
        == version
    )
