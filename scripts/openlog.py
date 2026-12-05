"""OpenLog catalogue CLI. Run from the project root, or pass --root PROJECT."""

import argparse
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory

from openlog_catalog import Catalog, Document, Node, key

ASSETS = Path(__file__).resolve().parents[1] / "assets"
FILES = ("ARCHITECTURE.md", "DEV_LOG.md", "CURRENT.md")
STATUS = {"active": "🟢 active", "paused": "🟡 paused", "done": "✅ done"}


@contextmanager
def writer(directory):
    # One lock covers re-reading the current index, validating, and publishing.
    lock = directory / ".openlog-write-lock"
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError(f"index busy: {lock}. Retry after the writer exits. "
                         "If interrupted, remove the empty lock directory after checking for active writers.")
    try:
        yield
    finally:
        lock.rmdir()


def publish(path, content):
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(content.encode("utf-8"))
            stream.flush()
            os.chmod(temp, mode)
            stream.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def scaffold(directory, node, lang):
    destination = directory / node.id
    if destination.exists() or destination.is_symlink():
        # A prior interrupted write may already have published a complete dossier.
        if destination.is_symlink() or not all((destination / f).is_file() for f in FILES):
            raise ValueError(f"existing path is not a complete module dossier: {destination}")
        return
    with TemporaryDirectory(dir=directory) as temp:
        stage = Path(temp) / "dossier"
        stage.mkdir()
        for filename in FILES:
            body = (ASSETS / lang / filename).read_text(encoding="utf-8").replace("<Module>", node.id)
            if filename == "ARCHITECTURE.md":
                body = body.replace("<Purpose>", node.purpose, 1)
            if filename == "CURRENT.md":
                body = body.replace("YYYY-MM-DD HH:MM", datetime.now().strftime("%Y-%m-%d %H:%M"), 1)
            (stage / filename).write_text(body, encoding="utf-8")
        stage.rename(destination)


def describe(catalog, node):
    result = dict(id=node.id, path="/" + catalog.path(node), type=node.kind,
                  children=len(catalog.children.get(key(node.id), [])), purpose=node.purpose)
    if node.kind == "module":
        result.update(status=node.status, directory=f"OpenLog/{node.id}")
    return result


def emit(value):
    print(json.dumps(value, ensure_ascii=False))


def lookup(catalog, query):
    matches = catalog.find(query)
    if len(matches) != 1:
        emit({"result": "ambiguous" if matches else "missing",
              "candidates": [describe(catalog, n) for n in matches]})
        return None
    return matches[0]


def read_command(doc, args):
    catalog = doc.catalog
    if args.command == "check":
        emit({"valid": True, "nodes": len(catalog.ids), "format": "flat" if doc.legacy else "tree"})
    elif args.command == "rules":
        print(doc.prefix.rstrip())
    elif args.command == "find":
        node = lookup(catalog, args.query)
        if node is None:
            return 1
        emit(describe(catalog, node))
    elif args.command == "browse":
        parent = ""
        if args.query:
            node = lookup(catalog, args.query)
            if node is None:
                return 1
            parent = key(node.id)
        stack = [(n, 0) for n in reversed(catalog.children.get(parent, []))]
        while stack:
            node, depth = stack.pop()
            print("  " * depth + json.dumps(describe(catalog, node), ensure_ascii=False))
            if args.recursive:
                stack.extend((n, depth + 1) for n in reversed(catalog.children.get(key(node.id), [])))
    return 0


def change(doc, args, directory):
    nodes = dict(doc.catalog.ids)
    ident = key(args.id)
    if args.command == "add":
        if ident in nodes:
            raise ValueError(f"ID already exists: {args.id}")
        node = Node(args.id, name=args.id, kind=args.kind,
                    status=STATUS["active"] if args.kind == "module" else "")
    else:
        if ident not in nodes:
            raise ValueError(f"unknown ID: {args.id}")
        node = nodes[ident]
    fields = {k: v for k, v in vars(args).items() if k in ("parent", "name", "purpose") and v is not None}
    if args.alias is not None:
        if any(any(c in a for c in ",，、/") or a != a.strip() for a in args.alias):
            raise ValueError("pass each alias separately, without commas or slashes")
        fields["aliases"] = tuple(a for a in args.alias if a)
    if args.status:
        if node.kind != "module":
            raise ValueError("only modules have development status")
        fields["status"] = STATUS[args.status]
    node = replace(node, **fields)
    nodes[ident] = node
    catalog = Catalog(nodes.values())
    content = doc.render(nodes.values())
    if Document(content).catalog.ids != nodes:
        raise ValueError("field value cannot round-trip in this Markdown index")
    if args.command == "add" and node.kind == "module":
        scaffold(directory, node, doc.lang)
    publish(directory / "INDEX.md", content)
    emit(describe(catalog, node))


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path.cwd(), help="project containing OpenLog/")
    subs = cli.add_subparsers(dest="command", required=True)
    init = subs.add_parser("init", help="initialize the catalogue if absent")
    init.add_argument("--lang", choices=("en", "zh"), default="zh")
    subs.add_parser("rules", help="print the project preamble and collaboration rules")
    subs.add_parser("check", help="validate index structure and tree relationships")
    subs.add_parser("find", help="resolve ID, path, name, alias, or keyword").add_argument("query")
    browse = subs.add_parser("browse", help="list children of a node or the root")
    browse.add_argument("query", nargs="?")
    browse.add_argument("--recursive", action="store_true", help="include descendants")
    add = subs.add_parser("add", help="register a category or scaffold a module")
    add.add_argument("kind", choices=("category", "module"))
    edit = subs.add_parser("edit", help="change metadata, move a subtree, or update status by ID")
    for sub in (add, edit):
        sub.add_argument("id")
        sub.add_argument("--parent", help="parent ID (empty string for root)")
        sub.add_argument("--name", help="display name (defaults to ID for new nodes)")
        sub.add_argument("--purpose", required=sub is add, help="one-line definition")
        sub.add_argument("--alias", action="append", help="replace aliases, repeat for each (empty to clear)")
        sub.add_argument("--status", choices=STATUS)
    return cli


def main():
    args = parser().parse_args()
    directory = args.root / "OpenLog"
    path = directory / "INDEX.md"
    if args.command == "init":
        directory.mkdir(parents=True, exist_ok=True)
    if args.command in ("init", "add", "edit"):
        with writer(directory):
            if args.command == "init" and not path.exists():
                publish(path, (ASSETS / args.lang / "INDEX.md").read_text(encoding="utf-8"))
            doc = Document(path.read_bytes().decode("utf-8"))
            if args.command == "init":
                print(path)
            else:
                change(doc, args, directory)
        return 0
    return read_command(Document(path.read_bytes().decode("utf-8")), args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(f"OpenLog: {error}")
