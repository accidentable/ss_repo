"""screening 700 실행 → submission.csv 생성 (제출 대상)."""
from __future__ import annotations

import json

from loader import ROOT, load_screening_tasks
from runner import run_harness, write_submission_csv
from harness import FinalHarness
from eval import validate_payload


def main() -> None:
    screening_tasks = load_screening_tasks()
    payload = run_harness(screening_tasks, FinalHarness, harness_name="scpc2026_harness")
    validate_payload(payload, {str(task["id"]) for task in screening_tasks})

    out_path = ROOT / "submission.csv"
    write_submission_csv(payload, out_path)
    print("wrote:", out_path)
    print("answers:", len(payload["answers"]))
    print("meta:", json.dumps(payload["meta"], ensure_ascii=False))


if __name__ == "__main__":
    main()
