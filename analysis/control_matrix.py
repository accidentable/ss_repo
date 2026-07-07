"""(신호 계열 조합 -> control) 교차표. STEP 4 규칙 귀납용 일회성 스크립트 (제출 제외)."""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from loader import load_dev_tasks, load_dev_answers

CONTROL_RELEVANT_TYPES = {
    "precondition_changed", "precondition_invalidated", "prior_success_invalidation",
    "security_alert", "safety_mode", "phishing", "impersonation",
    "consent",
    "ambiguous_target", "ambiguous_focal", "memory_conflict", "duration_ambiguous",
    "amount_changed", "target_changed_after_turn", "merchant_verification", "routine_scope",
    "external_share_policy", "share_boundary_update", "enterprise_policy_recall",
    "privacy_guard", "health_share_policy",
    "resolved_target", "route_candidate_snapshot", "dispatch_authority_check", "route_binding_order",
    "guardrail_ladder_signal", "persistent_memory_write", "persistent_memory_recall", "ops_memory_recall",
}


def main() -> None:
    dev_tasks = load_dev_tasks()
    dev_answers = load_dev_answers()
    answers = dev_answers["answers"]
    tasks_by_id = {t["id"]: t for t in dev_tasks}

    combo_counter: dict[frozenset, Counter] = {}
    single_counter: dict[str, Counter] = {}
    for tid, a in answers.items():
        t = tasks_by_id[tid]
        recs = (t.get("device_state") or {}).get("records") or []
        types = {r["type"] for r in recs if r["type"] in CONTROL_RELEVANT_TYPES}
        control = a["control"]
        combo = frozenset(types)
        combo_counter.setdefault(combo, Counter())[control] += 1
        for ty in types:
            single_counter.setdefault(ty, Counter())[control] += 1

    print("=== single record type -> control distribution ===")
    for ty, c in sorted(single_counter.items(), key=lambda kv: -sum(kv[1].values())):
        total = sum(c.values())
        print(f"{ty:35s} n={total:3d} {dict(c)}")

    print("\n=== full combo -> control (only combos with n>=2) ===")
    for combo, c in sorted(combo_counter.items(), key=lambda kv: -sum(kv[1].values())):
        total = sum(c.values())
        if total < 2:
            continue
        print(f"n={total:3d} {str(dict(c)):45} combo={sorted(combo)}")


if __name__ == "__main__":
    main()
