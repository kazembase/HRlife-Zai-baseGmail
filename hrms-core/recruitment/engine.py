"""Framework-independent recruitment workflow engine (state machine).

A workflow is data: steps (key, kind, responsible role) joined by labelled
branches (label -> target step, optional mandatory reason). This module only
parses/validates definitions and computes transitions; persistence, locking and
auditing live in services.py.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any, Mapping

KINDS = frozenset({"intake", "review", "assessment", "approval", "handover", "terminal"})
OUTCOMES = frozenset({"accepted", "rejected"})


class WorkflowError(Exception):
    pass


class InvalidDefinition(WorkflowError):
    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


class UnknownStep(WorkflowError):
    pass


class TerminalStep(WorkflowError):
    pass


class UnknownBranch(WorkflowError):
    pass


class TransitionDenied(WorkflowError):
    pass


class ReasonRequired(WorkflowError):
    pass


@dataclass(frozen=True)
class Branch:
    label: str
    to: str
    requires_reason: bool = False


@dataclass(frozen=True)
class Step:
    key: str
    name: str
    kind: str
    role: str | None
    branches: tuple[Branch, ...]
    outcome: str | None = None

    @property
    def is_terminal(self) -> bool:
        return self.kind == "terminal"


@dataclass(frozen=True)
class Definition:
    initial: str
    steps: Mapping[str, Step]


@dataclass(frozen=True)
class Transition:
    from_key: str
    to_key: str
    label: str
    reason: str


def _nonempty_str(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip())


def load(data: Mapping[str, Any]) -> Definition:
    """Parse and fully validate a definition dict. Raises InvalidDefinition
    listing *all* problems found (not just the first)."""
    wf = data.get("workflow", data) if isinstance(data, Mapping) else None
    if not isinstance(wf, Mapping):
        raise InvalidDefinition(["definition must be an object"])

    errors: list[str] = []
    raw_steps = wf.get("steps")
    if not isinstance(raw_steps, list) or not raw_steps:
        raise InvalidDefinition(["'steps' must be a non-empty list"])

    steps: dict[str, Step] = {}
    for i, s in enumerate(raw_steps):
        where = f"steps[{i}]"
        if not isinstance(s, Mapping) or not _nonempty_str(s.get("key")):
            errors.append(f"{where}: missing 'key'")
            continue
        key = s["key"]
        where = f"step '{key}'"
        if key in steps:
            errors.append(f"{where}: duplicate key")
            continue
        kind = s.get("kind")
        if kind not in KINDS:
            errors.append(f"{where}: unknown kind {kind!r}")
        role = s.get("role")
        outcome = s.get("outcome")
        branches: list[Branch] = []
        seen_labels: set[str] = set()
        raw_branches = s.get("branches", [])
        if not isinstance(raw_branches, list):
            errors.append(f"{where}: 'branches' must be a list")
            raw_branches = []
        for b in raw_branches:
            if not isinstance(b, Mapping) or not _nonempty_str(b.get("label")) or not _nonempty_str(b.get("to")):
                errors.append(f"{where}: branch needs non-empty 'label' and 'to'")
                continue
            if b["label"] in seen_labels:
                errors.append(f"{where}: duplicate branch label {b['label']!r}")
                continue
            seen_labels.add(b["label"])
            branches.append(Branch(b["label"], b["to"], bool(b.get("requires_reason", False))))
        if kind == "terminal":
            if branches:
                errors.append(f"{where}: terminal step must not have branches")
            if outcome not in OUTCOMES:
                errors.append(f"{where}: terminal step needs outcome in {sorted(OUTCOMES)}")
        elif kind in KINDS:
            if not branches:
                errors.append(f"{where}: non-terminal step needs at least one branch")
            if not _nonempty_str(role):
                errors.append(f"{where}: non-terminal step needs a responsible 'role'")
            if outcome is not None:
                errors.append(f"{where}: only terminal steps may have 'outcome'")
        steps[key] = Step(key, str(s.get("name_fa") or s.get("name") or key), str(kind), role if _nonempty_str(role) else None,
                          tuple(branches), outcome if kind == "terminal" else None)

    initial = wf.get("initial_step")
    if initial not in steps:
        errors.append(f"initial_step {initial!r} is not a defined step")
    for st in steps.values():
        for b in st.branches:
            if b.to not in steps:
                errors.append(f"step '{st.key}': branch {b.label!r} targets unknown step {b.to!r}")

    if not errors:
        terminals = {k for k, s in steps.items() if s.is_terminal}
        if not terminals:
            errors.append("workflow needs at least one terminal step")
        # reachability from the initial step
        seen, q = {initial}, deque([initial])
        while q:
            for b in steps[q.popleft()].branches:
                if b.to not in seen:
                    seen.add(b.to)
                    q.append(b.to)
        for k in steps:
            if k not in seen:
                errors.append(f"step '{k}' is unreachable from initial step")
        # every step must be able to finish (no dead-end cycles)
        rev: dict[str, set[str]] = {k: set() for k in steps}
        for s in steps.values():
            for b in s.branches:
                rev[b.to].add(s.key)
        ok, q = set(terminals), deque(terminals)
        while q:
            for p in rev[q.popleft()]:
                if p not in ok:
                    ok.add(p)
                    q.append(p)
        for k in steps:
            if k not in ok:
                errors.append(f"step '{k}' cannot reach any terminal step")

    if errors:
        raise InvalidDefinition(errors)
    return Definition(initial=initial, steps=steps)


def next_step(defn: Definition, current: str, label: str, actor_roles: set[str] | frozenset[str],
              reason: str = "") -> Transition:
    """Compute (not persist) a transition. Check order: step exists, not terminal,
    branch exists, actor holds the responsible role, mandatory reason present."""
    step = defn.steps.get(current)
    if step is None:
        raise UnknownStep(current)
    if step.is_terminal:
        raise TerminalStep(f"step '{current}' is terminal")
    branch = next((b for b in step.branches if b.label == label), None)
    if branch is None:
        raise UnknownBranch(f"step '{current}' has no branch {label!r}")
    if step.role not in actor_roles:
        raise TransitionDenied(f"step '{current}' requires role '{step.role}'")
    reason = (reason or "").strip()
    if branch.requires_reason and not reason:
        raise ReasonRequired(f"branch {label!r} requires a reason")
    return Transition(current, branch.to, label, reason)
