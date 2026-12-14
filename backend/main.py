"""Read-only API for checking the local project and its audited data index."""
import csv
from pathlib import Path
from fastapi import FastAPI

app = FastAPI(title="AquaScope", version="0.1.0")
MANIFEST = Path(__file__).resolve().parents[1] / "data/manifests/FMPD-field-audit.csv"


@app.get("/api/health")
def health():
    return {"name": app.title, "status": "ok", "model_loaded": False}


@app.get("/api/datasets/fmpd")
def summary():
    with MANIFEST.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    return {
        "source": "FMPD",
        "scope": "annotation_index",
        "images": len(rows),
        "candidate_images": sum(int(row["eligible"]) for row in rows),
        "target_boxes": sum(int(row["phytoplankton_boxes"]) for row in rows),
        "non_target_boxes": sum(int(row["non_target_boxes"]) for row in rows),
    }
