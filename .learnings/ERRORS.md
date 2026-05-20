# Error Log

에이전트가 발생시킨 에러와 해결책을 기록합니다.
같은 에러가 3회 반복되면 .claude/rules/로 승격하세요.

## ERR-20260520-001
- **Area**: crypto
- **Problem**: NCM → FLAC 변환 시 복호화 결과가 잘못된 bytes 생성 (fLaC magic 대신 엉뚱한 값)
- **Root Cause**: RC4 PRGA에서 `key[key[c]]` (이중 룩업) 대신 `key[c]` (단일 룩업)이 맞음. AI 서브에이전트가 Rust 소스의 중첩 배열 인덱싱을 과해석하여 이중 룩업으로 잘못 구현.
- **Fix**: `ncm_core.py:188` - `ks[idx] = key_box[key_box[c]]` → `ks[idx] = key_box[c]`
- **Prevention**: NCM PRGA 알고리즘 구현 시 반드시 실제 파일의 magic bytes(fLaC, ID3)로 즉시 검증. 구현 후 바로 `python3 -c "...magic bytes check..."` 실행.
- **See Also**: LRN-20260520-001

<!-- 아래 템플릿을 복사하여 새 항목을 추가하세요 -->
<!--
## ERR-YYYYMMDD-XXX
- **Area**: [build|auth|api|ui|test|deploy|config|other]
- **Problem**: [무엇이 잘못되었는가]
- **Root Cause**: [왜 발생했는가]
- **Fix**: [어떻게 해결했는가]
- **Prevention**: [재발 방지 방법]
- **See Also**: [관련 LRN/ERR ID]
-->
