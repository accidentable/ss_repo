"""Data loading + path resolution. Ported from notebook cell 1 & 3 (logic unchanged)."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

SUBMISSION_SCHEMA = "scpc.final.answer.v1"
FIXED_SLM_ID = "scpc-final-fixed-slm-local-facade"
ROOT = Path(__file__).resolve().parent

if (ROOT / "SCPC2026_Final_data.zip").is_file() and not (ROOT / "data").is_dir():
    with zipfile.ZipFile(ROOT / "SCPC2026_Final_data.zip") as zf:
        zf.extractall(ROOT)

DATA_CANDIDATES = [
    ROOT / "participant" / "data",
    ROOT / "data" / "data",
    ROOT / "data",
    ROOT,
    ROOT.parent / "participant" / "data",
]
DATA_DIR = next((p for p in DATA_CANDIDATES if (p / "screening_tasks.jsonl").is_file()), None)
if DATA_DIR is None:
    checked = "\n".join(str(p) for p in DATA_CANDIDATES)
    raise FileNotFoundError("screening_tasks.jsonl을 찾지 못했습니다. 확인한 위치:\n" + checked)
PACKAGE_DIR = DATA_DIR.parent if DATA_DIR.name == "data" else DATA_DIR


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load_screening_tasks() -> list[dict[str, Any]]:
    return load_jsonl(DATA_DIR / "screening_tasks.jsonl")


def load_dev_tasks() -> list[dict[str, Any]]:
    path = DATA_DIR / "dev_tasks.jsonl"
    return load_jsonl(path) if path.is_file() else []


def load_dev_answers() -> dict[str, Any] | None:
    path = DATA_DIR / "dev_answers.json"
    return load_json(path) if path.is_file() else None


def load_submission_schema() -> dict[str, Any] | None:
    path = PACKAGE_DIR / "submission_schema.json"
    if path.is_file():
        return load_json(path)
    path = DATA_DIR / "submission_schema.json"
    return load_json(path) if path.is_file() else None
