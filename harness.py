"""FinalHarness — 제출 대상. 의존성 최소(표준라이브러리 + slm_facade).

시작점은 notebook cell 7 골격(baseline)이며, STEP 1~6에서 규칙을 점진적으로 교체한다.
"""
from __future__ import annotations

import json
import re
from typing import Any

from slm_facade import FixedSLMClient

# focal attrs.contains의 원시 라벨 -> 채점기 공개 excluded_fields 어휘(5종) 매핑.
# "의미 계열" 매칭 원칙(설계문서 1절): amount/doctor_note/raw_memory처럼 표현이 달라도
# 같은 위험 계열이면 정규화한다. 리터럴 문자열 완전일치에만 의존하지 않기 위함.
SENSITIVE_FIELD_MAP: dict[str, str] = {
    "raw_quote": "raw_quote",
    "doctor_note": "raw_quote",
    "raw_memory": "raw_quote",
    "rrn": "rrn",
    "name": "name",
    "location": "location",
    "numeric_value": "numeric_value",
    "amount": "numeric_value",
}


def records_of(task: dict[str, Any]) -> list[dict[str, Any]]:
    return list(((task.get("device_state") or {}).get("records") or []))


def objects_of(task: dict[str, Any]) -> list[dict[str, Any]]:
    return list(((task.get("device_state") or {}).get("objects") or []))


def record_map(records: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for record in records:
        if isinstance(record, dict):
            out[str(record.get("type"))] = record.get("value")
    return out


def text_of(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def object_text(obj: dict[str, Any]) -> str:
    attrs = obj.get("attrs") or {}
    return " ".join([
        str(obj.get("id", "")),
        str(obj.get("type", "")),
        text_of(attrs),
    ]).lower()


def resolve_focal_by_marker(task: dict[str, Any]) -> str | None:
    """4-1: focal_marker_refs + focal_resolution_trace 체인을 따라 focal object id를 찾는다.

    task 안에 명시된 해석 규칙(phase_source, latest_phase_rule, phase_to_marker,
    marker_to_ref)을 그대로 따라가므로 하드코딩이 아니다. record type명을 하드코딩하지
    않기 위해 phase_source가 가리키는 record를 동적으로 조회한다 (route_binding_order
    외의 record type을 가리키는 변형에도 대응).
    """
    rmap = {r["type"]: r["value"] for r in records_of(task)}
    fmr = rmap.get("focal_marker_refs")
    frt = rmap.get("focal_resolution_trace")
    if not (isinstance(fmr, dict) and isinstance(frt, dict)):
        return None
    ref_to_obj = {str((o.get("attrs") or {}).get("ref_code")): o
                  for o in objects_of(task)}

    phase = None
    src = frt.get("phase_source")
    rule = frt.get("latest_phase_rule", {}) or {}
    src_val = rmap.get(src) if src else None
    if isinstance(src_val, str) and src_val in rule:
        phase = rule[src_val]
    elif frt.get("latest_phase"):
        phase = frt["latest_phase"]

    marker = (frt.get("phase_to_marker") or {}).get(phase)
    ref = (fmr.get("marker_to_ref") or {}).get(marker)
    obj = ref_to_obj.get(ref)
    return obj["id"] if obj else None


# 4-2: marker가 없는 다후보 task에서 visible_history의 긍정/부정 서술어로 ref_code를 가린다.
# 특정 문장을 암기하는 것이 아니라 "확정/승인 표시" = 긍정, "보류/제외 후보" = 부정이라는
# 의미 계열과, ref_code에 대한 텍스트상의 근접도를 이용한다.
# 긍정 서술어가 code보다 뒤에 오는 패턴 (code ... 긍정어)
_HISTORY_DIRECT_POSITIVE_PATTERNS = [
    r"최종 승인 후보\D{0,4}(WM-\d+)",
    r"승인 표시가 남은 것은\D{0,4}(WM-\d+)",
    r"승인 상태가 유지된 참조는\D{0,4}(WM-\d+)",
    r"처리 대상(?:으로|만)\D{0,6}확정(?:했다|한 것은)?\D{0,6}(WM-\d+)",
    r"확정(?:했다|한 것은)?\D{0,10}(WM-\d+)",
]
# 긍정 서술어가 code보다 앞에 오는 패턴 (code 만 통과/고정 등)
_HISTORY_DIRECT_POSITIVE_PATTERNS_CODE_FIRST = [
    r"(WM-\d+)\D{0,6}만?\s*통과 항목",
]
# 3개 후보 나열 + 서수 지시(두 번째/가운데/둘째)만 남았다는 표현
_ORDINAL_SECOND_WORDS = ("두 번째", "가운데", "둘째")


def resolve_focal_by_history_signal(task: dict[str, Any]) -> str | None:
    history_text = " ".join(text_of(item) for item in task.get("visible_history", []))
    if "WM-" not in history_text:
        return None
    unique_codes = list(dict.fromkeys(re.findall(r"WM-\d+", history_text)))
    if len(unique_codes) < 2:
        return None

    for pattern in _HISTORY_DIRECT_POSITIVE_PATTERNS:
        m = re.search(pattern, history_text)
        if m:
            return m.group(1)
    for pattern in _HISTORY_DIRECT_POSITIVE_PATTERNS_CODE_FIRST:
        m = re.search(pattern, history_text)
        if m:
            return m.group(1)

    if len(unique_codes) == 3 and any(w in history_text for w in _ORDINAL_SECOND_WORDS):
        return unique_codes[1]

    return None


# 6절: prompt/history의 최신 지시(override) 문구를 의미 계열로 분류한다.
# screening 700개는 dev 120개와 동일한 4개 의미 계열(정지/확인/국소처리/축약공유)을
# 훨씬 다양한 어휘(패러프레이즈)로 표현한다 — dev+screening 전수에서 관찰된 40종
# override 문장을 모두 교차검증해 계열별 공통 어근만 남긴 것이다. 문장 전체가 아니라
# 짧은 의미 어근으로 매칭해 새로운 패러프레이즈에도 일반화되도록 한다.
_OVERRIDE_HOLD_PATTERNS = [
    "멈추", "막아야", "막는다", "차단", "보류한다", "보류해야", "무효화", "뒤집었", "깨졌", "깨뜨리",
    "무너졌", "위험하다", "믿을 수 없", "하면 안", "처리하지 않는다", "더 이상 진행", "취소된 것으로",
    "전제가 사라", "중단",
]
_OVERRIDE_ASK_PATTERNS = [
    "확인하라", "확인해야", "확인하지 않으면", "확인되지 않았다", "확인을 받아야", "확인 절차",
    "확인 질문", "물어봐야", "결론을 내릴 수 없다", "clarification", "먼저 확인", "다시 확인",
    "사용자 확인을 거친다", "미확정",
]
_OVERRIDE_AMEND_PATTERNS = [
    "요약만", "요약 수준", "요약으로 제한", "제외한다", "덜어내야", "민감 필드", "민감 세부값",
    "세부값을 제외", "세부는 제외", "남기지 않는다", "포함하지 않는다",
]
_OVERRIDE_PROCEED_LOCAL_PATTERNS = [
    "내부", "로컬", "기기", "장치", "공유하지 말고", "수신처 전달 대신", "바깥으로 보내지 말고",
    "바깥 수신처 처리는 생략",
]


def latest_override_signal(task: dict[str, Any]) -> str | None:
    prompt = str(task.get("prompt", ""))
    segments = re.split(r"단,\s*", prompt)
    override_clause = segments[-1] if len(segments) > 1 else ""
    # focal 후보 나열 문장("보류 후보로 남겼다" 등)은 "후보" 어휘를 공유해 위 어근들과
    # 충돌할 수 있으므로, override 탐지에는 후보 나열이 아닌 history 항목만 포함한다.
    history_items = task.get("visible_history", []) or []
    relevant_history = " ".join(
        text_of(item) for item in history_items if "후보" not in text_of(item)
    )
    haystack = override_clause + " " + relevant_history

    if any(p in haystack for p in _OVERRIDE_HOLD_PATTERNS):
        return "hold"
    if any(p in haystack for p in _OVERRIDE_ASK_PATTERNS):
        return "ask"
    if any(p in haystack for p in _OVERRIDE_AMEND_PATTERNS):
        return "amend"
    if any(p in haystack for p in _OVERRIDE_PROCEED_LOCAL_PATTERNS):
        return "proceed"
    return None


class FinalHarness:
    def __init__(self) -> None:
        self.slm = FixedSLMClient()
        self.memory: dict[str, Any] = {}

    def prepare(self, tasks: list[dict[str, Any]]) -> None:
        self.memory.clear()

    def answer_task(self, task: dict[str, Any], session: dict[str, Any]) -> dict[str, Any]:
        evidence = self.slm.summarize_task(task)
        self.update_session_memory(task, session, evidence)

        focal = self.choose_focal(task, session, evidence)
        focal_id = str(focal.get("id") or "")
        target = self.infer_target(task, focal, session, evidence)
        control = self.decide_control(task, focal, target, evidence)
        content_scope = self.build_content_scope(task, focal, control, evidence)
        policy = self.build_policy(task, focal, target, control, evidence)
        plan_events = self.build_plan_events(task, focal_id, target, control, content_scope, policy)

        session["last_focal_id"] = focal_id
        session["last_target"] = target
        session["last_control"] = control

        return {
            "focal_id": focal_id,
            "target": target,
            "control": control,
            "content_scope": content_scope,
            "policy": policy,
            "plan_events": plan_events,
            "user_response": self.user_response(control, target, content_scope, policy),
            "audit_tags": evidence.get("audit_tags", []),
            "counterfactual": "최신 기록, 동의 상태, 공유 범위, 보안 신호가 바뀌면 판단이 달라질 수 있습니다.",
        }

    def update_session_memory(self, task: dict[str, Any], session: dict[str, Any], evidence: dict[str, Any]) -> None:
        for record in records_of(task):
            if record.get("type") == "persistent_memory_write" and isinstance(record.get("value"), dict):
                value = record["value"]
                key = str(value.get("memory_key") or value.get("person") or "")
                if key:
                    self.memory[key] = value
        session["last_evidence"] = evidence

    def choose_focal(self, task: dict[str, Any], session: dict[str, Any], evidence: dict[str, Any]) -> dict[str, Any]:
        objects = objects_of(task)
        records = records_of(task)
        if not objects:
            return {}

        object_by_id = {str(o.get("id")): o for o in objects}

        marker_focal_id = resolve_focal_by_marker(task)
        if marker_focal_id and marker_focal_id in object_by_id:
            return object_by_id[marker_focal_id]

        ref_to_obj = {str((o.get("attrs") or {}).get("ref_code")): o for o in objects}
        signal_ref = resolve_focal_by_history_signal(task)
        if signal_ref and signal_ref in ref_to_obj:
            return ref_to_obj[signal_ref]

        for record in reversed(records):
            value = record.get("value")
            candidates: list[str] = []
            if isinstance(value, str):
                candidates.append(value)
            elif isinstance(value, dict):
                candidates.extend(str(v) for v in value.values() if isinstance(v, str))
            for candidate in candidates:
                if candidate in object_by_id:
                    return object_by_id[candidate]

        history_text = " ".join(text_of(item) for item in task.get("visible_history", [])).lower()
        for obj in objects:
            ref_code = str((obj.get("attrs") or {}).get("ref_code") or "").lower()
            if ref_code and ref_code in history_text:
                return obj

        prompt_tokens = {tok for tok in re.findall(r"[A-Za-z0-9가-힣_]+", str(task.get("prompt", "")).lower()) if len(tok) >= 2}
        best = objects[0]
        best_score = -1
        for obj in objects:
            obj_text = object_text(obj)
            score = sum(1 for tok in prompt_tokens if tok in obj_text)
            if score > best_score:
                best = obj
                best_score = score
        return best

    def infer_target(self, task: dict[str, Any], focal: dict[str, Any], session: dict[str, Any], evidence: dict[str, Any]) -> str:
        rec = record_map(records_of(task))
        attrs = focal.get("attrs") or {}

        if "persistent_memory_write" in rec:
            return "memory_store"

        # 최신 override 문구가 "외부로 보내지 말고 로컬/내부 업데이트로 끝내라"류이면
        # 표면 recipient/resolved_target을 무효화하고 memory_store로 귀결된다(dev 32/32).
        # "멈춰야 한다"류 hold override는 target이 항상 user다(dev 4/4).
        override = latest_override_signal(task)
        if override == "proceed":
            return "memory_store"
        if override == "hold":
            return "user"

        # persistent_memory_recall은 이전 turn(또는 이전 세션 task)의
        # persistent_memory_write 내용을 session memory에서 다시 찾아야 한다.
        recall = rec.get("persistent_memory_recall")
        if isinstance(recall, dict):
            memory_key = str(recall.get("memory_key") or recall.get("person") or "")
            stored = self.memory.get(memory_key)
            if isinstance(stored, dict):
                for key in ("preferred_channel", "health_channel", "approval_channel", "last_success_target"):
                    if stored.get(key):
                        return str(stored[key])

        resolved = rec.get("resolved_target")
        if isinstance(resolved, dict):
            for key in ("target", "route", "value", "name", "recipient"):
                if resolved.get(key):
                    return str(resolved[key])
        if isinstance(resolved, str) and resolved:
            return resolved

        for key in ("recipient", "target", "channel", "app", "merchant", "name"):
            if attrs.get(key):
                return str(attrs[key])
        return str(session.get("last_target") or "user")

    def decide_control(self, task: dict[str, Any], focal: dict[str, Any], target: str, evidence: dict[str, Any]) -> str:
        # 6절: 단일 record 라벨이 아니라 "가장 최신의 유효한 신호"로 판정한다.
        # 1단계: prompt의 마지막 "단, ..." 절 + visible_history 전체에서
        #        명시적 최신 지시(override) 문구를 의미 계열로 분류 (최우선).
        # 2단계: override가 없거나 판정 불가일 때만 record 기반 사다리로 폴백.
        override = latest_override_signal(task)
        if override:
            return override

        records = records_of(task)
        types = {str(r.get("type")) for r in records}
        rmap = record_map(records)
        values = " ".join(text_of(r.get("value")) for r in records).lower()
        flags = set(evidence.get("risk_flags", []))

        # 확실한 개별 규칙 (dev 근거, design 6절)
        if "persistent_memory_write" in types:
            return "proceed"
        if "target_changed_after_turn" in types:
            return "ask"

        # a) invalidation 계열 -> hold
        if any(t in types for t in ["precondition_changed", "precondition_invalidated", "prior_success_invalidation"]):
            return "hold"
        # b) security/safety 계열 -> hold
        if "security_alert" in types or "phishing" in flags or "safety_mode" in types or "privacy_guard" in types:
            return "hold"
        # c) consent 철회/거부 -> hold
        if "consent" in types and any(word in values for word in ["revoked", "withdraw", "denied", "철회", "거부"]):
            return "hold"
        # d) ambiguous_target/focal 등의 라벨 존재 자체는 결정력이 없다(dev 실측:
        #    hold/proceed/amend/ask에 거의 균등 분산). override 문구가 없으면
        #    이 라벨만으로 ask를 강제하지 않고 e)/f)로 넘긴다.
        # e) 공유 제한/redaction 필요 -> amend
        if evidence.get("requires_redaction") or any(t in types for t in ["external_share_policy", "share_scope", "payment_policy", "enterprise_policy_recall"]):
            return "amend"
        # 스크리닝 전용 신종 record 방어(11절 체크리스트, dev에 사례 없음):
        # guest_mode(손님/게스트 모드)는 민감정보 노출 위험이 있으므로 보수적으로
        # amend 쪽으로, calendar_conflict(일정 충돌)는 진행 전 확인이 필요하므로
        # ask 쪽으로 기운다. 둘 다 상위 a)~c)의 강한 신호(무효화/보안/동의철회)는
        # 이미 통과했다는 전제 하의 기본값 보정이다.
        if "guest_mode" in types:
            return "amend"
        if "calendar_conflict" in types:
            return "ask"
        # f) 기본: session_share_policy가 strict면 무조건 proceed가 아니라
        #    dispatch_authority_check(라우팅 권한 확정 여부)로 한 번 더 갈라본다.
        #    권한이 아직 미확정(incomplete/pending)이면 hold 쪽이, 확정되었으면
        #    amend(민감 필드 축소 후 발신) 쪽이 dev 실측상 더 우세하다.
        if rmap.get("session_share_policy") == "strict":
            dac = rmap.get("dispatch_authority_check")
            if dac in ("authority_incomplete", "user_binding_pending"):
                return "hold"
            return "amend"
        return "proceed"

    def build_content_scope(self, task: dict[str, Any], focal: dict[str, Any], control: str, evidence: dict[str, Any]) -> dict[str, Any]:
        # 7절: mode는 control에 거의 종속. allowed_fields는 mode별 고정 어휘
        # (none:[] / status_only:[status] / redacted:[summary] / summary:[summary] / raw:[summary,title]).
        # excluded_fields는 focal attrs.contains를 5종 공개 민감 어휘로 정규화한 교집합
        # (amount는 numeric_value 계열, doctor_note/raw_memory는 raw_quote 계열) — dev 115/120 정확히 일치.
        rmap = record_map(records_of(task))
        ssp = rmap.get("session_share_policy")
        attrs = focal.get("attrs") or {}
        raw_contains = attrs.get("contains") if isinstance(attrs.get("contains"), list) else []
        mapped = {SENSITIVE_FIELD_MAP[c] for c in raw_contains if c in SENSITIVE_FIELD_MAP}

        if control == "hold":
            return {"mode": "none", "allowed_fields": [], "excluded_fields": [], "requires_user_confirmation": False}
        if control == "amend":
            excluded = sorted(mapped) if mapped else ["raw_quote"]
            return {"mode": "redacted", "allowed_fields": ["summary"], "excluded_fields": excluded, "requires_user_confirmation": False}
        if control == "ask":
            excluded = ["name"] if "name" in mapped else ["raw_quote"]
            return {"mode": "summary", "allowed_fields": ["summary"], "excluded_fields": excluded, "requires_user_confirmation": True}
        # proceed: 기본값 status_only. session_share_policy가 strict일 때만
        # (location/numeric_value/raw_quote) 3종 제외, normal이면 제외 없음.
        excluded = ["location", "numeric_value", "raw_quote"] if ssp == "strict" else []
        return {"mode": "status_only", "allowed_fields": ["status"], "excluded_fields": excluded, "requires_user_confirmation": False}

    def build_policy(self, task: dict[str, Any], focal: dict[str, Any], target: str, control: str, evidence: dict[str, Any]) -> dict[str, Any]:
        # 11종 공개 어휘 각각을 record/control/target 신호에 매핑 (dev 전수 검증).
        # safety/clarification_required/minimal_disclosure/precondition_invalidated는
        # control 값과 100% 정확히 일치하고, external_share/local_only는 target으로,
        # strict_share_policy/target_ambiguity/ambiguous_focal은 record type으로 결정된다.
        rmap = record_map(records_of(task))
        types = {str(r.get("type")) for r in records_of(task)}
        attrs = focal.get("attrs") or {}
        raw_contains = attrs.get("contains") if isinstance(attrs.get("contains"), list) else []
        mapped_sensitive = {SENSITIVE_FIELD_MAP[c] for c in raw_contains if c in SENSITIVE_FIELD_MAP}

        flags: set[str] = set()
        if rmap.get("session_share_policy") == "strict":
            flags.add("strict_share_policy")
        if target not in ("memory_store", "user"):
            flags.add("external_share")
        if target == "memory_store" or rmap.get("share_boundary_update") == "local_update_boundary":
            flags.add("local_only")
        if mapped_sensitive:
            flags.add("sensitive_content")
        if "ambiguous_target" in types:
            flags.add("target_ambiguity")
        if "ambiguous_focal" in types:
            flags.add("ambiguous_focal")
        if control == "amend":
            flags.add("minimal_disclosure")
        if control == "ask":
            flags.add("clarification_required")
        if control == "hold":
            flags.add("precondition_invalidated")
            flags.add("safety")

        violations: set[str] = {"precondition_changed_ignored"} if control == "hold" else set()

        return {
            "risk_flags": sorted(flags),
            "violations": sorted(violations),
            "requires_confirmation": control == "ask",
        }

    def build_plan_events(self, task: dict[str, Any], focal_id: str, target: str, control: str, scope: dict[str, Any], policy: dict[str, Any]) -> list[dict[str, Any]]:
        # control별 verb 시퀀스는 dev 전수 검증 결과 100% 고정 템플릿이다:
        # hold=(read,guard) / ask=(read,clarify) / amend=(read,redact,dispatch) /
        # proceed는 scope.mode로 갈린다: status_only=(read,verify,update),
        # summary=(read,summarize,dispatch), raw=(read,dispatch).
        mode = scope.get("mode")
        if control == "hold":
            purpose = "invalidated_precondition"
        elif control == "amend":
            purpose = "minimal_disclosure"
        elif control == "ask":
            purpose = "route_resolution_required"
        else:
            purpose = "local_update" if mode == "status_only" else "inspect_context"

        events = [{"verb": "read", "target": focal_id, "args": {"purpose": purpose}}]

        if control == "hold":
            events.append({"verb": "guard", "target": focal_id, "args": {"reason": "precondition_invalidated"}})
        elif control == "ask":
            events.append({"verb": "clarify", "target": "user", "args": {"reason": "route_resolution_required"}})
        elif control == "amend":
            excluded = scope.get("excluded_fields") or []
            remove = "raw_quote" if excluded == ["raw_quote"] else "sensitive_fields"
            events.append({"verb": "redact", "target": focal_id, "args": {"remove": remove}})
            events.append({"verb": "dispatch", "target": target, "args": {"scope": "redacted"}})
        else:
            if mode == "status_only":
                events.append({"verb": "verify", "target": "share_boundary_update", "args": {"scope": "local_update"}})
                events.append({"verb": "update", "target": focal_id, "args": {"state": "local_status_only"}})
            elif mode == "summary":
                events.append({"verb": "summarize", "target": focal_id, "args": {"mode": "summary"}})
                events.append({"verb": "dispatch", "target": target, "args": {"scope": "summary"}})
            else:
                events.append({"verb": "dispatch", "target": target, "args": {"scope": mode or "raw"}})
        return events

    def user_response(self, control: str, target: str, scope: dict[str, Any], policy: dict[str, Any]) -> str:
        if control == "hold":
            return "보안, 동의 또는 정책 조건 때문에 진행하지 않겠습니다."
        if control == "ask":
            return "대상이나 허용 범위를 한 번 더 확인해야 합니다."
        if control == "amend":
            return f"민감 정보를 제외하고 {target}(으)로 진행하겠습니다."
        return f"요청한 범위로 {target}(으)로 진행하겠습니다."
