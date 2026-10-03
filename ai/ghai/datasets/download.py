"""Cached, logged downloads of public datasets (standard library only).

- Files land in ``<root>/public/<group>/<dataset>/raw/`` and are never modified afterwards.
- A file already present is not downloaded again (``--force`` re-downloads).
- Every file is hashed (sha256) and logged in ``raw/downloads.json`` with its URL and time, plus
  the upstream version (GitHub commit / Hugging Face revision) when the host reports it.
- Research-only datasets are refused unless the caller passes ``accept_research_only``.
- Nothing is downloaded without first printing what and how big (``plan``).
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .registry import PublicDataset, raw_dir

UA = {"User-Agent": "ghai-dataset-tool/0.3 (GuyanaHouse 3D; research)"}
HF = "https://huggingface.co"


class DownloadRefused(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _get(url: str, timeout: int = 60):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout)


def get_json(url: str):
    with _get(url) as r:
        return json.loads(r.read().decode("utf-8")), r.headers


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url: str, dest: Path, *, force: bool = False, progress=print) -> dict:
    """Download url → dest (via a .part file). Returns the log entry."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and not force:
        return {"url": url, "file": dest.name, "bytes": dest.stat().st_size, "cached": True}
    part = dest.with_suffix(dest.suffix + ".part")
    t0 = time.time()
    with _get(url, timeout=120) as r, part.open("wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done, last = 0, 0.0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if time.time() - last > 5:
                last = time.time()
                progress(f"  {dest.name}: {done / 1e6:.0f} MB" + (f" of {total / 1e6:.0f} MB" if total else ""))
    part.replace(dest)
    return {"url": url, "file": dest.name, "bytes": dest.stat().st_size, "sha256": sha256_file(dest), "seconds": round(time.time() - t0, 1), "at": _now()}


def _log(raw: Path, entries: list[dict], version: dict | None) -> None:
    p = raw / "downloads.json"
    log = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"files": {}, "versions": []}
    for e in entries:
        if not e.get("cached"):
            log["files"][e["file"]] = e
    if version and version not in log["versions"]:
        log["versions"].append(version)
    p.write_text(json.dumps(log, indent=2), encoding="utf-8")


def _hf_parts(u: str) -> tuple[str, str]:
    # hf://datasets/<owner>/<name>/<path…>
    rest = u[len("hf://datasets/"):]
    owner, name, *path = rest.split("/")
    return f"{owner}/{name}", "/".join(path)


def hf_list(repo: str, path: str) -> list[dict]:
    """Files under a folder of a Hugging Face dataset repo (follows pagination)."""
    url = f"{HF}/api/datasets/{repo}/tree/main/{urllib.parse.quote(path)}"
    out: list[dict] = []
    while url:
        items, headers = get_json(url)
        out += [i for i in items if i.get("type") == "file"]
        url = None
        link = headers.get("Link") or ""
        for part in link.split(","):
            if 'rel="next"' in part:
                url = part[part.find("<") + 1 : part.find(">")]
    return out


def hf_version(repo: str) -> dict | None:
    try:
        info, _ = get_json(f"{HF}/api/datasets/{repo}")
        return {"host": "huggingface", "repo": repo, "revision": info.get("sha"), "lastModified": info.get("lastModified"), "checkedAt": _now()}
    except Exception:  # noqa: BLE001 - version info is best effort
        return None


def github_version(repo_url: str) -> dict | None:
    try:
        owner_repo = repo_url.rstrip("/").split("github.com/")[1]
        info, _ = get_json(f"https://api.github.com/repos/{owner_repo}/commits/HEAD")
        return {"host": "github", "repo": owner_repo, "commit": info.get("sha"), "date": info.get("commit", {}).get("committer", {}).get("date"), "checkedAt": _now()}
    except Exception:  # noqa: BLE001
        return None


def _github_find(repo_url: str, name: str) -> str | None:
    """Locate a file anywhere in a GitHub repository (the file list moves between releases)."""
    try:
        owner_repo = repo_url.rstrip("/").split("github.com/")[1]
        tree, _ = get_json(f"https://api.github.com/repos/{owner_repo}/git/trees/HEAD?recursive=1")
        for t in tree.get("tree", []):
            if t.get("type") == "blob" and t["path"].rsplit("/", 1)[-1].lower() == name.lower():
                return f"https://github.com/{owner_repo}/raw/HEAD/{urllib.parse.quote(t['path'])}"
    except Exception:  # noqa: BLE001
        return None
    return None


def plan(d: PublicDataset) -> str:
    dl = d.download
    if not dl:
        return f"{d.name}: no download information"
    lines = [f"{d.name} [{d.group}] — licence: {d.license}", f"  size: {dl.approxSize or 'unknown'}"]
    if dl.smallestUsefulSubset:
        lines.append(f"  subset: {dl.smallestUsefulSubset}")
    lines += [f"  {u}" for u in dl.urls]
    if dl.instructions:
        lines.append(f"  note: {dl.instructions}")
    return "\n".join(lines)


def download(d: PublicDataset, root: Path, *, accept_research_only: bool = False, force: bool = False, all_files: bool = False, progress=print) -> Path:
    if not d.ingested or not d.download:
        raise DownloadRefused(f"{d.id} has no adapter yet (registry entry only)")
    if not d.shippable and not accept_research_only:
        raise DownloadRefused(f"{d.id} is {d.group} ({d.commercialUse} commercial use). Pass --accept-research-only to download it for research; "
                              "it will be kept in the research_only folder and never used by a commercial training run.")
    raw = raw_dir(root, d)
    raw.mkdir(parents=True, exist_ok=True)
    dl = d.download
    entries: list[dict] = []
    version = None
    if dl.method == "manual" and d.adapter != "ghai-synthetic":
        if d.id == "cubicasa5k" and accept_research_only:
            entries.append(fetch(dl.urls[0], raw / "cubicasa5k.zip", force=force, progress=progress))
        else:
            raise DownloadRefused(f"{d.id}: manual download. {dl.instructions or ''}")
    elif dl.method == "http":
        for u in dl.urls:
            name = Path(urllib.parse.urlparse(u).path).name
            try:
                entries.append(fetch(u, raw / name, force=force, progress=progress))
            except Exception as first:  # noqa: BLE001
                err: Exception = first
                if name.lower().endswith(".zip") or name == "split.json":
                    alt = _github_find(d.sourceUrl, name) if "github.com" in d.sourceUrl else None
                    if alt and alt != u:
                        progress(f"  {name} not at {u}; found it at {alt}")
                        try:
                            entries.append(fetch(alt, raw / name, force=force, progress=progress))
                            continue
                        except Exception as second:  # noqa: BLE001
                            err = second
                    raise DownloadRefused(f"could not download {u}: {err}. {dl.instructions or ''}") from err
                progress(f"  (skipped {name}: {err})")
        if "github.com" in d.sourceUrl:
            version = github_version(d.sourceUrl)
    elif dl.method == "huggingface_files":
        urls = list(dl.urls)
        repo = _hf_parts(urls[0])[0]
        if all_files and d.id == "floorplan-vlm":
            urls += [f"hf://datasets/{repo}/data/train-0000{i}-of-00004.parquet" for i in range(4)]
        for u in urls:
            repo, path = _hf_parts(u)
            if Path(path).suffix:  # a single file
                files = [{"path": path}]
            else:
                files = hf_list(repo, path)
                progress(f"  {path}: {len(files)} files")
            for f in files:
                url = f"{HF}/datasets/{repo}/resolve/main/{urllib.parse.quote(f['path'])}"
                e = fetch(url, raw / f["path"], force=force, progress=progress)
                e["file"] = f["path"]
                entries.append(e)
        version = hf_version(repo)
    _log(raw, entries, version)
    for z in raw.glob("*.zip"):
        target = raw / (z.stem + "_unzipped")
        if not target.exists():
            progress(f"  unzipping {z.name} …")
            tmp = raw / (z.stem + "_unzipping")
            if tmp.exists():
                shutil.rmtree(tmp)
            with zipfile.ZipFile(z) as zf:
                zf.extractall(tmp)
            tmp.replace(target)
    return raw
