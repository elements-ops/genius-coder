"""Per-project code index: structure, symbols, imports, and short docs."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

SKIP_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "dist",
    "build",
    ".genius-coder",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".cache",
    ".tox",
    "htmlcov",
    "coverage",
}
TEXT_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".md", ".json", ".toml", ".yml", ".yaml"}

_PY_SYMBOL = re.compile(r"^(?P<indent>[ \t]*)(?P<kind>async def|def|class)\s+(?P<name>[A-Za-z_][\w]*)", re.M)
_JS_SYMBOL = re.compile(
    r"^(?:export\s+)?(?:async\s+)?(?P<kind>function|class)\s+(?P<name>[A-Za-z_$][\w$]*)",
    re.M,
)
_PY_IMPORT = re.compile(r"^(?:from\s+([.\w]+)\s+import|import\s+([.\w]+))", re.M)
_JS_IMPORT = re.compile(r"""import\s+(?:[^'"]+from\s+)?['"]([^'"]+)['"]|require\(\s*['"]([^'"]+)['"]\s*\)""")
_ROUTE = re.compile(r"@(?:app|router)\.(get|post|put|delete|patch)\(\s*['\"]([^'\"]+)['\"]")


def db_path(workspace: Path) -> Path:
    folder = workspace / ".genius-coder"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "knowledge.sqlite"


def connect(workspace: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path(workspace))
    connection.row_factory = sqlite3.Row
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS files (
            path TEXT PRIMARY KEY,
            mtime REAL NOT NULL,
            size INTEGER NOT NULL,
            language TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS symbols (
            path TEXT NOT NULL,
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            line INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS imports (
            path TEXT NOT NULL,
            target TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS apis (
            path TEXT NOT NULL,
            method TEXT NOT NULL,
            route TEXT NOT NULL,
            doc TEXT NOT NULL DEFAULT ''
        );
        """
    )
    return connection


def refresh(workspace: Path, *, full: bool = False) -> dict:
    root = workspace.resolve()
    connection = connect(root)
    known = {} if full else {row["path"]: (row["mtime"], row["size"]) for row in connection.execute("SELECT path, mtime, size FROM files")}
    if full:
        connection.execute("DELETE FROM files")
        connection.execute("DELETE FROM symbols")
        connection.execute("DELETE FROM imports")
        connection.execute("DELETE FROM apis")
    indexed = 0
    skipped = 0
    seen: set[str] = set()
    for path in _walk(root):
        relative = path.relative_to(root).as_posix()
        seen.add(relative)
        stat = path.stat()
        if not full and known.get(relative) == (stat.st_mtime, stat.st_size):
            skipped += 1
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        language = path.suffix.lower().lstrip(".") or "text"
        summary = _summary(relative, text)
        connection.execute("DELETE FROM symbols WHERE path = ?", (relative,))
        connection.execute("DELETE FROM imports WHERE path = ?", (relative,))
        connection.execute("DELETE FROM apis WHERE path = ?", (relative,))
        connection.execute(
            """
            INSERT INTO files (path, mtime, size, language, summary) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(path) DO UPDATE SET mtime = excluded.mtime, size = excluded.size,
                language = excluded.language, summary = excluded.summary
            """,
            (relative, stat.st_mtime, stat.st_size, language, summary),
        )
        for kind, name, line in _symbols(language, text):
            connection.execute("INSERT INTO symbols (path, name, kind, line) VALUES (?, ?, ?, ?)", (relative, name, kind, line))
        for target in _imports(language, text):
            connection.execute("INSERT INTO imports (path, target) VALUES (?, ?)", (relative, target))
        for method, route, doc in _routes(text):
            connection.execute("INSERT INTO apis (path, method, route, doc) VALUES (?, ?, ?, ?)", (relative, method, route, doc))
        indexed += 1
    for stale in set(known) - seen:
        connection.execute("DELETE FROM files WHERE path = ?", (stale,))
        connection.execute("DELETE FROM symbols WHERE path = ?", (stale,))
        connection.execute("DELETE FROM imports WHERE path = ?", (stale,))
        connection.execute("DELETE FROM apis WHERE path = ?", (stale,))
    connection.commit()
    connection.close()
    return {"indexed": indexed, "skipped": skipped, "files": len(seen)}


def overview(workspace: Path) -> dict:
    if not db_path(workspace).is_file():
        return {"ready": False, "files": 0, "symbols": 0, "imports": 0, "apis": 0, "tree": []}
    connection = connect(workspace)
    files = connection.execute("SELECT COUNT(*) AS n FROM files").fetchone()["n"]
    symbols = connection.execute("SELECT COUNT(*) AS n FROM symbols").fetchone()["n"]
    imports = connection.execute("SELECT path, target FROM imports ORDER BY path").fetchall()
    apis = connection.execute("SELECT COUNT(*) AS n FROM apis").fetchone()["n"]
    tree: dict[str, int] = {}
    for row in connection.execute("SELECT path FROM files"):
        top = row["path"].split("/", 1)[0]
        tree[top] = tree.get(top, 0) + 1
    connection.close()
    return {
        "ready": True,
        "files": files,
        "symbols": symbols,
        "imports": len(imports),
        "apis": apis,
        "graph": [{"path": row["path"], "target": row["target"]} for row in imports[:80]],
        "tree": [{"name": name, "files": count} for name, count in sorted(tree.items())],
    }


def search(workspace: Path, query: str, limit: int = 8) -> list[dict]:
    if not query.strip() or not db_path(workspace).is_file():
        return []
    like = f"%{query.strip()}%"
    connection = connect(workspace)
    rows = connection.execute(
        """
        SELECT files.path, files.summary, symbols.name, symbols.kind, symbols.line
        FROM files
        LEFT JOIN symbols ON symbols.path = files.path
        WHERE files.path LIKE ? OR files.summary LIKE ? OR symbols.name LIKE ?
        LIMIT ?
        """,
        (like, like, like, limit),
    ).fetchall()
    api_rows = connection.execute(
        "SELECT path, method, route, doc FROM apis WHERE path LIKE ? OR route LIKE ? OR doc LIKE ? LIMIT ?",
        (like, like, like, limit),
    ).fetchall()
    connection.close()
    hits = []
    seen = set()
    for row in rows:
        key = (row["path"], row["name"])
        if key in seen:
            continue
        seen.add(key)
        hits.append(
            {
                "path": row["path"],
                "summary": row["summary"],
                "symbol": row["name"] or "",
                "kind": row["kind"] or "",
                "line": row["line"] or 0,
            }
        )
    for row in api_rows:
        key = (row["path"], row["route"])
        if key in seen:
            continue
        seen.add(key)
        hits.append(
            {
                "path": row["path"],
                "summary": row["doc"] or "",
                "symbol": f"{row['method']} {row['route']}",
                "kind": "api",
                "line": 0,
            }
        )
    return hits[:limit]


def context_for(workspace: Path, query: str) -> str | None:
    tokens = re.findall(r"[A-Za-z_][\w]{2,}|[\u4e00-\u9fff]{2,}", query)
    hits: list[dict] = []
    seen: set[tuple] = set()
    for token in tokens[:6]:
        for hit in search(workspace, token, limit=3):
            key = (hit["path"], hit["symbol"], hit["line"])
            if key in seen:
                continue
            seen.add(key)
            hits.append(hit)
            if len(hits) >= 5:
                break
        if len(hits) >= 5:
            break
    if not hits:
        return None
    lines = ["代码库索引里可能相关的位置："]
    for hit in hits:
        where = f"{hit['path']}:{hit['line']}" if hit["line"] else hit["path"]
        label = f"{hit['kind']} {hit['symbol']}".strip()
        lines.append(f"- {where} {label} {hit['summary'][:80]}")
    return "\n".join(lines)


def _walk(root: Path):
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        if path.stat().st_size > 200_000:
            continue
        yield path


def _symbols(language: str, text: str) -> list[tuple[str, str, int]]:
    pattern = _PY_SYMBOL if language == "py" else _JS_SYMBOL if language in {"js", "jsx", "ts", "tsx", "mjs"} else None
    if pattern is None:
        return []
    found = []
    for match in pattern.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        kind = match.group("kind").split()[-1]
        found.append((kind, match.group("name"), line))
    return found


def _imports(language: str, text: str) -> list[str]:
    found = []
    if language == "py":
        for match in _PY_IMPORT.finditer(text):
            found.append(match.group(1) or match.group(2))
    elif language in {"js", "jsx", "ts", "tsx", "mjs"}:
        for match in _JS_IMPORT.finditer(text):
            found.append(match.group(1) or match.group(2))
    return [item for item in found if item]


def _routes(text: str) -> list[tuple[str, str, str]]:
    found = []
    for match in _ROUTE.finditer(text):
        doc = ""
        after = text[match.end() : match.end() + 400]
        documented = re.search(r'"""(.*?)"""|\'\'\'(.*?)\'\'\'', after, re.S)
        if documented:
            doc = (documented.group(1) or documented.group(2) or "").strip().splitlines()[0][:160]
        found.append((match.group(1).upper(), match.group(2), doc))
    return found


def _summary(relative: str, text: str) -> str:
    if relative.lower().endswith("readme.md"):
        paragraph = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                if paragraph:
                    break
                continue
            paragraph.append(stripped)
        return " ".join(paragraph)[:240]
    return ""
