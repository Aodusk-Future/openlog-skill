"""Validate an agent's JSON patch before publishing any module file."""

from openlog_context import LIMITS
from openlog_handoff import render_handoff


def prepare(folder, patch, *, replace_handoff):
    if not isinstance(patch, dict) or not patch or set(patch) - {"current", "architecture", "entry", "handoff"}:
        raise ValueError("expected current, architecture, entry or handoff")
    updates = {}
    for field, name in (("current", "CURRENT.md"), ("architecture", "ARCHITECTURE.md"),
                        ("entry", "DEV_LOG.md"), ("handoff", "HANDOFF.md")):
        if field not in patch:
            continue
        value = patch[field]
        if field == "handoff":
            if (folder / name).exists() and not replace_handoff:
                raise ValueError("confirm before replacing HANDOFF.md")
            value = render_handoff(folder.parent.parent, value)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"empty or invalid {field}")
        if field == "entry":
            # Preserve the entire history, including records outside the pickup window.
            previous = (folder / name).read_bytes().decode("utf-8")
            newline = "\r\n" if "\r\n" in previous else "\n"
            title, _, rest = previous.partition("\n")
            if not title.startswith("# "):
                raise ValueError("missing DEV_LOG title")
            entry = newline.join(value.strip().splitlines())
            value = title.rstrip("\r") + newline + entry + newline + rest
        else:
            if name in LIMITS and len(value.splitlines()) > LIMITS[name]:
                raise ValueError(f"{name} exceeds {LIMITS[name]} lines")
            value = value.rstrip() + "\n"
        updates[name] = value
    return updates
