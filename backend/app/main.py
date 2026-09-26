"""guyana-house-3d API.

Serves the hard-coded sample project (site + house). Floor-plan parsing and
persistence come in later milestones.
"""

import json
import os
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .models import HouseModel, ProjectFile, ProjectModel

REPO_ROOT = Path(__file__).resolve().parents[2]
# The frontend bundles the same file, so there is exactly one copy of the sample.
DEFAULT_DATA_DIR = REPO_ROOT / "frontend" / "src" / "data"
DATA_DIR = Path(os.environ.get("HOUSE_DATA_DIR", DEFAULT_DATA_DIR))

HOUSES = {"sample": "sample-house.json"}
PROJECTS = {"sample": "sample-project.json"}

app = FastAPI(title="guyana-house-3d API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(","),
    allow_methods=["GET"],
    allow_headers=["*"],
)


@lru_cache
def load_house(house_id: str) -> HouseModel:
    filename = HOUSES.get(house_id)
    if filename is None:
        raise KeyError(house_id)
    with open(DATA_DIR / filename, encoding="utf-8") as f:
        return HouseModel.model_validate(json.load(f))


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/houses")
def list_houses() -> list[dict[str, str]]:
    return [{"id": hid, "name": load_house(hid).name} for hid in HOUSES]


@app.get("/api/houses/{house_id}", response_model=HouseModel, response_model_exclude_unset=True)
def get_house(house_id: str) -> HouseModel:
    try:
        return load_house(house_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"House '{house_id}' not found") from None


@lru_cache
def load_project(project_id: str) -> ProjectModel:
    filename = PROJECTS.get(project_id)
    if filename is None:
        raise KeyError(project_id)
    with open(DATA_DIR / filename, encoding="utf-8") as f:
        stored = ProjectFile.model_validate(json.load(f))
    return ProjectModel(
        schemaVersion=stored.schemaVersion,
        id=stored.id,
        name=stored.name,
        site=stored.site,
        house=load_house(stored.houseId),
    )


@app.get("/api/projects")
def list_projects() -> list[dict[str, str]]:
    return [{"id": pid, "name": load_project(pid).name} for pid in PROJECTS]


@app.get("/api/projects/{project_id}", response_model=ProjectModel, response_model_exclude_unset=True)
def get_project(project_id: str) -> ProjectModel:
    try:
        return load_project(project_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found") from None
