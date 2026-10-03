"""Dataset report: where the dataset stands against the 1,000-house requirement.

Counts are of unique HOUSES (one house = all its documents). Real and synthetic data are always
reported separately; synthetic houses never count towards the targets.
"""

from __future__ import annotations

from collections import Counter

from . import dedupe
from .registry import Registry, now
from .splits import split_summary

MINIMUM_PRODUCTION = 1000
TARGET_RANGE = (1200, 1500)
TARGET_SPLIT = {"train": 900, "validation": 150, "test": 150}
STAGES = [
    (1, 20, "20–50 plans: validate the annotation system"),
    (2, 100, "100–200 plans: first meaningful real-plan training"),
    (3, 500, "500 plans: improve the model, find weak categories"),
    (4, 1000, "1,000 accepted unique plans: minimum production dataset"),
    (5, 1200, "1,200–1,500 plans: preferred internal dataset"),
]


def _count(it) -> dict:
    return dict(sorted(Counter(it).items(), key=lambda kv: (-kv[1], str(kv[0]))))


def dataset_report(root) -> dict:
    real = Registry(root)
    syn = Registry(root, synthetic=True)
    houses = real.houses()
    hs = list(houses.values())
    ann = Counter(h.annotation.status for h in hs)
    accepted = ann.get("accepted", 0)
    stage = max((s for s, n, _ in STAGES if accepted >= n), default=0)
    groups = dedupe.leakage_groups(hs)
    related = sum(1 for g in set(groups.values()) if list(groups.values()).count(g) > 1)
    val = real.validate()
    rep = {
        "generatedAt": now(),
        "real": {
            "uniqueHouses": len(hs),
            "documents": sum(h.documentCount for h in hs),
            "accepted": accepted,
            "rejected": ann.get("rejected", 0),
            "unannotated": ann.get("unannotated", 0),
            "annotated": sum(v for k, v in ann.items() if k in ("self_reviewed", "expert_reviewed", "accepted")),
            "annotating": ann.get("annotating", 0),
            "selfReviewed": ann.get("self_reviewed", 0),
            "expertReviewed": ann.get("expert_reviewed", 0),
            "annotationStatus": _count(h.annotation.status for h in hs),
            "intakeStatus": _count(h.intakeStatus for h in hs),
            "splits": split_summary(houses),
            "acceptedBySplit": _count(h.split for h in hs if h.annotation.status == "accepted"),
            "storeys": _count(str(h.storeys) if h.storeys else "unknown" for h in hs),
            "documentTypes": _count(d.kind for h in hs for d in h.documents),
            "documentsPerHouse": _count(h.documentCount for h in hs),
            "country": _count(h.country for h in hs),
            "region": _count(f"{h.country}/{h.region}" for h in hs),
            "buildingType": _count(h.buildingType for h in hs),
            "features": _count(f for h in hs for f in h.features),
            "drawingStyle": _count(s for h in hs for s in h.drawingStyle),
            "quality": {
                "documents": _count(d.quality.status for h in hs for d in h.documents),
                "annotationOverall": _count(_bucket(h.annotation.quality.overall) for h in hs),
            },
            "source": _count(h.sourceId for h in hs),
            "sourceType": _count(h.sourceType for h in hs),
            "license": _count(h.license for h in hs),
            "rights": {
                "trainingAllowed": sum(h.trainingUseAllowed for h in hs),
                "commercialAllowed": sum(h.commercialUseAllowed for h in hs),
                "acceptedAndCommercial": sum(1 for h in hs if h.commercialUseAllowed and h.annotation.status == "accepted"),
            },
            "duplicates": _count(d.duplicate.status for h in hs for d in h.documents),
            "relatedHouseGroups": related,
            "registryErrors": val.errors,
        },
        "targets": {
            "minimumProductionHouses": MINIMUM_PRODUCTION,
            "preferredRange": list(TARGET_RANGE),
            "targetSplit": TARGET_SPLIT,
            "acceptedToMinimum": max(0, MINIMUM_PRODUCTION - accepted),
            "stageReached": stage,
            "stages": [{"stage": s, "acceptedNeeded": n, "description": d, "reached": accepted >= n} for s, n, d in STAGES],
        },
        "synthetic": {
            "houses": len(syn.houses()),
            "note": "Synthetic plans test the pipeline and may be used for pre-training. They never count towards the real-dataset targets, and results on them are never reported as real-world accuracy.",
        },
    }
    return rep


def _bucket(v) -> str:
    if v is None:
        return "not scored"
    return "≥0.8" if v >= 0.8 else "0.5–0.8" if v >= 0.5 else "<0.5"


def _table(title: str, d: dict) -> list[str]:
    if not d:
        return [f"**{title}:** none", ""]
    return [f"**{title}:** " + " · ".join(f"{k}: {v}" for k, v in d.items()), ""]


def report_markdown(rep: dict) -> str:
    r, t = rep["real"], rep["targets"]
    s = r["splits"]
    out = [
        f"# Dataset report ({rep['generatedAt']})",
        "",
        "Counts are unique **houses** (all documents of a house count once).",
        "",
        "## Real plans",
        "",
        "| | houses |",
        "|---|---|",
        f"| Total unique houses | {r['uniqueHouses']} ({r['documents']} documents) |",
        f"| Accepted | {r['accepted']} |",
        f"| Rejected | {r['rejected']} |",
        f"| Unannotated | {r['unannotated']} |",
        f"| Annotating | {r['annotating']} |",
        f"| Annotated (self-reviewed or later) | {r['annotated']} |",
        f"| Expert reviewed (awaiting acceptance) | {r['expertReviewed']} |",
        f"| Training split | {s['train']} |",
        f"| Validation split | {s['validation']} |",
        f"| Test split | {s['test']} |",
        f"| Unassigned / excluded | {s['unassigned']} / {s['excluded']} |",
        "",
        f"Target: **≥ {t['minimumProductionHouses']:,} accepted unique houses** (preferred {t['preferredRange'][0]:,}–{t['preferredRange'][1]:,}; "
        f"split ≈ {t['targetSplit']['train']}/{t['targetSplit']['validation']}/{t['targetSplit']['test']}). "
        f"Still needed for the minimum: **{t['acceptedToMinimum']:,}**. Stage reached: {t['stageReached']}.",
        "",
    ]
    for st in t["stages"]:
        out.append(f"- [{'x' if st['reached'] else ' '}] Stage {st['stage']}: {st['description']} (≥ {st['acceptedNeeded']} accepted)")
    out.append("")
    out += ["## Breakdowns", ""]
    for title, key in (("Storeys", "storeys"), ("Document types", "documentTypes"), ("Documents per house", "documentsPerHouse"), ("Country", "country"), ("Region", "region"),
                       ("Building type", "buildingType"), ("Features", "features"), ("Drawing style", "drawingStyle"), ("Source", "source"), ("Source type", "sourceType"),
                       ("Licence", "license"), ("Intake status", "intakeStatus"), ("Accepted by split", "acceptedBySplit"), ("Duplicate checks", "duplicates")):
        out += _table(title, r[key])
    out += _table("Document quality", r["quality"]["documents"])
    out += _table("Annotation quality (overall)", r["quality"]["annotationOverall"])
    out += _table("Rights", r["rights"])
    out.append(f"Related-house groups (kept in one split): {r['relatedHouseGroups']}")
    out.append("")
    if r["registryErrors"]:
        out += ["## Registry errors", ""] + [f"- {e}" for e in r["registryErrors"]] + [""]
    out += ["## Synthetic plans (separate)", "", f"{rep['synthetic']['houses']} synthetic houses. {rep['synthetic']['note']}", ""]
    return "\n".join(out)
