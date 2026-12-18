"""Git observations. Only an explicit preflight --fetch may refresh remote refs."""

import os
import re
import subprocess


def git_output(root, *args):
    try:
        run = subprocess.run(["git", "--no-optional-locks", "--literal-pathspecs", "-C", str(root), *args],
                             capture_output=True, timeout=30 if args[0] == "fetch" else 5,
                             env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"})
    except (OSError, subprocess.TimeoutExpired):
        return None
    if not run.returncode:
        return run.stdout.decode("utf-8", errors="replace")


def snapshot(root):
    # One local Git query. Missing Git, unborn and detached HEAD are distinct.
    output = git_output(root, "status", "--porcelain=v2", "--branch", "--untracked-files=normal")
    if output is None:
        return None
    lines = output.splitlines()
    headers = dict(line[2:].split(" ", 1) for line in lines if line.startswith("# branch."))
    branch = headers.get("branch.head")
    commit = headers.get("branch.oid")
    return {"branch": None if branch == "(detached)" else branch,
            "commit": None if commit == "(initial)" else commit,
            "dirty": any(not line.startswith("# ") for line in lines)}


def resolve_commit(root, sha):
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-fA-F]{4,64}", sha):
        return None
    resolved = git_output(root, "rev-parse", "--verify", "--quiet", sha + "^{commit}")
    if resolved and resolved.startswith(sha.lower()):
        return resolved.strip()


def compare(root, local, other):
    """Counts are relative to local HEAD. Missing history cannot establish divergence."""
    if not local or not other:
        return {"relation": "unknown"}
    if local == other:
        return {"relation": "same", "ahead": 0, "behind": 0}
    counts = git_output(root, "rev-list", "--left-right", "--count", f"{local}...{other}")
    if not counts:
        return {"relation": "unknown"}
    ahead, behind = map(int, counts.split())
    if ahead and behind and not git_output(root, "merge-base", local, other):
        return {"relation": "unknown"}
    relation = "diverged" if ahead and behind else "behind" if behind else "ahead"
    return {"relation": relation, "ahead": ahead, "behind": behind}


def preflight(root, ident, *, fetch=False):
    """Compare only incoming changes to this module. Never merge or edit the checkout."""
    scope = f"OpenLog/{ident}"
    result = {"upstream": "unknown"}
    if fetch:
        remote = git_output(root, "rev-parse", "--symbolic-full-name", "@{upstream}")
        if not remote or not remote.startswith("refs/remotes/"):
            raise ValueError("no remote tracking branch to refresh")
        if git_output(root, "fetch", "--no-tags", "--no-recurse-submodules",
                      "--no-write-fetch-head") is None:
            raise ValueError("fetch failed, upstream state unknown")
    status = git_output(root, "status", "--porcelain=v2", "--branch", "--no-renames",
                        "--", scope, "OpenLog/INDEX.md", "OpenLog/config.json")
    if status is None:
        if fetch or git_output(root, "rev-parse", "--git-dir"):
            result["errors"] = [["git_status_unavailable", ident]]
        return result
    lines = status.splitlines()
    headers = dict(line[2:].split(" ", 1) for line in lines if line.startswith("# branch."))
    head = headers.get("branch.oid")
    result.update(branch=headers.get("branch.head"), commit=None if head == "(initial)" else head,
                  dirty=any(not line.startswith("# ") for line in lines))
    if any(line.startswith("u ") for line in lines):
        result["errors"] = [["unmerged", ident]]
        return result
    if "branch.upstream" not in headers:
        if fetch:
            result["errors"] = [["upstream_unavailable", ident]]
        return result
    result["upstream"] = headers["branch.upstream"]
    result["source"] = "fetched" if fetch else "cached"
    upstream = git_output(root, "rev-parse", "--verify", "--quiet", "@{upstream}")
    if not upstream:
        result["errors"] = [["upstream_unavailable", ident]]
        return result
    tip = upstream.strip()
    result["upstream_commit"] = tip
    result.update(compare(root, result["commit"], tip))
    if result["relation"] == "unknown":
        result["errors"] = [["history_unavailable", ident]]
    elif result["behind"]:
        # Three dots exclude edits made only on the local branch.
        diff = git_output(root, "diff", "--no-ext-diff", "--no-renames", "--relative",
                          "--name-only", "-z", f"{head}...{tip}", "--", scope)
        if diff is None:
            result["errors"] = [["history_unavailable", ident]]
        elif diff:
            result["errors"] = [["upstream_changed", ident, f] for f in diff.rstrip("\0").split("\0")]
    return result
