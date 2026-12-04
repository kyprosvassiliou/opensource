import ast
from pathlib import Path

FORBIDDEN = {"requests", "urllib", "urllib.request", "httpx", "socket",
             "aiohttp", "http.client", "ftplib", "telnetlib"}


def test_package_imports_no_network_modules():
    offenders = []
    for path in Path("src/cytax").rglob("*.py"):
        tree = ast.parse(path.read_text())
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
                names.add(node.module)
            elif isinstance(node, ast.Import):
                for a in node.names:
                    names.add(a.name.split(".")[0])
                    names.add(a.name)
        hit = names & FORBIDDEN
        if hit:
            offenders.append(f"{path}: {sorted(hit)}")
    assert not offenders, offenders
