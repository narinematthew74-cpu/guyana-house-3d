"""Licence / provenance registry of public datasets (ghx.public-datasets/1).

``ai/datasets/registry/public-datasets.json`` (committed) lists every public dataset we know
about, ingested or not, with its licence as checked, its upstream source and its GROUP:

- ``commercial_compatible``: the licence allows commercial use and nothing upstream is known
  to forbid it. Only these (plus permissive synthetic data) may train a model we ship.
- ``research_only``: non-commercial, unclear, or derived from something restricted. Usable
  for experiments and comparison; a model that saw any of it is marked research-only.
- ``synthetic``: generated layouts (ours or a dataset's).

Data lives OUTSIDE Git, by group: ``<root>/public/<group>/<dataset>/raw`` (downloads, never
modified) and ``…/prepared`` (examples.jsonl, rendered images, masks).

Training profiles say which groups a run may read. The default profile never includes
research-only data.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .example import DatasetGroup

AI_DIR = Path(__file__).resolve().parent.parent.parent
REGISTRY_FILE = AI_DIR / "datasets" / "registry" / "public-datasets.json"

CommercialUse = Literal["allowed", "not_allowed", "unclear"]
Derivative = Literal["original", "derived", "derived_from_restricted"]
Use = Literal["production_training", "research", "benchmark", "structured_reasoning", "geometry_validation", "taxonomy_reference"]


class Download(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: Literal["http", "huggingface_files", "manual"]
    urls: List[str] = Field(default_factory=list)
    approxSize: Optional[str] = None
    smallestUsefulSubset: Optional[str] = None
    instructions: Optional[str] = None


class PublicDataset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    sourceUrl: str
    author: str
    license: str
    licenseUrl: Optional[str] = None
    licenseCheckedOn: str
    licenseEvidence: str
    commercialUse: CommercialUse
    allowedUse: List[Use]
    attributionRequired: bool
    attribution: Optional[str] = None
    upstreamDataset: Optional[str] = None
    upstreamLicense: Optional[str] = None
    derivativeStatus: Derivative
    group: DatasetGroup
    synthetic: bool = False
    reviewFlags: List[str] = Field(default_factory=list, description="open licence/provenance questions; a model trained on a flagged dataset needs them acknowledged before release")
    ingested: bool = Field(False, description="an adapter exists and the dataset can be downloaded/prepared")
    adapter: Optional[str] = None
    download: Optional[Download] = None
    contents: Optional[str] = None
    canonicalSplits: Optional[str] = None
    knownIssues: List[str] = Field(default_factory=list)
    privacy: Optional[str] = None
    sameImagesAs: List[str] = Field(default_factory=list, description="datasets containing the same drawings: never combined in one run (leakage)")

    @model_validator(mode="after")
    def _consistent(self):
        if self.group == "commercial_compatible":
            if self.commercialUse != "allowed":
                raise ValueError(f"{self.id}: commercial_compatible needs commercialUse=allowed (is {self.commercialUse})")
            if self.derivativeStatus == "derived_from_restricted":
                raise ValueError(f"{self.id}: derived from a restricted upstream dataset cannot be commercial_compatible")
            if self.synthetic:
                raise ValueError(f"{self.id}: synthetic data belongs in the synthetic group")
        if "production_training" in self.allowedUse and (self.commercialUse != "allowed" or self.derivativeStatus == "derived_from_restricted"):
            raise ValueError(f"{self.id}: production_training needs commercial use allowed and an unrestricted upstream")
        if self.group == "synthetic" and not self.synthetic:
            raise ValueError(f"{self.id}: the synthetic group is for generated data (set synthetic=true)")
        if self.derivativeStatus != "original" and not self.upstreamDataset:
            raise ValueError(f"{self.id}: a derived dataset must name its upstreamDataset")
        if self.ingested and not self.adapter:
            raise ValueError(f"{self.id}: ingested datasets need an adapter")
        return self

    @property
    def shippable(self) -> bool:
        """May a model we sell be trained on this? (commercial licence, clean upstream)"""
        return self.commercialUse == "allowed" and self.derivativeStatus != "derived_from_restricted" and self.group != "research_only"


class PublicRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    schema_: Literal["ghx.public-datasets/1"] = Field("ghx.public-datasets/1", alias="schema")
    updated: str
    datasets: List[PublicDataset]

    @model_validator(mode="after")
    def _unique(self):
        ids = [d.id for d in self.datasets]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate dataset ids")
        for d in self.datasets:
            for o in d.sameImagesAs:
                if o not in ids:
                    raise ValueError(f"{d.id}: sameImagesAs names unknown dataset {o}")
        return self

    def get(self, ds_id: str) -> PublicDataset:
        for d in self.datasets:
            if d.id == ds_id:
                return d
        raise KeyError(f"unknown dataset '{ds_id}' (see python -m ghai datasets list)")


def load(path: Path | None = None) -> PublicRegistry:
    return PublicRegistry.model_validate(json.loads(Path(path or REGISTRY_FILE).read_text(encoding="utf-8")))


# --- training profiles ----------------------------------------------------------------------------

PROFILES: Dict[str, dict] = {
    "commercial_compatible": {"groups": ("commercial_compatible",), "description": "commercial-licence public data only (default)"},
    "all-allowed": {"groups": ("commercial_compatible", "synthetic"), "description": "commercial-licence public data + permissively licensed synthetic data"},
    "research_only": {"groups": ("research_only",), "description": "research-only datasets (non-commercial / restricted upstream); the model can never ship"},
}
DEFAULT_PROFILE = "commercial_compatible"


def datasets_for(reg: PublicRegistry, profile: str, only: list[str] | None = None) -> list[PublicDataset]:
    """Ingested datasets a profile may use. ``only`` narrows the list but can never widen it:
    asking for a research-only dataset under a commercial profile is an error, not a silent add."""
    if profile not in PROFILES:
        raise ValueError(f"unknown profile '{profile}': {', '.join(PROFILES)}")
    groups = PROFILES[profile]["groups"]
    allowed = [d for d in reg.datasets if d.ingested and d.group in groups]
    if profile != "research_only":
        allowed = [d for d in allowed if d.commercialUse == "allowed" and d.derivativeStatus != "derived_from_restricted"]
    if only:
        ids = {d.id for d in allowed}
        bad = [o for o in only if o not in ids]
        if bad:
            raise ValueError(f"profile '{profile}' may not use: {', '.join(bad)} (check the dataset's group/licence with 'datasets inspect')")
        allowed = [d for d in allowed if d.id in only]
    # Same drawings in two datasets = leakage between them; keep the first one listed.
    out: list[PublicDataset] = []
    for d in allowed:
        if any(d.id in o.sameImagesAs or o.id in d.sameImagesAs for o in out):
            continue
        out.append(d)
    return out


def lineage(datasets: list[PublicDataset]) -> dict:
    """What a model trained on these datasets may be used for."""
    research = [d.id for d in datasets if not d.shippable]
    flags = sorted({f"{d.id}: {f}" for d in datasets for f in d.reviewFlags})
    return {
        "datasets": [d.id for d in datasets],
        "licences": {d.id: d.license for d in datasets},
        "attribution": {d.id: d.attribution for d in datasets if d.attributionRequired},
        "licenceClass": "research_only" if research else "commercial_compatible",
        "researchOnlyBecause": research,
        "reviewFlags": flags,
    }


# --- local storage --------------------------------------------------------------------------------


def data_dir(root: Path, d: PublicDataset) -> Path:
    return Path(root) / "public" / d.group / d.id


def raw_dir(root: Path, d: PublicDataset) -> Path:
    return data_dir(root, d) / "raw"


def prepared_dir(root: Path, d: PublicDataset) -> Path:
    return data_dir(root, d) / "prepared"
