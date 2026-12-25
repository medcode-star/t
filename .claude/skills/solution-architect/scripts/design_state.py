#!/usr/bin/env python3
"""Phase-gate state machine for the solution-architect skill.

Enforces, in code, the workflow  approach -> design -> detailed:
  * a phase can be submitted only when the previous phase is approved;
  * a phase can be approved only after it was submitted (artifacts validated);
  * revising a phase marks every later phase stale, so nothing is built on an
    outdated decision.

State lives in designs/<slug>/state.json; user feedback is appended to
designs/<slug>/feedback-log.md. Standard library only.

Usage (from the project root):
  python .claude/skills/solution-architect/scripts/design_state.py init <slug> --title "..."
  python .../design_state.py status <slug> [--json]
  python .../design_state.py validate <slug> <phase>
  python .../design_state.py submit <slug> <phase>
  python .../design_state.py approve <slug> <phase> --note "..."
  python .../design_state.py revise <slug> <phase> --feedback "..."
  python .../design_state.py list
Global option: --root <dir>  (default: designs)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

PHASES = ["approach", "design", "detailed"]

# Status values
DRAFT, IN_REVIEW, APPROVED, STALE = "draft", "in_review", "approved", "stale"

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
MERMAID_RE = re.compile(r"```mermaid\s*\n(.*?)```", re.DOTALL)


class GateError(Exception):
    """A refused transition or invalid input; printed without a traceback."""


# --------------------------------------------------------------------------- #
# Artifact validation rules, per phase
# --------------------------------------------------------------------------- #

def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _mermaid_blocks(text: str) -> list[str]:
    return [b.strip() for b in MERMAID_RE.findall(text)]


def _has_diagram(text: str, kind: str) -> bool:
    return any(b.startswith(kind) for b in _mermaid_blocks(text))


def _require_file(d: Path, name: str, issues: list[str], min_chars: int = 200) -> str:
    text = _read(d / name)
    if not text:
        issues.append(f"{name}: missing")
    elif len(text.strip()) < min_chars:
        issues.append(f"{name}: too short ({len(text.strip())} chars) - looks like a stub")
    return text


def validate_approach(d: Path) -> list[str]:
    issues: list[str] = []
    text = _require_file(d, "01-approach.md", issues, min_chars=800)
    if text:
        lower = text.lower()
        for heading in ["problem statement", "requirements", "assumptions",
                        "architecture overview", "high-level solution steps",
                        "reasoning", "alternatives considered", "risks"]:
            if not re.search(rf"^##\s+{re.escape(heading)}", lower, re.MULTILINE):
                issues.append(f"01-approach.md: missing section '## {heading.title()}'")
        if not _has_diagram(text, "flowchart") and not _has_diagram(text, "graph"):
            issues.append("01-approach.md: no Mermaid architecture overview (flowchart)")
        if not re.search(r"\bS1\b", text):
            issues.append("01-approach.md: solution steps are not numbered S1, S2, ...")
    return issues


def validate_design(d: Path) -> list[str]:
    issues: list[str] = []
    seq = _require_file(d, "02-sequence.md", issues)
    if seq and not _has_diagram(seq, "sequenceDiagram"):
        issues.append("02-sequence.md: no Mermaid sequenceDiagram")

    apis = _require_file(d, "02-apis.md", issues)
    if apis and not re.search(r"\bA1\b", apis):
        issues.append("02-apis.md: APIs are not numbered A1, A2, ...")

    oas = _require_file(d, "02-openapi.yaml", issues, min_chars=100)
    if oas:
        if not re.search(r"^openapi:\s*['\"]?3\.", oas, re.MULTILINE):
            issues.append("02-openapi.yaml: no 'openapi: 3.x' version line")
        if not re.search(r"^paths:", oas, re.MULTILINE):
            issues.append("02-openapi.yaml: no 'paths:' section")

    state = _require_file(d, "02-state.md", issues, min_chars=80)
    if state and not _has_diagram(state, "stateDiagram") \
            and "not required" not in state.lower():
        issues.append("02-state.md: needs a Mermaid stateDiagram, or 'State diagram: not "
                      "required' with a justification")

    db = _require_file(d, "02-database.md", issues)
    if db and not _has_diagram(db, "erDiagram"):
        issues.append("02-database.md: no Mermaid erDiagram")

    sql = _require_file(d, "02-schema.sql", issues, min_chars=50)
    if sql and not re.search(r"create\s+table", sql, re.IGNORECASE):
        issues.append("02-schema.sql: no CREATE TABLE statement")
    return issues


def validate_detailed(d: Path) -> list[str]:
    issues: list[str] = []
    fc = _require_file(d, "03-flowcharts.md", issues)
    if fc and not (_has_diagram(fc, "flowchart") or _has_diagram(fc, "graph")):
        issues.append("03-flowcharts.md: no Mermaid flowchart")

    pc = _require_file(d, "03-pseudocode.md", issues)
    # Pseudo code may be fenced or indented; require some structure either way.
    if pc and "```" not in pc and not re.search(r"^ {4}\S", pc, re.MULTILINE):
        issues.append("03-pseudocode.md: no code blocks found")

    # Traceability: every API id declared in Phase 2 should appear in Phase 3.
    api_ids = sorted(set(re.findall(r"\|\s*(A\d+)\s*\|", _read(d / "02-apis.md"))),
                     key=lambda s: int(s[1:]))
    for api in api_ids:
        if fc and not re.search(rf"\b{api}\b", fc):
            issues.append(f"03-flowcharts.md: no flowchart references API {api}")
        if pc and not re.search(rf"\b{api}\b", pc):
            issues.append(f"03-pseudocode.md: no pseudo code references API {api}")
    return issues


VALIDATORS = {
    "approach": validate_approach,
    "design": validate_design,
    "detailed": validate_detailed,
}


# --------------------------------------------------------------------------- #
# State persistence
# --------------------------------------------------------------------------- #

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _design_dir(root: Path, slug: str) -> Path:
    if not SLUG_RE.match(slug):
        raise GateError(f"invalid slug '{slug}': use 2-64 chars of a-z, 0-9 and '-'")
    return root / slug


def _load(root: Path, slug: str) -> tuple[Path, dict]:
    d = _design_dir(root, slug)
    f = d / "state.json"
    if not f.is_file():
        raise GateError(f"no design '{slug}' under {root}/ - run 'init' first")
    return d, json.loads(f.read_text(encoding="utf-8"))


def _save(d: Path, state: dict) -> None:
    state["updated_at"] = _now()
    d.mkdir(parents=True, exist_ok=True)
    # Atomic write: never leave a half-written state.json behind.
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".state-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2)
            fh.write("\n")
        os.replace(tmp, d / "state.json")
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _log(state: dict, phase: str, action: str, note: str = "") -> None:
    state["history"].append({"at": _now(), "phase": phase, "action": action, "note": note})


def _append_feedback(d: Path, phase: str, kind: str, text: str) -> None:
    f = d / "feedback-log.md"
    header = "" if f.exists() else "# Feedback and approval log\n\n"
    with f.open("a", encoding="utf-8") as fh:
        fh.write(f"{header}## {_now()} - {phase} - {kind}\n\n{text.strip()}\n\n")


def _check_phase(phase: str) -> int:
    if phase not in PHASES:
        raise GateError(f"unknown phase '{phase}': expected one of {', '.join(PHASES)}")
    return PHASES.index(phase)


def _require_previous_approved(state: dict, phase: str) -> None:
    idx = _check_phase(phase)
    if idx == 0:
        return
    prev = PHASES[idx - 1]
    status = state["phases"][prev]["status"]
    if status != APPROVED:
        raise GateError(f"GATE CLOSED: phase '{prev}' is '{status}', it must be approved by "
                        f"the user before '{phase}' can start")


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #

def cmd_init(root: Path, args) -> str:
    d = _design_dir(root, args.slug)
    if (d / "state.json").exists():
        raise GateError(f"design '{args.slug}' already exists - use 'status' to resume it")
    state = {
        "slug": args.slug,
        "title": args.title,
        "created_at": _now(),
        "updated_at": _now(),
        "current_phase": PHASES[0],
        "phases": {p: {"status": DRAFT, "iterations": 0, "approved_at": None} for p in PHASES},
        "history": [],
    }
    _log(state, PHASES[0], "init", args.title)
    _save(d, state)
    return f"Initialized design '{args.slug}' in {d.as_posix()}/ - current phase: approach"


def cmd_validate(root: Path, args) -> str:
    d, state = _load(root, args.slug)
    _check_phase(args.phase)
    issues = VALIDATORS[args.phase](d)
    if issues:
        raise GateError("VALIDATION FAILED:\n  - " + "\n  - ".join(issues))
    return f"Phase '{args.phase}' artifacts are valid."


def cmd_submit(root: Path, args) -> str:
    d, state = _load(root, args.slug)
    _require_previous_approved(state, args.phase)
    issues = VALIDATORS[args.phase](d)
    if issues:
        raise GateError("VALIDATION FAILED - fix these before submitting:\n  - "
                        + "\n  - ".join(issues))
    ph = state["phases"][args.phase]
    ph["status"] = IN_REVIEW
    ph["iterations"] += 1
    state["current_phase"] = args.phase
    _log(state, args.phase, "submit", f"iteration {ph['iterations']}")
    _save(d, state)
    return (f"Phase '{args.phase}' submitted (iteration {ph['iterations']}). "
            f"GATE OPEN: present it to the user and wait for an explicit decision.")


def cmd_approve(root: Path, args) -> str:
    d, state = _load(root, args.slug)
    _require_previous_approved(state, args.phase)
    ph = state["phases"][args.phase]
    if ph["status"] != IN_REVIEW:
        raise GateError(f"phase '{args.phase}' is '{ph['status']}' - only a submitted "
                        f"(in_review) phase can be approved; run 'submit' first")
    if not args.note.strip():
        raise GateError("--note must record what the user said when approving")
    ph["status"] = APPROVED
    ph["approved_at"] = _now()
    idx = PHASES.index(args.phase)
    nxt = PHASES[idx + 1] if idx + 1 < len(PHASES) else None
    state["current_phase"] = nxt or "done"
    _log(state, args.phase, "approve", args.note)
    _append_feedback(d, args.phase, "APPROVED", args.note)
    _save(d, state)
    if nxt:
        return f"Phase '{args.phase}' APPROVED. Next phase: '{nxt}'."
    return "Phase 'detailed' APPROVED. The design is complete."


def cmd_revise(root: Path, args) -> str:
    d, state = _load(root, args.slug)
    idx = _check_phase(args.phase)
    if idx > 0 and state["phases"][PHASES[idx - 1]]["status"] != APPROVED:
        raise GateError(f"cannot revise '{args.phase}': the phase before it is not approved; "
                        f"revise '{PHASES[idx - 1]}' instead")
    if not args.feedback.strip():
        raise GateError("--feedback must record the user's requested changes")
    state["phases"][args.phase]["status"] = DRAFT
    state["phases"][args.phase]["approved_at"] = None
    staled = []
    for later in PHASES[idx + 1:]:
        lp = state["phases"][later]
        if lp["status"] in (APPROVED, IN_REVIEW):
            lp["status"] = STALE
            lp["approved_at"] = None
            staled.append(later)
    state["current_phase"] = args.phase
    _log(state, args.phase, "revise", args.feedback)
    _append_feedback(d, args.phase, "CHANGES REQUESTED", args.feedback)
    _save(d, state)
    msg = f"Phase '{args.phase}' reopened for revision."
    if staled:
        msg += (f" Marked STALE (must be re-checked and re-approved after this change): "
                f"{', '.join(staled)}.")
    return msg


def _status_text(state: dict) -> str:
    lines = [f"Design: {state['slug']} - {state['title']}",
             f"Current phase: {state['current_phase']}"]
    for p in PHASES:
        ph = state["phases"][p]
        extra = f", approved {ph['approved_at']}" if ph["approved_at"] else ""
        lines.append(f"  {p:<9} {ph['status']:<10} iterations={ph['iterations']}{extra}")
    if state["history"]:
        last = state["history"][-1]
        lines.append(f"Last action: {last['action']} on {last['phase']} at {last['at']}")
    return "\n".join(lines)


def cmd_status(root: Path, args) -> str:
    _, state = _load(root, args.slug)
    return json.dumps(state, indent=2) if args.json else _status_text(state)


def cmd_list(root: Path, args) -> str:
    if not root.is_dir():
        return f"No designs yet (no {root.as_posix()}/ folder)."
    rows = []
    for f in sorted(root.glob("*/state.json")):
        try:
            s = json.loads(f.read_text(encoding="utf-8"))
            rows.append(f"  {s['slug']:<32} {s['current_phase']:<9} {s['title']}")
        except (json.JSONDecodeError, KeyError):
            rows.append(f"  {f.parent.name:<32} (unreadable state.json)")
    return "Designs:\n" + "\n".join(rows) if rows else "No designs yet."


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Phase-gate state for solution designs.")
    p.add_argument("--root", default="designs", help="designs folder (default: designs)")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("init", help="create a new design")
    s.add_argument("slug")
    s.add_argument("--title", required=True)
    s.set_defaults(fn=cmd_init)

    s = sub.add_parser("status", help="show a design's phase state")
    s.add_argument("slug")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_status)

    for name, fn, hlp in [("validate", cmd_validate, "check a phase's artifacts only"),
                          ("submit", cmd_submit, "validate and open the phase's gate")]:
        s = sub.add_parser(name, help=hlp)
        s.add_argument("slug")
        s.add_argument("phase", choices=PHASES)
        s.set_defaults(fn=fn)

    s = sub.add_parser("approve", help="record the user's approval")
    s.add_argument("slug")
    s.add_argument("phase", choices=PHASES)
    s.add_argument("--note", required=True)
    s.set_defaults(fn=cmd_approve)

    s = sub.add_parser("revise", help="record requested changes and reopen a phase")
    s.add_argument("slug")
    s.add_argument("phase", choices=PHASES)
    s.add_argument("--feedback", required=True)
    s.set_defaults(fn=cmd_revise)

    s = sub.add_parser("list", help="list designs")
    s.set_defaults(fn=cmd_list)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        print(args.fn(Path(args.root), args))
        return 0
    except GateError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
