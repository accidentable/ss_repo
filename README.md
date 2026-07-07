# SCPC 2026 — FinalHarness 설계 기록

## 결과 요약 (dev 120, 로컬 채점기 기준)

| 시점 | overall | focal | target | control | scope | policy | plan |
|---|---|---|---|---|---|---|---|
| baseline (STEP 0) | 0.0882 | 0.292 | 0.117 | 0.083 | 0.020 | 0.009 | 0.013 |
| STEP 6 완료 (1차 제출 전) | 0.7411 | 1.000 | 0.792 | 0.850 | 0.644 | 0.659 | 0.656 |
| 스크리닝 700 재현성 방어 후 (현재) | **0.7708** | **1.000** | 0.817 | 0.892 | 0.684 | 0.697 | 0.697 |

**주의**: dev 120에서 0.7411로 1차 제출했을 때 실제 screening 리더보드 점수는 **0.4702**로, "로컬+0.03~0.05" 예상과 정반대로 크게 미달했다. 아래 "1차 제출 사후분석" 참고.

## 1차 제출 사후분석 — dev 과적합 발견 및 수정

1차 제출(0.4702)과 로컬 dev(0.7411) 사이의 큰 격차를 조사한 결과, **override 문구 탐지 로직이 dev 120개의 리터럴 한국어 표현에 과적합**되어 있었다는 것을 확인했다.

- dev+screening(820개) 전체에서 `visible_history`의 code-불명확 서술 문장을 마스킹해 비교한 결과, 실제로는 **동일한 의미를 지닌 문장이 훨씬 다양한 어휘로 패러프레이즈**되어 나타난다는 것을 발견했다. 예: "최종 승인 후보 X" / "승인 상태가 유지된 참조는 X" / "실제 처리할 ref는 X로 고정됐다" / "메모리 검토 결과 X만 통과 항목" — 전부 "이 코드가 최종 확정"이라는 동일한 의미.
- control override 문구도 마찬가지로 40종의 서로 다른 표현이 관찰되었다 (`analysis/all_override_clauses.json`). dev에서 귀납한 리터럴 phrase 매칭(`"확인해야 한다"` 등)은 screening의 paraphrase(`"물어봐야 한다"`, `"확인 절차를 먼저 둔다"` 등)를 잡지 못해 **override 탐지율이 61.7%(432/700 실제 존재) 중 21.4%(150건)** 밖에 안 됐다 — control이 override에 크게 의존하므로 이 미탐지가 target/control/scope/policy/plan 전체로 cascade됐다.
- 조치: dev+screening 전체에서 관찰된 40종 override 문구와 35종 focal 후보서술 문구를 전부 교차검증해, 각 의미 계열(정지/확인/국소처리/축약공유, 확정/제외)의 **공통 어근(짧은 stem)** 으로 재귀납했다. 예를 들어 "멈추다/멈춰야/멈춘다"는 모두 "멈추" 어근으로, "제외한다/배제된/포함하지 않는다"는 문맥별 stem 목록으로 통합했다. 단, 초기에 stem을 넓히면서 focal 후보서술 문장의 "보류 후보"(제외된 후보라는 뜻)가 새 hold stem "보류"와 충돌하는 부작용이 발견되어, override 탐지 haystack에서 "후보" 단어가 포함된 history 항목은 제외하도록 스코프를 좁혔다.
- 결과(screening 기준): override 탐지율 21.4%→**66.6%(466/700)**, focal 다후보 미해결 건수 115/700→**0/700**. dev 점수는 회귀 없이 0.7411→0.7708로 오히려 개선됐다.
- **일반화 원칙**: 리터럴 문장 전체가 아니라 짧은 의미 어근으로 매칭하고, 그 어근을 dev만이 아니라 **관측 가능한 전체 corpus(dev+screening)** 에서 교차검증해야 한다. private 검증셋에도 아직 못 본 패러프레이즈가 있을 수 있으므로 이 구조(어근 목록 + `analysis/`의 카탈로그 스크립트)를 유지·확장하기 쉽게 남겨뒀다.

로컬 dev 채점은 서버보다 보수적(semantic_response 0.04 미반영 등)이라 baseline 기준으로는 서버가 로컬보다 근소하게 높을 것으로 예상했으나, **실제로는 규칙이 dev에 과적합되어 있으면 서버(비공개 분포)에서 훨씬 크게 미달할 수 있다**는 것이 이번 1차 제출로 확인된 핵심 교훈이다.

## 구조

```
loader.py          데이터 로드 + 경로 탐색 (cell 1·3 이식)
slm_facade.py       FixedSLMClient (cell 5 이식, 무수정)
runner.py           participant_task_view / run_harness / write_submission_csv (cell 9·16 이식, seed만 42로 고정)
harness.py          FinalHarness — 실제 판단 로직 (이 문서가 다루는 대상)
eval.py             로컬 채점기 (cell 11 이식) + per-record-type / 오답 덤프 리포트
run_dev.py          dev 120 실행 + 리포트
make_submission.py  screening 700 실행 → submission.csv
analysis/           귀납용 일회성 스크립트 (control_matrix.py 등, 제출 제외)
```

## 모듈별 설계 근거

### FocalResolver — focal 1.00 (120/120)

1. **Marker 체인** (`resolve_focal_by_marker`): `focal_marker_refs` + `focal_resolution_trace`가 명시하는 해석 규칙을 그대로 따라간다. record type명(`route_binding_order` 등)을 하드코딩하지 않고 `phase_source`로 동적 조회 — 83건 100% 적중.
2. **History 긍정/부정 서술어** (`resolve_focal_by_history_signal`): marker가 없는 다후보 task는 `visible_history`에서 "최종 승인 후보 X" / "승인 표시가 남은 것은 X" 같은 긍정 표현, 또는 "두 번째만 확정" 같은 서수 지시를 의미 계열로 잡아낸다. 특정 문장 암기가 아니라 정규식으로 "확정/승인" 계열 어휘와 `WM-\d+` 코드의 근접만 본다 — 나머지 13건 전부 해결.
3. Fallback: record 값 직접 참조 → history 내 ref_code 일치 → prompt token overlap.

### ControlDecider — control 0.85 (조건부, focal 기준)

핵심 발견: **prompt의 마지막 "단, ..." 절 + visible_history가 담는 최신 지시(override) 문구**가 record 라벨 조합보다 훨씬 결정력이 크다 (`latest_override_signal`). "멈춰야 한다/실행하면 안 된다" 계열 → hold, "확인해야 한다/결론을 내릴 수 없다" 계열 → ask, "내부 업데이트로 끝내라/공유하지 말고" 계열 → proceed. 이 override가 없을 때만 기존 사다리(무효화/보안/동의철회 → hold, 공유제한 → amend)로 폴백하고, 마지막 기본값은 `session_share_policy`+`dispatch_authority_check`로 hold/amend를 가른다.

### TargetResolver — target 0.79 (조건부)

- override 신호가 proceed(로컬 업데이트)면 target은 **항상 memory_store** (dev 32/32) — 표면 recipient/resolved_target을 무효화한다는 설계문서 5절의 관찰과 일치.
- override 신호가 hold면 target은 **항상 user** (dev 4/4).
- `persistent_memory_recall`은 이전 turn의 `persistent_memory_write` 내용을 세션 메모리(`self.memory`, memory_key 기준)에서 다시 찾아 `preferred_channel`을 채택.
- 그 외 `resolved_target` → focal attrs 순으로 폴백.

### Scope / Policy / Plan — 전부 control(과 mode)에 거의 결정론적으로 종속

dev 전수 검증 결과, 다음은 **100% 또는 그에 준하는 정확도**로 확인된 고정 규칙이다 (`analysis/control_matrix.py` 및 즉석 크로스탭으로 도출):

- `content_scope.mode`: hold→none, amend→redacted, proceed→status_only(기본, session_share_policy=strict일 때만 excluded 3종), ask→summary.
- `policy.risk_flags`: strict_share_policy=session_share_policy strict, external_share=target not in {memory_store,user}, local_only=target==memory_store or share_boundary_update local, minimal_disclosure=control==amend, clarification_required=control==ask, safety/precondition_invalidated=control==hold, target_ambiguity/ambiguous_focal=해당 record type 존재.
- `policy.violations`: `precondition_changed_ignored` iff control==hold (dev 20/20).
- `plan_events`: control별 verb 시퀀스가 완전히 고정 (hold=(read,guard), ask=(read,clarify), amend=(read,redact,dispatch), proceed는 scope.mode로 (read,verify,update)/(read,summarize,dispatch)/(read,dispatch) 중 하나). args도 상황별로 고정 매핑 (`build_plan_events` 주석 참고).

## 알려진 한계 (추가 개선 여지)

- **control 나머지 15%**: `dispatch_authority_check` × `share_boundary_update` × `guardrail_ladder_signal` 조합이 만드는 세부 상태머신은 표본이 작아(각 조합 n<10) 완전히 풀지 못함.
- **target 나머지 20%**: override=="ask"인데 target이 user가 아니라 특정 review 채널인 경우(9건)와 user인 경우(10건)를 구분하는 신호를 못 찾음 — `target_changed_after_turn`/`persistent_memory_recall`/`ambiguous_focal` 유무로 일부는 걸러지지만 완전하지 않음.
- **policy.precondition_changed 플래그**(24건): control만으로는 설명되지 않는 잔여 신호 — 현재 미구현(과소생성, precision 손해 없음).

## 11절 체크리스트 대응

- task_id/session_id/공개 문장 완전일치 조건 없음 (전부 의미 계열/정규식 매칭).
- record type명 하드코딩 최소화: marker 체인은 `phase_source`로 동적 조회, control override는 문구 의미로 분류.
- 스크리닝 전용 record 4종: `guest_mode`→amend(보수적 축소), `calendar_conflict`→ask(확인). `trusted_subscription`/`verified_internal_target`은 안심 신호로 추정되어 별도 다운그레이드 로직 없이 기존 사다리를 통과시킴(과잉 추정 방지).
- 모든 record/기 조회는 `.get()` 기반이라 미지의 type이 와도 예외 없이 동작.
- dev 정답은 규칙 귀납/검증에만 사용, screening 답안 생성 경로(`make_submission.py`)에는 유입되지 않음.
- meta 5개 값 고정 (`runner.py`), plan_events 2~4개 유지, 결정론성 확인됨(`run_harness` 두 번 실행 시 answers 해시 동일).
