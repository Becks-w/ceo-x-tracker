"""Exit 0 when data/ or docs/ changed beyond generated timestamps."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

VOLATILE = {
    "generated_at",
    "generated_at_sgt",
    "built_at",
}


def _strip(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if k not in VOLATILE}
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj


def _canonicalize(path: Path, text: str) -> str:
    if path.suffix == ".json":
        try:
            return json.dumps(_strip(json.loads(text)), ensure_ascii=False, sort_keys=True)
        except json.JSONDecodeError:
            return text
    # HTML: drop the last-updated line so a time-only rebuild does not commit.
    lines = []
    for line in text.splitlines():
        if "data-volatile" in line:
            continue
        lines.append(line)
    return "\n".join(lines)


def _head_text(root: Path, rel: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "show", f"HEAD:{rel}"],
            cwd=root,
            check=False,
            capture_output=True,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.decode("utf-8", "replace")


def paths_changed(root: Path, rel_dirs: list[str]) -> bool:
    for rel_dir in rel_dirs:
        base = root / rel_dir
        if not base.exists():
            continue
        files = [p for p in base.rglob("*") if p.is_file()]
        for path in files:
            rel = path.relative_to(root).as_posix()
            current = path.read_text(encoding="utf-8", errors="replace")
            previous = _head_text(root, rel)
            if previous is None:
                return True
            if _canonicalize(path, current) != _canonicalize(path, previous):
                return True
    return False


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    root = Path.cwd()
    rels = argv or ["data", "docs"]
    changed = paths_changed(root, rels)
    print("changed" if changed else "unchanged")
    return 0 if changed else 1


if __name__ == "__main__":
    raise SystemExit(main())
