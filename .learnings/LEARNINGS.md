# Learning Log

에이전트 사용 중 발견한 노하우와 비직관적 해결책을 기록합니다.

## LRN-20260520-001
- **Area**: arch
- **Learning**: NCM 파일의 RC4 PRGA는 단일 룩업 `key[c]`. KSA는 last_byte 누적 방식이지만 표준 RC4 KSA와 수학적으로 동일(last_byte = j와 동치).
- **Context**: ncmc Rust 소스 코드 분석에서 서브에이전트가 중첩 배열 표현을 이중 룩업으로 잘못 해석
- **Action**: 바이너리 복호화 구현 시 첫 단계로 magic bytes 검증을 코드에 포함. `expected == decrypted[:4]` 체크 즉시 실행
- **See Also**: ERR-20260520-001

## LRN-20260520-002
- **Area**: arch
- **Learning**: NCM 오디오 키스트림은 정확히 256바이트 주기로 반복됨 (i가 u8로 wraparound). 64KB(256×256) 청크 처리하면 항상 keystream index 0에서 시작 가능 → numpy tile XOR으로 대형 파일도 고속 처리
- **Context**: 100MB+ FLAC NCM 파일 스트리밍 처리 설계
- **Action**: CHUNK = 256 * 256 고정, ks_tile = np.tile(ks, (n//256)+1)[:n] 패턴 사용

<!-- 아래 템플릿을 복사하여 새 항목을 추가하세요 -->
<!--
## LRN-YYYYMMDD-XXX
- **Area**: [build|arch|perf|test|dx|other]
- **Learning**: [무엇을 배웠는가]
- **Context**: [어떤 상황에서 발견했는가]
- **Action**: [앞으로 어떻게 적용할 것인가]
- **See Also**: [관련 ERR/LRN ID]
-->
