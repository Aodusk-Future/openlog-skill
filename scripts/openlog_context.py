"""Read module files once for pickup, validation and stale-context checks."""

from datetime import datetime
from functools import lru_cache
from hashlib import sha256
from itertools import islice
import json
import re
import time
from urllib.parse import unquote

from openlog_git import git_output, snapshot
from openlog_handoff import handoff_context, parse_handoff

LOG_ENTRY = re.compile(r"^## (\d{4}-\d\d-\d\d \d\d:\d\d) — ", re.MULTILINE)
FILES = ("ARCHITECTURE.md", "DEV_LOG.md", "CURRENT.md")
LIMITS = {"CURRENT.md": 29, "HANDOFF.md": 29, "DEV_LOG.md": 500}


def changed_time(path):
    # A fresh checkout changes mtime. Prefer history for a clean tracked file.
    changed = path.stat().st_mtime
    if git_output(path.parent, "status", "--porcelain", "--", path.name) == "":
        stamp = git_output(path.parent, "log", "-1", "--format=%ct", "--", path.name)
        if stamp and stamp.strip().isdigit():
            changed = int(stamp)
    return changed


def architecture_review(path, dates):
    if len(dates) < 5:
        return False
    changed = changed_time(path)
    if time.time() - changed <= 30 * 86400:
        return False
    newer = 0
    for date in dates:
        try:
            newer += datetime.strptime(date, "%Y-%m-%d %H:%M").timestamp() > changed
        except (ValueError, OverflowError, OSError):
            continue
    return newer >= 5


def read_dossier(folder, *, pickup):
    """Return text, errors and warnings. Never follow a module or file symlink."""
    data, errors, warnings = {}, [], []
    if folder.is_symlink() or not folder.is_dir():
        return data, [["invalid_directory", folder.name]], warnings
    for name in ("HANDOFF.md", *FILES):
        path = folder / name
        if path.is_symlink():
            errors.append(["symlink", folder.name, name])
            continue
        if name == "HANDOFF.md" and not path.exists():
            continue
        if not path.is_file():
            errors.append(["missing", folder.name, name])
            continue
        try:
            with path.open(encoding="utf-8") as stream:
                if name == "DEV_LOG.md":
                    limit = 40 if pickup else LIMITS[name]
                    body = "".join(islice(stream, limit))
                    if stream.read(1):
                        if pickup:
                            data["log_more"] = True
                        else:
                            warnings.append(["archive_review", folder.name])
                else:
                    body = stream.read()
        except (OSError, UnicodeError):
            errors.append(["unreadable", folder.name, name])
            continue
        if not body.strip():
            errors.append(["empty", folder.name, name])
        if name in ("CURRENT.md", "HANDOFF.md") and len(body.splitlines()) > LIMITS[name]:
            warnings.append(["too_long", folder.name, name])
        data[name[:-3].lower()] = body.rstrip()
    return data, errors, warnings


def context(directory, module, rules, mode, *, guard=False):
    data, errors, warnings = read_dossier(directory / module["id"], pickup=True)
    if errors:
        return {"errors": errors}
    result = {"module": module, "rules": rules.rstrip(), "mode": mode, **data}
    # Only the read set matters. Code changes and unrelated modules are expected.
    encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()
    result["base"] = sha256(encoded).hexdigest()[:32]
    if guard:
        return result
    # Hash the entire pickup window before shortening structured logs for the agent.
    log = data["dev_log"]
    entries = list(LOG_ENTRY.finditer(log))
    if len(entries) > 2:
        result["dev_log"] = log[:entries[2].start()].rstrip()
        result["log_more"] = True
    path = directory / module["id"] / "ARCHITECTURE.md"
    if architecture_review(path, [entry[1] for entry in entries]):
        warnings.append(["architecture_review", module["id"]])
    if warnings:
        result["warnings"] = warnings
    return result


def references(text):
    """Markdown links are document-relative. Code paths in the file list are project-relative."""
    fence = None
    in_files = False
    for line in text.splitlines():
        marker = re.match(r"^\s*(`{3,}|~{3,})", line)
        if marker:
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence):
                fence = None
            continue
        if fence:
            continue
        if line.startswith("## "):
            in_files = line[3:].strip().casefold() in {"file list", "文件清单", "关键文件", "key files"}
        if in_files:
            code = re.match(r"^\s*[-*]\s+`([^`]+)`", line)
            if code and not re.search(r"[<>*?]|://", code[1]):
                yield True, re.sub(r":\d+$", "", code[1])
        for link in re.finditer(r"\]\(([^)\s]+)\)", re.sub(r"`[^`]*`", "", line)):
            ref = re.split(r"[?#]", link[1])[0]
            if ref and not re.match(r"^[a-zA-Z][\w+.-]*:|^//", ref):
                yield ref.startswith("/"), unquote(ref.lstrip("/"))


def deep_checks(folder, data, local_snapshot):
    root = folder.parent.parent.resolve()
    ident = folder.name
    for field in ("architecture", "current", "handoff"):
        if field not in data:
            continue
        for project_path, ref in sorted(set(references(data[field]))):
            try:
                path = ((root if project_path else folder) / ref).resolve()
                if not path.is_relative_to(root) or not path.exists():
                    yield ["missing_reference", ident, field.upper() + ".md", ref]
            except (ValueError, OSError, RuntimeError):
                yield ["invalid_reference", ident, field.upper() + ".md", ref]
    if architecture_review(folder / "ARCHITECTURE.md", LOG_ENTRY.findall(data["dev_log"])):
        yield ["architecture_review", ident]
    inbox = re.search(r"^## [^\n]*\binbox\b[^\n]*\n(.*?)(?=^## |\Z)", data["current"],
                      re.MULTILINE | re.DOTALL | re.IGNORECASE)
    if inbox and len(re.findall(r"^[-*] ", inbox[1], re.MULTILINE)) > 5:
        yield ["inbox_overflow", ident]
    if "handoff" not in data:
        return
    text = data["handoff"]
    header, body = parse_handoff(text)
    created = None
    if header is None:
        yield ["handoff_metadata_missing", ident]
        legacy = re.search(r"(?:留于|Left at|Created)[^\n\d]*(\d{4}-\d\d-\d\d \d\d:\d\d)", text, re.I)
        date = legacy[1] if legacy else None
    else:
        date = header["time"]
        if not body.strip():
            yield ["handoff_body_missing", ident]
        saved = header["git"]
        if saved is not None and (not isinstance(saved, dict) or
                                  not {"commit", "branch", "dirty"} <= saved.keys() or
                                  not isinstance(saved.get("dirty"), bool)):
            yield ["handoff_git_invalid", ident]
        if date is None:
            yield ["handoff_time_invalid", ident]
        state = handoff_context(root, text, local_snapshot(root))
        if header["git"] is not None and state["handoff_diff"]["relation"] in {"behind", "diverged", "unknown"}:
            yield ["handoff_version", ident, state["handoff_diff"]["relation"]]
        if state.get("verified_diff", {}).get("relation") == "unknown":
            yield ["verified_commit_unavailable", ident]
    if date is not None:
        try:
            created = datetime.fromisoformat(str(date).replace("Z", "+00:00")).timestamp()
        except (ValueError, OSError, OverflowError):
            yield ["handoff_time_invalid", ident]
    if created is None:
        created = changed_time(folder / "HANDOFF.md")
    if time.time() - created > 7 * 86400:
        yield ["handoff_overdue", ident]


def audit(directory, catalog, *, deep=False):
    errors, warnings = [], []
    # All dossiers in this audit compare against the same local checkout.
    local_snapshot = lru_cache(maxsize=1)(snapshot)
    modules = {node.id for node in catalog.ids.values() if node.kind == "module"}
    for ident in sorted(modules):
        data, invalid, alerts = read_dossier(directory / ident, pickup=False)
        errors.extend(invalid)
        warnings.extend(alerts)
        if deep and not invalid:
            warnings.extend(deep_checks(directory / ident, data, local_snapshot))
    for path in sorted(directory.iterdir()):
        if path.name in modules or path.is_symlink() or not path.is_dir():
            continue
        if any((path / name).is_file() for name in (*FILES, "HANDOFF.md")):
            warnings.append(["unregistered", path.name])
    return errors, warnings
