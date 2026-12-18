"""OpenLog project CLI. Run from the project root, or pass --root PROJECT."""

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
from openlog_context import FILES, audit, context
from openlog_git import preflight, resolve_commit, snapshot
from openlog_handoff import handoff_context
from openlog_write import prepare

ASSETS = Path(__file__).resolve().parents[1] / "assets"
STATUS = {"active": "🟢 active", "paused": "🟡 paused", "done": "✅ done"}
WRAPUP_EVENTS = {
    "manual": "request",
    "task": "task-completed",
    "milestone": "milestone-accepted",
    "commit": "commit-completed",
}


@contextmanager
def writer(directory):
    # Keep the final base comparison and publication in one local critical section.
    lock = directory / ".openlog-write-lock"
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError(f"OpenLog busy: {lock}. Retry after the writer exits. "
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
    print(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def read_config(path):
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError as error:
        raise ValueError(f"invalid {path}: {error}") from error
    if not isinstance(config, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return config


def wrapup_mode(path):
    mode = read_config(path).get("wrapup_mode", "manual")
    if not isinstance(mode, str) or mode not in WRAPUP_EVENTS:
        raise ValueError(f"invalid wrapup_mode in {path}: choose from {', '.join(WRAPUP_EVENTS)}")
    return mode


def inspect_module(root, ident, base, mode, *, fetch=False):
    directory = root / "OpenLog"
    doc = Document((directory / "INDEX.md").read_text(encoding="utf-8"))
    node = doc.catalog.ids.get(key(ident))
    if not node or node.kind != "module":
        raise ValueError(f"unknown module ID: {ident}")
    latest = context(directory, describe(doc.catalog, node), doc.prefix, mode, guard=True)
    if "errors" in latest:
        return latest
    if base is not None and latest["base"] != base:
        return {"errors": [["stale", node.id]]}
    result = preflight(root, node.id, fetch=fetch)
    result.update(id=node.id, base=latest["base"], handoff="handoff" in latest)
    return result


def check_wrapup(args, mode, patch=None):
    if (args.module is None) != (args.base is None):
        raise ValueError("pass --module ID and --base together")
    if args.commit is not None and args.event != "commit-completed":
        raise ValueError("--commit only applies to commit-completed")
    wrap = args.event in ("request", WRAPUP_EVENTS[mode])
    result = {"mode": mode, "wrap": wrap}
    if wrap and args.event == "commit-completed":
        result["commit"] = resolve_commit(args.root, args.commit)
        if not result["commit"]:
            raise ValueError("commit-completed requires a verified Git commit hash")
    if wrap and args.module is not None:
        state = inspect_module(args.root, args.module, args.base, mode)
        if "errors" in state:
            emit({"wrap": False, "errors": state["errors"]})
            return 1
        if args.command == "write":
            folder = args.root / "OpenLog" / state["id"]
            updates = prepare(folder, patch, replace_handoff=args.replace_handoff)
            if "commit" in result and result["commit"] not in patch.get("entry", ""):
                raise ValueError("include the full designated commit in entry")
            if args.close_handoff and (not state["handoff"] or "handoff" in patch):
                raise ValueError("close requires an existing handoff and only absorbed updates")
            for name, body in updates.items():
                publish(folder / name, body)
            result["written"] = list(updates)
            if args.close_handoff:
                (folder / "HANDOFF.md").unlink()
                result["closed"] = True
    emit(result)
    return 0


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
        result = {"valid": True, "nodes": len(catalog.ids), "format": "flat" if doc.legacy else "tree"}
        if not args.index_only:
            errors, warnings = audit(args.root / "OpenLog", catalog, deep=args.deep)
            if errors:
                result.update(valid=False, errors=errors)
            if warnings:
                result["warnings"] = warnings
                if args.strict:
                    result["valid"] = False
        emit(result)
        return int(not result["valid"])
    elif args.command == "rules":
        print(doc.prefix.rstrip())
    elif args.command in ("find", "context"):
        node = lookup(catalog, args.query)
        if node is None:
            return 1
        module = describe(catalog, node)
        if args.command == "find" or node.kind == "category":
            emit(module)
        else:
            directory = args.root / "OpenLog"
            result = context(directory, module, doc.prefix, wrapup_mode(directory / "config.json"))
            if "handoff" in result:
                result.update(handoff_context(args.root, result["handoff"], snapshot(args.root)))
            emit(result)
            return int("errors" in result)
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
    mode = subs.add_parser("mode", help="show or set the project's wrap-up mode (default: manual)")
    mode.add_argument("mode", nargs="?", choices=WRAPUP_EVENTS)
    check = subs.add_parser("wrapup-check", help="decide whether an event calls for wrap-up (read-only)")
    write = subs.add_parser("write", help="apply a guarded module patch from JSON stdin")
    write.add_argument("module", help="exact module ID")
    write.add_argument("--base", required=True)
    handoff = write.add_mutually_exclusive_group()
    handoff.add_argument("--replace-handoff", action="store_true", help="only after explicit confirmation")
    handoff.add_argument("--close-handoff", action="store_true", help="after confirmed absorption into patch")
    for command in (check, write):
        command.add_argument("event", choices=WRAPUP_EVENTS.values())
        command.add_argument("--commit", help="designated Git commit hash for commit-completed")
    pre = subs.add_parser("preflight", help="check module changes and upstream state")
    pre.add_argument("module")
    pre.add_argument("--base", help="compare against original context")
    pre.add_argument("--fetch", action="store_true", help="refresh remote refs without merging")
    check.add_argument("--module", help="exact module ID for stale-context detection")
    check.add_argument("--base", help="base returned by context, requires --module")
    subs.add_parser("context", help="resolve and read one module").add_argument("query")
    subs.add_parser("snapshot", help="read the local branch, commit and working tree state")
    subs.add_parser("rules", help="print the project preamble and collaboration rules")
    audit_cli = subs.add_parser("check", help="validate settings, catalogue and module files")
    levels = audit_cli.add_mutually_exclusive_group()
    levels.add_argument("--deep", action="store_true", help="check references, age and version evidence")
    audit_cli.add_argument("--strict", action="store_true", help="fail on warnings as well as errors")
    levels.add_argument("--index-only", action="store_true", help="skip module files")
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


def run(args):
    directory = args.root / "OpenLog"
    path = directory / "INDEX.md"
    config = directory / "config.json"
    if args.command == "mode":
        if args.mode is None:
            emit({"mode": wrapup_mode(config)})
        else:
            directory.mkdir(parents=True, exist_ok=True)
            with writer(directory):
                settings = read_config(config)
                settings["wrapup_mode"] = args.mode
                publish(config, json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
            emit({"mode": args.mode})
        return 0
    if args.command == "preflight":
        result = inspect_module(args.root, args.module, args.base, wrapup_mode(config), fetch=args.fetch)
        emit(result)
        return int("errors" in result)
    if args.command == "write":
        patch = json.load(sys.stdin)
        with writer(directory):
            return check_wrapup(args, wrapup_mode(config), patch)
    if args.command == "wrapup-check":
        return check_wrapup(args, wrapup_mode(config))
    if args.command == "snapshot":
        emit({"git": snapshot(args.root)})
        return 0
    if args.command == "check":
        wrapup_mode(config)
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


def main():
    args = parser().parse_args()
    try:
        return run(args)
    except (OSError, ValueError) as error:
        if args.command in ("context", "check", "wrapup-check", "write", "preflight"):
            result = {"errors": [["io" if isinstance(error, OSError) else "invalid", str(error)]]}
            if args.command == "check":
                result["valid"] = False
            if args.command in ("wrapup-check", "write"):
                result["wrap"] = False
            emit(result)
        else:
            print(f"OpenLog: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
