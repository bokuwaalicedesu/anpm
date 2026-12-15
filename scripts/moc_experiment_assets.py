"""Collect delivered artifacts by answering engine; preserve original research evidence."""
from hashlib import sha256
from pathlib import Path
import json
import shutil


def asset_views(study):
    """Named experiment arms, or the historic Inkling/ANPM pair for ordinary studies."""
    source = Path(study) / "assets" / "views.json"
    if not source.exists():
        return {"Compared engines": {"inkling":"Inkling 2 Mini", "anpm":None}}
    try:
        rows = json.loads(source.read_bytes())
        views = {}
        for item in rows:
            arms = {}
            for entry in item["arms"]:
                key, label = entry["directory"], entry["label"]
                if (not isinstance(key,str) or not key or key.startswith(".") or Path(key).name != key
                        or not isinstance(label,str) or not label or key in arms):
                    raise ValueError("Invalid asset arm")
                arms[key] = label
            if not 1 <= len(arms) <= 2 or not item["label"] or item["label"] in views:
                raise ValueError("Invalid asset view")
            views[item["label"]] = arms
        return views
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def asset_files(study):
    root = (Path(study) / "assets").resolve()
    result = {}
    def collect(directory, label, arm):
        if not directory.is_dir() or not directory.resolve().is_relative_to(root):
            return
        for file in sorted(directory.rglob("*")):
            relative = file.relative_to(directory)
            if any(part.startswith(".") for part in relative.parts):
                continue
            if file.is_file() and file.resolve().is_relative_to(directory):
                key = (label / relative).as_posix()
                result.setdefault(key, {})[arm] = file

    arms = list(dict.fromkeys(arm for view in asset_views(study).values() for arm in view))
    if not arms:
        return {}
    for arm in arms:
        collect(root / arm, Path(), arm)
    for case in sorted((root / "cases").glob("*")):
        for arm in arms:
            collect(case / arm, Path("cases") / case.name, arm)
    for lesson in sorted((root / "training").glob("*")):
        collect(lesson, Path("training") / lesson.name, "inkling")
    return result


def collect_grounded_assets(study, phases):
    """Collect only delivered outputs or their verified renders, never the input photographs."""
    study = Path(study)
    for phase, rows in phases.items():
        for row in rows:
            filename = row.get("artifact")
            if not filename:
                continue
            if Path(filename).name != filename or Path(phase).name != phase:
                raise ValueError("Expected a local phase and artifact filename")
            group = "anpm" if row.get("execution") is not None else "inkling"
            source = study / phase / filename
            if not source.is_file():
                raise ValueError(f"Missing recorded artifact {source}")
            files = [source]
            preview = source.with_name(source.stem+"-render.png")
            if preview.is_file():
                files.append(preview)
            for file in files:
                dest = study / "assets" / group / file.name
                if dest.exists() and sha256(file.read_bytes()).digest() != sha256(dest.read_bytes()).digest():
                    # A fallback can produce a different artifact for the same case on a later pass.
                    dest = dest.parent / phase / file.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists():
                    shutil.copyfile(file, dest)
