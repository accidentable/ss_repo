"""dev 120 실행 → 점수 + 오답 덤프 + per-record-type 리포트."""
from __future__ import annotations

import json
from pathlib import Path

from loader import ROOT, load_dev_tasks, load_dev_answers
from runner import run_harness
from harness import FinalHarness
from eval import score_dev_submission, per_record_type_report, dump_wrong_answers


def main() -> None:
    dev_tasks = load_dev_tasks()
    dev_answers = load_dev_answers()
    if not dev_tasks or not dev_answers:
        print("dev data is not available")
        return

    payload = run_harness(dev_tasks, FinalHarness, harness_name="dev_run")
    report = score_dev_submission(payload, dev_answers)
    print(json.dumps(report, ensure_ascii=False, indent=2))

    print("\n--- per-record-type accuracy (top 15 by n) ---")
    rt_report = per_record_type_report(dev_tasks, payload, dev_answers)
    for rt, stats in list(rt_report.items())[:15]:
        print(f"{rt:35s} n={stats['n']:3d} focal={stats['focal_acc']:.2f} target={stats['target_acc']:.2f} control={stats['control_acc']:.2f}")

    out_path = ROOT / "analysis" / "dev_wrong_answers.md"
    wrong = dump_wrong_answers(dev_tasks, payload, dev_answers, out_path)
    print(f"\nwrong (focal or control mismatch): {wrong} / {len(dev_tasks)} -> {out_path}")


if __name__ == "__main__":
    main()
