"""The import direction: a file of src/clara imports only from its own layer or a lower one (DECISIONS.md, « Import layers »,
2026-12-26). `if TYPE_CHECKING` imports are exempt: nothing is loaded by them."""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"

# Lowest first. A name is a package or module under clara; the longest one that matches a module wins.
LAYERS = (
    # 0, the core ("" is clara/__init__.py)
    "",
    "db timeutil secrets auth events runtime settings errors textutil htmltext http_retry github_api egress secretscan"
    " offload defaults",
    # 1, the gate and the base of the tools
    "gate tools",
    # 2, the conversation and what it is always built with (packs.registry is only the list of the packs' names)
    "memory llm agent knowledge panel timekeeping skills folders packs.registry",
    # 3, the optional parts
    "connectors automations workspace packs mirror dictation",
    # 4, what puts it all together
    "services app console api cli ops",
)
LAYER = {name: level for level, names in enumerate(LAYERS) for name in names.split() or [""]}
# Wrong imports kept on purpose, as (file under src, imported module), each with its reason. Aim: none.
EXCEPTIONS: set[tuple[str, str]] = set()


def layer(module: str) -> int | None:
    parts = module.split(".")[1:]
    if not parts:
        return LAYER[""]
    for end in range(len(parts), 0, -1):
        if (name := ".".join(parts[:end])) in LAYER:
            return LAYER[name]
    return None


def modules() -> dict[str, Path]:
    found = {}
    for path in sorted((SRC / "clara").rglob("*.py")):
        parts = path.relative_to(SRC).with_suffix("").parts
        found[".".join(parts[:-1] if parts[-1] == "__init__" else parts)] = path
    return found


def imports(module: str, path: Path, known: dict[str, Path]) -> list[tuple[int, str]]:
    """(line, the clara module) of every import of a file, at the top or inside a function, `if TYPE_CHECKING` ones left out."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    typing_only = {
        inner
        for node in ast.walk(tree)
        if isinstance(node, ast.If) and ast.unparse(node.test).endswith("TYPE_CHECKING")
        for statement in node.body
        for inner in ast.walk(statement)
    }
    package = module.split(".") if path.name == "__init__.py" else module.split(".")[:-1]
    found = []
    for node in ast.walk(tree):
        if node in typing_only:
            continue
        if isinstance(node, ast.Import):
            targets = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            source = ".".join(base + ([node.module] if node.module else []))
            # `from x import y` imports the module x.y when there is one
            targets = [f"{source}.{a.name}" if f"{source}.{a.name}" in known else source for a in node.names]
        else:
            continue
        found += [(node.lineno, target) for target in targets if target.split(".")[0] == "clara"]
    return found


def test_every_package_has_a_layer():
    missing = sorted(module for module in modules() if layer(module) is None)
    assert not missing, f"add them to LAYERS: {missing}"


def test_imports_go_down_the_layers():
    known = modules()
    wrong, used = [], set()
    for module, path in known.items():
        name = path.relative_to(SRC).as_posix()
        for line, target in imports(module, path, known):
            if (layer(target) or 0) <= (layer(module) or 0):
                continue
            if (name, target) in EXCEPTIONS:
                used.add((name, target))
            else:
                wrong.append(f"src/{name}:{line} imports {target}, of a higher layer")
    assert not wrong, "\n".join(wrong)
    assert used == EXCEPTIONS, f"no longer needed, remove: {EXCEPTIONS - used}"


def test_connectors_do_not_import_automations():
    """One direction between the two: what a source hands over is in events/source.py."""
    known = modules()
    wrong = [
        f"{module}:{line}"
        for module, path in known.items()
        if module.startswith("clara.connectors.")
        for line, target in imports(module, path, known)
        if target.startswith("clara.automations")
    ]
    assert not wrong, wrong
