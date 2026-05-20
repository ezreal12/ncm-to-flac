# NCM Converter

NetEase Cloud Music(.ncm) 파일을 무손실 FLAC/MP3로 변환하는 Python 스크립트.

## 기술 스택

- Python 3.10+
- `cryptography` — AES-128-ECB 복호화 (Key / Meta block)
- `mutagen` — FLAC / MP3 메타데이터 및 앨범아트 태그 쓰기
- `numpy` — 오디오 스트림 XOR 고속 처리

## 명령어

- **변환**: `python3 convert.py 'ncms/*.ncm' -o /sdcard/Download/`
- **단일 파일**: `python3 convert.py 파일.ncm`
- **E2E 검증**: `python3 tests/test_e2e.py`
- **의존성 설치**: `pip install cryptography mutagen numpy`

---

## 프로젝트 구조

```
convert.py      ← CLI 진입점
ncm_core.py     ← NCM 바이너리 파서 + AES/RC4 복호화 엔진
ncm_tags.py     ← mutagen으로 FLAC/MP3 태그 삽입
tests/
  test_core.py  ← ncm_core 유닛 테스트
  test_tags.py  ← ncm_tags 유닛 테스트
  test_e2e.py   ← 실제 NCM → FLAC/MP3 변환 검증
ncms/           ← 샘플 NCM + 원본 FLAC 파일
ncmc/           ← 참조 Rust 구현체 (kingwingfly/ncmc)
docs/plans/     ← 구현 계획 문서
```

---

## NCM 복호화 핵심 알고리즘

### 1. Key Block → RC4 키 추출
```
raw[i] XOR 0x64 → AES-128-ECB(CORE_KEY="hzHRAmso5kInbaxW") → strip "neteasecloudmusic"[17B]
```

### 2. Meta Block → JSON
```
raw[i] XOR 0x63 → strip prefix[22B] → base64 → AES-128-ECB(META_KEY) → strip "music:"[6B] → JSON
```

### 3. 오디오 스트림 복호화 (커스텀 RC4)
- **KSA**: 표준 RC4 (last_byte 누적 = j 누적과 수학적으로 동일)
- **PRGA**: `keystream[idx] = key_box[(key_box[i] + key_box[(key_box[i]+i)%256])%256]`
  - **반드시 단일 룩업** — `key_box[key_box[c]]` 이중 룩업은 오동작
- **최적화**: 키스트림이 256바이트 주기 반복 → 사전 계산 후 numpy tile XOR

---

## IMPORTANT: 규칙 참조 (반드시 준수)

IMPORTANT: 아래 규칙 파일들은 모든 작업에서 반드시 참조해야 합니다.
이 CLAUDE.md는 요약본이며, 상세 규칙은 .claude/rules/에 있습니다.

### 모든 작업 시작 전 (최우선)
- MUST: `.claude/rules/skills-workflow.md` — 스킬 탐색 및 사용 절차
- MUST: `.claude/rules/subagent-rules.md` — 서브에이전트 생성 시 필수 지시

### 코드 작성 시
- MUST: `.claude/rules/code-quality.md` — 코딩 규칙, 디버깅 원칙, 600줄 제한
- MUST: `.claude/rules/core-workflow.md` — TDD, 검증 체크리스트

### 상황별 참조
- 스킬 선택이 어려울 때: `.claude/rules/skills-scenarios.md`
- 웹 검색이 필요할 때: `.claude/rules/web-search.md`
- 보안 관련 작업 시: `.claude/rules/security.md`

### 조건부 (해당 파일 작업 시 자동 로드)
- 프론트엔드: `.claude/rules/frontend.md`
- Python 백엔드: `.claude/rules/backend-python.md`

---

## 복호화 구현 시 필수 검증 규칙

> 이 프로젝트에서 발생한 버그(ERR-20260520-001)에서 도출된 규칙

**NCM 복호화 코드를 수정할 때마다 magic bytes를 즉시 검증한다:**

```python
# FLAC: 첫 4바이트 = b"fLaC" (0x66 0x4C 0x61 0x43)
# MP3:  첫 3바이트 = b"ID3"  (0x49 0x44 0x33)
header = parse_ncm_header(ncm_path)
ks = compute_keystream_256(header.key_box)
with open(ncm_path, 'rb') as f:
    f.seek(header.audio_offset)
    first_bytes = bytes(a ^ b for a, b in zip(f.read(4), ks))
assert first_bytes == b"fLaC" or first_bytes[:3] == b"ID3"
```

이 검증 없이 "변환 완료"를 선언하지 않는다.

---

## 실수 축적 시스템 (.learnings/)

이 프로젝트는 에이전트 실수를 축적하여 점진적으로 개선됩니다.

### 기록 시점
- 같은 실수가 2회 이상 반복될 때
- 1시간 이상 걸린 버그를 해결했을 때
- 비직관적 해결책을 발견했을 때

### 기록 위치
- 에러: `.learnings/ERRORS.md` (ERR-YYYYMMDD-XXX)
- 학습: `.learnings/LEARNINGS.md` (LRN-YYYYMMDD-XXX)
- 개선 요청: `.learnings/FEATURE_REQUESTS.md` (FEAT-YYYYMMDD-XXX)
- 작업 이력: `.learnings/done-tasks.md`

### 승격 규칙
- `.learnings/`에서 3회 이상 반복 → `.claude/rules/`에 규칙으로 승격
- 프로젝트 전체 영향 → 이 CLAUDE.md에 승격
- 상세 가이드: `.learnings/README.md`

MUST: `.claude/rules/self-improvement.md` — 승격 워크플로우 상세 규칙

---

## 세션 종료 시
1. .learnings/에 에러/학습 기록
2. .learnings/done-tasks.md에 작업 이력 기록
3. 사용한 스킬의 Gotchas 섹션 업데이트
4. (선택) /reflection으로 이 CLAUDE.md 개선점 분석

---

## 한국어 응답
사용자가 한국인임을 고려하여 모든 답변은 한국어로 작성합니다.

## 규칙 우선순위
CLAUDE.md > .claude/rules/ > Skills. 충돌 시 상위 규칙이 우선합니다.
