# Done Tasks

완료된 작업 이력을 기록합니다.
세션 종료 시 수행한 작업을 여기에 추가하세요.

## 2026-05-20 — NCM 무손실 변환기 개발 완료

- **Files**: `ncm_core.py`, `ncm_tags.py`, `convert.py`, `tests/test_core.py`, `tests/test_tags.py`, `tests/test_e2e.py`, `docs/plans/2026-05-20-ncm-converter.md`
- **Summary**: NCM(NetEase Cloud Music) 암호화 파일을 FLAC/MP3로 무손실 변환하는 Python 스크립트 개발. AES-128-ECB 키 복호화 + 커스텀 RC4 스트림 복호화 구현. 앨범아트(JPEG/PNG) 및 메타데이터(title/artist/album) 완전 보존. 13개 샘플 파일 100% 변환 성공, E2E 검증 통과.
- **Learnings**: ERR-20260520-001 (PRGA 이중 룩업 버그), LRN-20260520-001, LRN-20260520-002

<!-- 아래 템플릿을 복사하여 새 항목을 추가하세요 -->
<!--
## YYYY-MM-DD HH:MM — [작업 제목]
- **Files**: [수정한 파일 목록]
- **Summary**: [작업 요약]
- **Learnings**: [관련 LRN/ERR ID 또는 "없음"]
-->
