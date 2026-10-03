"""The dataset registry: sources + one record per house, stored as small JSON files.

    registry = Registry(root)                 # real houses (HP-…)
    registry = Registry(root, synthetic=True) # <root>/synthetic, SYN-… houses

Filenames are never identity: every house has a stable id (HP-000001…) and every document an id
(HP-000001-D01…). Records are written atomically; new ids are claimed with an exclusive create so
two intakes can't get the same id.
"""

from __future__ import annotations

import datetime as _dt
import json
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from . import dedupe
from .dataset import synthetic_root, write_json
from .schemas import TRAINING_SPLITS, HousePlan, Source, SplitLock


def now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


@dataclass
class RegistryReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


class Registry:
    def __init__(self, root: Path, synthetic: bool = False):
        self.data_root = Path(root)
        self.synthetic = synthetic
        self.root = synthetic_root(self.data_root) if synthetic else self.data_root
        self.prefix = "SYN" if synthetic else "HP"
        self.dir = self.root / "registry"
        self.houses_dir = self.dir / "houses"
        self.sources_dir = self.dir / "sources"
        self.lock_path = self.dir / "splits.lock.json"
        self.manifests_dir = self.dir / "manifests"
        self.test_log_path = self.dir / "test-evaluations.json"

    # --- loading -------------------------------------------------------------------

    def _load_dir(self, d: Path, model):
        out, problems = {}, []
        for p in sorted(d.glob("*.json")) if d.exists() else []:
            try:
                obj = model.model_validate(json.loads(p.read_text(encoding="utf-8")))
            except (ValidationError, json.JSONDecodeError) as e:
                problems.append(f"{p.name}: {e}")
                continue
            key = obj.houseId if model is HousePlan else obj.sourceId
            if p.stem != key:
                problems.append(f"{p.name}: file name does not match id {key}")
            out[key] = obj
        return out, problems

    def sources(self) -> dict[str, Source]:
        return self._load_dir(self.sources_dir, Source)[0]

    def houses(self) -> dict[str, HousePlan]:
        return self._load_dir(self.houses_dir, HousePlan)[0]

    def house(self, house_id: str) -> HousePlan:
        p = self.houses_dir / f"{house_id}.json"
        if not p.exists():
            raise KeyError(f"no house {house_id} in {self.dir}")
        return HousePlan.model_validate(json.loads(p.read_text(encoding="utf-8")))

    def lock(self) -> SplitLock:
        if self.lock_path.exists():
            return SplitLock.model_validate(json.loads(self.lock_path.read_text(encoding="utf-8")))
        return SplitLock()

    # --- writing ---------------------------------------------------------------------

    def save_house(self, h: HousePlan, touch: bool = True) -> HousePlan:
        data = h.model_dump(by_alias=True)
        if touch:
            data["updatedAt"] = now()
        h = HousePlan.model_validate(data)  # re-validate everything before writing
        write_json(self.houses_dir / f"{h.houseId}.json", h.model_dump(by_alias=True))
        return h

    def save_source(self, s: Source) -> None:
        write_json(self.sources_dir / f"{s.sourceId}.json", s.model_dump(by_alias=True))

    def save_lock(self, lock: SplitLock) -> None:
        write_json(self.lock_path, lock.model_dump(by_alias=True))

    def claim_house_id(self) -> str:
        """Next free id, claimed by creating a placeholder with O_EXCL (safe against races)."""
        self.houses_dir.mkdir(parents=True, exist_ok=True)
        existing = [int(p.stem.split("-")[1]) for p in self.houses_dir.glob(f"{self.prefix}-*.json") if p.stem.split("-")[1].isdigit()]
        n = max(existing, default=0) + 1
        while True:
            hid = f"{self.prefix}-{n:06d}"
            try:
                with open(self.houses_dir / f"{hid}.json", "x", encoding="utf-8") as f:
                    f.write("{}")
                return hid
            except FileExistsError:
                n += 1

    def release_house_id(self, house_id: str) -> None:
        """Drop a claimed id whose intake failed (only if nothing was written)."""
        p = self.houses_dir / f"{house_id}.json"
        if p.exists() and p.read_text(encoding="utf-8").strip() == "{}":
            p.unlink()

    def next_source_id(self) -> str:
        existing = [int(p.stem.split("-")[1]) for p in self.sources_dir.glob("SRC-*.json")] if self.sources_dir.exists() else []
        return f"SRC-{max(existing, default=0) + 1:04d}"

    def log_test_evaluation(self, entry: dict) -> int:
        log = json.loads(self.test_log_path.read_text(encoding="utf-8")) if self.test_log_path.exists() else []
        log.append(entry)
        write_json(self.test_log_path, log)
        return len(log)

    # --- validation --------------------------------------------------------------------

    def validate(self, check_files: bool = False) -> RegistryReport:
        from .taxonomy import load_taxonomy

        rep = RegistryReport()
        sources, sp = self._load_dir(self.sources_dir, Source)
        houses, hp = self._load_dir(self.houses_dir, HousePlan)
        rep.errors += sp + hp
        feats = set(load_taxonomy().plan_features)
        by_sha: dict[str, list[str]] = {}
        refs: dict[str, str] = {}
        for h in houses.values():
            w = h.houseId
            if h.houseId.startswith("SYN-") != self.synthetic:
                rep.errors.append(f"{w}: {'real' if self.synthetic else 'synthetic'} house in the {'synthetic' if self.synthetic else 'real'} registry")
            s = sources.get(h.sourceId)
            if s is None:
                rep.errors.append(f"{w}: source {h.sourceId} is not registered")
            else:
                if s.sourceType != h.sourceType:
                    rep.errors.append(f"{w}: sourceType {h.sourceType} differs from its source ({s.sourceType})")
                for flag in ("commercialUseAllowed", "trainingUseAllowed", "redistributionAllowed"):
                    if getattr(h, flag) and not getattr(s, flag):
                        rep.errors.append(f"{w}: {flag} is true but source {s.sourceId}'s agreement does not allow it")
            bad = set(h.features) - feats
            if bad:
                rep.errors.append(f"{w}: unknown features {sorted(bad)} (see taxonomy planFeatures)")
            if h.sourceReference:
                key = f"{h.sourceId}|{h.sourceReference}"
                if key in refs:
                    rep.errors.append(f"{w}: same source reference as {refs[key]} — the same plan registered twice?")
                refs[key] = w
            for d in h.documents:
                by_sha.setdefault(d.sha256, []).append(w)
                if check_files:
                    rep.errors += _file_problems(self.root, h, d)
            if h.annotation.status in ("annotating", "self_reviewed", "expert_reviewed", "accepted") and h.intakeStatus != "ready_for_annotation":
                rep.errors.append(f"{w}: annotation status {h.annotation.status} but intake is {h.intakeStatus}")
        for sha, hs in by_sha.items():
            live = [x for x in hs if houses[x].split != "excluded" and houses[x].intakeStatus != "excluded"]
            if len(set(live)) > 1:
                rep.errors.append(f"the same file is in houses {', '.join(sorted(set(live)))} — keep one, exclude the others")
        # Splits: lock consistency and leakage.
        lock = self.lock()
        for hid, h in houses.items():
            locked = lock.assignments.get(hid, {}).get("split")
            if h.split in TRAINING_SPLITS and locked != h.split:
                rep.errors.append(f"{hid}: split {h.split} differs from the split lock ({locked}) — splits never move")
            if locked and h.split != locked and h.split != "excluded":
                rep.errors.append(f"{hid}: locked to {locked} but recorded as {h.split}")
        for hid in lock.assignments:
            if hid not in houses:
                rep.warnings.append(f"split lock lists {hid}, which is no longer in the registry")
        groups = dedupe.leakage_groups(list(houses.values()))
        members: dict[str, set] = {}
        for hid, g in groups.items():
            if houses[hid].split in TRAINING_SPLITS:
                members.setdefault(g, set()).add(houses[hid].split)
        for g, splits in members.items():
            if len(splits) > 1:
                ids = sorted(h for h, gg in groups.items() if gg == g)
                rep.errors.append(f"data leakage: related houses {', '.join(ids)} are split across {', '.join(sorted(splits))}")
        return rep


def _file_problems(root: Path, h: HousePlan, d) -> list[str]:
    out = []
    src = root / d.sourceFile
    if not src.exists():
        return [f"{d.documentId}: {d.sourceFile} is missing"]
    if dedupe.sha256_file(src) != d.sha256:
        out.append(f"{d.documentId}: {d.sourceFile} no longer matches its sha256 (the original was modified)")
    if d.redaction.redactedFile:
        rf = root / d.redaction.redactedFile
        if not rf.exists():
            out.append(f"{d.documentId}: redacted copy {d.redaction.redactedFile} is missing")
        elif d.redaction.redactedSha256 and dedupe.sha256_file(rf) != d.redaction.redactedSha256:
            out.append(f"{d.documentId}: redacted copy changed since it was recorded")
    if d.annotationFile:
        af = root / d.annotationFile
        if not af.exists():
            out.append(f"{d.documentId}: annotation {d.annotationFile} is missing")
        elif d.annotationSha256 and dedupe.sha256_file(af) != d.annotationSha256:
            out.append(f"{d.documentId}: annotation file changed since it was recorded (re-import it)")
    return out


def write_inventory(root: Path, h: HousePlan) -> Path:
    """houses/<id>/manifest.json: every file of the house with its sha256 and size."""
    from .dataset import house_dir

    hd = house_dir(root, h.houseId)
    files = []
    for p in sorted(hd.rglob("*")):
        if p.is_file() and p.name != "manifest.json" and not p.name.endswith(".tmp"):
            files.append({"path": p.relative_to(root).as_posix(), "sha256": dedupe.sha256_file(p), "bytes": p.stat().st_size})
    out = hd / "manifest.json"
    write_json(out, {"houseId": h.houseId, "checksum": h.checksum, "generatedAt": now(), "files": files})
    return out
