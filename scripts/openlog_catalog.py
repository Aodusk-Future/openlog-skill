"""Read, validate, and resolve the module catalogue embedded in OpenLog/INDEX.md."""

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass


FIELDS = {
    "en": ("ID", "Parent", "Type", "Name", "Aliases", "One-line definition", "Status"),
    "zh": ("ID", "父节点", "类型", "名称", "别名", "一句话定位", "状态"),
}
KEYS = ("id", "parent", "kind", "name", "aliases", "purpose", "status")
HEADERS = {label.casefold(): key for labels in FIELDS.values() for label, key in zip(labels, KEYS)}
HEADERS.update({"模块": "id", "module": "id"})
KINDS = {"module": "module", "模块": "module", "category": "category", "分类": "category"}


def key(value):
    return unicodedata.normalize("NFC", value).casefold()


def cells(line):
    # Keep escape sequences intact so unchanged Markdown can round-trip.
    row = line.strip().removeprefix("|")
    parts = re.split(r"(?<!\\)\|", row)
    if parts and parts[-1] == "":
        parts.pop()
    return [part.strip() for part in parts]


def plain(value):
    """Accept common ID/name formatting in existing human-authored tables."""
    value = re.sub(r"^\[([^\]]+)\]\([^)]+\)$", r"\1", value)
    for marker in ("`", "**"):
        if value.startswith(marker) and value.endswith(marker):
            value = value[len(marker):-len(marker)]
    return value


def optional(value):
    return "" if value in ("-", "—") else value


def safe_segment(value, field):
    if not value or value in (".", "..") or any(c in value for c in "/\\\r\n\x00"):
        raise ValueError(f"invalid {field}: {value!r}")


@dataclass(frozen=True)
class Node:
    id: str
    parent: str = ""
    kind: str = "module"
    name: str = ""
    aliases: tuple = ()
    purpose: str = ""
    status: str = ""


class Catalog:
    def __init__(self, nodes):
        self.ids = {}
        self.names = defaultdict(list)
        self.children = defaultdict(list)
        siblings = set()
        for node in nodes:
            safe_segment(node.id, "ID")
            safe_segment(node.name, "name")
            if key(node.id) in ("index.md", "conventions.md", "config.json", ".openlog-write-lock", "-", "—"):
                raise ValueError(f"reserved ID: {node.id}")
            if key(node.id) in self.ids:
                raise ValueError(f"duplicate ID: {node.id}")
            if node.kind not in ("module", "category"):
                raise ValueError(f"{node.id}: unknown type {node.kind!r}")
            sibling = (key(node.parent), key(node.name))
            if sibling in siblings:
                raise ValueError(f"duplicate sibling name: {node.name} (parent {node.parent or '/'})")
            siblings.add(sibling)
            self.ids[key(node.id)] = node
            self.children[key(node.parent)].append(node)
            for label in {key(text) for text in (node.name, *node.aliases)}:
                self.names[label].append(node)

        # Validate each parent edge once, including trees deeper than Python's stack.
        checked = set()
        for node_id in self.ids:
            chain = set()
            while node_id and node_id not in checked:
                if node_id in chain:
                    raise ValueError(f"parent cycle at {node_id}")
                chain.add(node_id)
                node = self.ids[node_id]
                node_id = key(node.parent)
                if node_id and node_id not in self.ids:
                    raise ValueError(f"{node.id}: missing parent {node.parent}")
            checked.update(chain)

    def path(self, node):
        parts = [node.name]
        while node.parent:
            node = self.ids[key(node.parent)]
            parts.append(node.name)
        return "/".join(reversed(parts))

    def find(self, query):
        term = key(query.strip())
        if not term:
            return []
        if term in self.ids:
            return [self.ids[term]]
        if "/" in term:
            absolute = term.startswith("/")
            path = term.removeprefix("/")
            if not all(path.split("/")):
                return []
            full, suffix = [], []
            for node in self.names.get(path.split("/")[-1], ()):
                actual = key(self.path(node))
                if actual == path:
                    full.append(node)
                elif not absolute and actual.endswith("/" + path):
                    suffix.append(node)
            return full or suffix
        if term in self.names:
            return self.names[term]
        return [node for node in self.ids.values()
                if any(term in key(text) for text in (node.id, node.name, *node.aliases, node.purpose))]


def table_headers(lines):
    fence = None
    for i, line in enumerate(lines[:-1]):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            token = marker[1]
            if fence is None:
                fence = token
            elif token.startswith(fence):
                fence = None
            continue
        if fence or "|" not in line:
            continue
        columns = cells(line)
        keys = [HEADERS.get(col.casefold(), col) for col in columns]
        if not {"id", "purpose", "status"}.issubset(keys):
            continue
        separators = cells(lines[i + 1])
        if len(separators) == len(keys) and all(re.fullmatch(r":?-+:?", cell) for cell in separators):
            yield i, columns, keys


class Document:
    def __init__(self, content):
        lines = content.splitlines(keepends=True)
        headers = list(table_headers(lines))
        if len(headers) != 1:
            raise ValueError(f"expected one OpenLog index table, found {len(headers)}")
        start, self.columns, self.keys = headers[0]
        self.legacy = "kind" not in self.keys
        expected = {"id", "purpose", "status"} if self.legacy else set(KEYS)
        if (set(self.keys) & set(KEYS)) != expected or len(set(self.keys)) != len(self.keys):
            raise ValueError("incomplete or duplicate index columns")
        self.lang = "zh" if "状态" in self.columns else "en"
        self.prefix = "".join(lines[:start])
        self.newline = "\r\n" if lines[start].endswith("\r\n") else "\n"
        self.header = "".join(lines[start:start + 2])
        self.raw = {}
        nodes = []
        end = start + 2
        while end < len(lines) and "|" in lines[end] and lines[end].strip():
            parts = cells(lines[end])
            if len(parts) != len(self.keys):
                raise ValueError(f"INDEX.md line {end + 1}: expected {len(self.keys)} cells")
            row = dict(zip(self.keys, parts))
            data = {col: value.replace(r"\|", "|") for col, value in row.items()}
            ident = plain(data["id"])
            kind = plain(data.get("kind", "module")).casefold()
            aliases = optional(data.get("aliases", ""))
            node = Node(ident, optional(plain(data.get("parent", ""))), KINDS.get(kind, kind),
                        plain(data.get("name", data["id"])),
                        tuple(a.strip() for a in re.split("[,，、]", aliases) if a.strip()),
                        data["purpose"], data["status"])
            nodes.append(node)
            self.raw[ident] = (node, row, lines[end])
            end += 1
        self.suffix = "".join(lines[end:])
        self.catalog = Catalog(nodes)

    def render(self, nodes):
        # Keep the three-column format for edits it can express losslessly.
        upgrade = self.legacy and any(n.parent or n.kind != "module" or n.aliases or n.id != n.name
                                      for n in nodes)
        keys = self.keys
        header = self.header
        if upgrade:
            extra = [k for k in keys if k not in KEYS]
            keys = list(KEYS) + extra
            columns = list(FIELDS[self.lang]) + extra
            header = self.row(columns) + self.row(["---"] * len(columns))
        rows = []
        for node in nodes:
            old, raw, line = self.raw.get(node.id, (None, {}, ""))
            if old == node and not upgrade:
                rows.append(line)
                continue
            values = dict(vars(node))
            values["aliases"] = ", ".join(node.aliases)
            if self.lang == "zh":
                values["kind"] = {"module": "模块", "category": "分类"}[node.kind]
            parts = []
            for col in keys:
                if col not in KEYS or (col in raw and getattr(old, col) == getattr(node, col)):
                    parts.append(raw.get(col, ""))
                else:
                    value = values[col]
                    if "\n" in value or "\r" in value or value.endswith("\\") or value != value.strip():
                        raise ValueError(f"{col} must be a single trimmed table cell")
                    parts.append(value.replace("|", r"\|"))
            rows.append(self.row(parts))
        # A final legacy row may have had no newline before a new row was added.
        table = self.newline.join(line.rstrip("\r\n") for line in [header, *rows]) + self.newline
        return self.prefix + table + self.suffix

    def row(self, parts):
        return "| " + " | ".join(parts) + " |" + self.newline
