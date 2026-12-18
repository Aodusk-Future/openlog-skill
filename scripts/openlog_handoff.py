"""One compact JSON header and a free-form body. Old text-only handoffs stay readable."""

from datetime import datetime
import json

from openlog_git import compare, resolve_commit, snapshot


FIELDS = ("agent", "environment", "verified", "verified_commit", "deployed", "next_agent", "milestone")


def render_handoff(root, handoff):
    if not isinstance(handoff, dict) or set(handoff) - {*FIELDS, "body"}:
        raise ValueError("invalid handoff fields")
    body = handoff.get("body")
    if not isinstance(body, str) or not body.strip():
        raise ValueError("handoff needs a nonempty body")
    header = {k: handoff.get(k) for k in FIELDS}
    if any(v is not None and (not isinstance(v, str) or not v.strip()) for v in header.values()):
        raise ValueError("handoff metadata must be nonempty strings or null")
    if header["verified_commit"] is not None:
        sha = resolve_commit(root, header["verified_commit"])
        if not sha:
            raise ValueError("cannot resolve verified_commit")
        header["verified_commit"] = sha
    header.update(time=datetime.now().astimezone().isoformat(timespec="seconds"), git=snapshot(root))
    return json.dumps(header, ensure_ascii=False, separators=(",", ":")) + "\n" + body.strip() + "\n"


def parse_handoff(text):
    first, _, body = text.partition("\n")
    try:
        header = json.loads(first)
    except ValueError:
        return None, text
    if not isinstance(header, dict) or not {"time", "git"} <= header.keys():
        return None, text
    return header, body


def handoff_context(root, text, local):
    header, body = parse_handoff(text)
    result = {"git": local}
    if header is None:
        return result
    result.update(handoff=body, handoff_meta=header)
    saved = header["git"]
    head = local and local["commit"]
    baseline = saved.get("commit") if isinstance(saved, dict) else None
    result["handoff_diff"] = compare(root, head, resolve_commit(root, baseline))
    if isinstance(saved, dict) and local:
        result["handoff_diff"]["branch_changed"] = saved.get("branch") != local["branch"]
    if header.get("verified_commit"):
        result["verified_diff"] = compare(root, head, resolve_commit(root, header["verified_commit"]))
    return result
