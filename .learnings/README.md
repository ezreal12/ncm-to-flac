# 실수 축적 시스템 (.learnings/)

## 개요
이 디렉토리는 AI 에이전트의 실수를 축적하여 점진적으로 프로젝트를 최적화하는 시스템입니다.
Mitchell Hashimoto의 하네스 엔지니어링 원칙에 기반합니다:
"에이전트가 실수할 때마다, 그 실수를 다시는 반복하지 않도록 솔루션을 엔지니어링하는 것"

## 기록 시점
- 같은 실수가 2회 이상 반복될 때
- 1시간 이상 걸린 버그를 해결했을 때
- 비직관적 해결책을 발견했을 때
- "이건 다음에도 잊겠다" 싶은 비직관적 해결책을 발견했을 때

## 파일 구조
| 파일 | ID 형식 | 용도 |
|------|--------|------|
| ERRORS.md | ERR-YYYYMMDD-XXX | 에러/버그 기록 |
| LEARNINGS.md | LRN-YYYYMMDD-XXX | 학습/노하우 기록 |
| FEATURE_REQUESTS.md | FEAT-YYYYMMDD-XXX | 개선 요청/아이디어 |
| done-tasks.md | 날짜 기반 | 작업 이력 |

## 기록 방법
1. 해당 파일을 열고 맨 아래에 새 항목 추가
2. ID 형식 준수: `ERR-20260408-001`
3. 필수 필드: Area, Problem/Learning, Resolution/Action

## 승격 (Promotion) 워크플로우
같은 패턴이 3회 이상 반복되면 상위 시스템으로 승격합니다:

```
Level 1: .learnings/에 기록 (현재 위치)
  ↓ (3회 반복)
Level 2: .claude/rules/에 규칙으로 승격
  ↓ (프로젝트 전체 영향)
Level 3: CLAUDE.md에 핵심 규칙으로 승격
  ↓ (스킬 관련이면)
Level 4: 해당 SKILL.md의 Gotchas에도 추가
```

### 승격 예시

**.learnings/ERRORS.md (상세):**
```
## ERR-20260408-001
- Area: build
- Problem: npm install 실패
- Root Cause: 이 프로젝트는 pnpm 사용
- Fix: pnpm install 사용
```

**승격 후 .claude/rules/ (간결):**
```
## Build & Dependencies
- Package manager: pnpm (not npm) - use `pnpm install`
```

## 주기적 리뷰
- 주 1회 .learnings/ 전체를 훑어보세요
- 반복 패턴을 찾아 승격 대상을 확인하세요
- 승격된 항목에는 [PROMOTED] 태그를 추가하세요

## /reflection 연동
세션 분석을 통해 CLAUDE.md 개선점을 자동 제안받을 수 있습니다:
- `/reflection` — 기본 분석
- `/reflection deep` — 종합 분석 (문제, 패턴, 선호도, 지식 갭)
