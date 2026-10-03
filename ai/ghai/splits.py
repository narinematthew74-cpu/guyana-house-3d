"""House-level train / validation / test assignment.

Rules
- The unit is the **house**, never an image: every document of a house is in its house's split.
- Related houses (same design, shared or near-duplicate documents) form a **leakage group** and
  the whole group goes to one split.
- Only eligible houses get a split: training permission, personal data reviewed on every document,
  intake passed. Everything else stays `unassigned` (or `excluded`).
- Assignments are written to `splits.lock.json` and **never change**. A house that is later found
  to be a duplicate of a test house joins the test house's group — it does not pull the test house
  into training.
- New groups go to whichever split is furthest below its target share (75 / 12.5 / 12.5) within
  the group's stratum (country GY or not × storeys 1 / 2 / 3+ / unknown), ties broken by a hash
  of the group id. So each split gets a similar mix, and re-running gives the same answer.
"""

from __future__ import annotations

import hashlib

from . import dedupe
from .registry import Registry, now
from .schemas import REDACTION_DONE, TRAINING_SPLITS, HousePlan

ORDER = ("train", "validation", "test")


def eligible(h: HousePlan) -> tuple[bool, str]:
    if h.split == "excluded" or h.intakeStatus == "excluded":
        return False, "excluded"
    if not h.trainingUseAllowed:
        return False, "no training permission"
    if not all(d.redaction.status in REDACTION_DONE for d in h.documents):
        return False, "personal data not reviewed/redacted on every document"
    if h.intakeStatus != "ready_for_annotation":
        return False, f"intake status is {h.intakeStatus}"
    if any(d.duplicate.status == "exact_duplicate" for d in h.documents):
        return False, "contains an exact duplicate of another house's document"
    return True, ""


def stratum(h: HousePlan) -> str:
    s = h.storeys
    st = "unknown" if s is None else ("1" if s == 1 else "2" if s == 2 else "3+")
    return f"{'GY' if h.country == 'GY' else 'other'}|{st}"


def _key(group: str) -> str:
    return hashlib.sha256(f"ghai-split:{group}".encode()).hexdigest()


def assign_splits(reg: Registry, dry_run: bool = False) -> list[str]:
    houses = reg.houses()
    lock = reg.lock()
    ratios = lock.ratios
    groups = dedupe.leakage_groups(list(houses.values()))
    members: dict[str, list[str]] = {}
    for hid, g in groups.items():
        members.setdefault(g, []).append(hid)
    notes: list[str] = []
    counts: dict[str, dict[str, int]] = {}
    for hid, a in lock.assignments.items():
        if hid in houses:
            st = stratum(houses[hid])
            counts.setdefault(st, {s: 0 for s in ORDER})[a["split"]] += 1
    changed: dict[str, str] = {}

    for g in sorted(members, key=_key):
        ids = sorted(members[g])
        locked = {lock.assignments[i]["split"] for i in ids if i in lock.assignments}
        if len(locked) > 1:
            notes.append(f"LEAKAGE: group {', '.join(ids)} is locked across {', '.join(sorted(locked))} — resolve by excluding houses")
            continue
        todo = [i for i in ids if i not in lock.assignments]
        ready = [i for i in todo if eligible(houses[i])[0]]
        for i in todo:
            ok, why = eligible(houses[i])
            if not ok:
                notes.append(f"{i}: stays {houses[i].split} ({why})")
        if not ready:
            continue
        if locked:
            split = locked.pop()
            reason = "joins its related houses"
        else:
            st = stratum(houses[ready[0]])
            c = counts.setdefault(st, {s: 0 for s in ORDER})
            total = sum(c.values()) + len(ready)
            split = max(ORDER, key=lambda s: (ratios[s] * total - c[s], -ORDER.index(s)))
            reason = f"stratum {st}"
        for i in ready:
            changed[i] = split
            counts.setdefault(stratum(houses[i]), {s: 0 for s in ORDER})[split] += 1
            lock.assignments[i] = {"split": split, "at": now(), "group": g}
            notes.append(f"{i} → {split} ({reason})")
    if not dry_run and changed:
        for hid, split in changed.items():
            h = houses[hid]
            reg.save_house(h.model_copy(update={"split": split}))
        reg.save_lock(lock)
    return notes


def split_summary(houses: dict[str, HousePlan]) -> dict:
    c = {s: 0 for s in (*TRAINING_SPLITS, "unassigned", "excluded")}
    for h in houses.values():
        c[h.split] += 1
    assigned = sum(c[s] for s in TRAINING_SPLITS)
    c["assignedShare"] = {s: round(c[s] / assigned, 3) if assigned else None for s in TRAINING_SPLITS}
    return c
