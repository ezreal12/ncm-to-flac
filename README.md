# NCM Converter

Last updated: 2026-12-20

NetEase Cloud Music(`.ncm`) 암호화 파일을 품질 손실 없이 FLAC / MP3로 변환하는 Python 스크립트.

- 오디오 데이터를 재인코딩하지 않고 복호화만 수행
- 앨범 아트(JPEG/PNG)와 메타데이터(제목/아티스트/앨범)를 출력 파일에 기록
- 오디오 스트림을 64KB 청크 단위로 스트리밍 복호화

---

## 주요 기능

- NCM 바이너리 헤더 파싱 (`CTENFDAM` magic, Key / Meta block, 커버 이미지, 오디오 오프셋)
- Key block / Meta block AES-128-ECB 복호화 및 JSON 메타데이터 파싱
- 커스텀 RC4 KSA/PRGA 기반 오디오 스트림 복호화 (`numpy`로 청크 XOR 처리)
- FLAC(`title`, `artist`, `album`, 커버 Picture) 및 MP3/WAV(ID3v2 `TIT2`, `TPE1`, `TALB`, `TLEN`, `APIC`) 태그 기록
- CLI에서 단일 파일, 여러 파일, glob 패턴 입력 지원

## 요구 사항

- Python 3.10 이상
- `cryptography` (AES-128-ECB 복호화; 개발 계획 기준 43.0.0)
- `mutagen` (FLAC/MP3/WAV 태그; 개발 계획 기준 1.47.0)
- `numpy` (오디오 스트림 XOR 처리)

```bash
pip install cryptography mutagen numpy
```

## 사용법

### 단일 파일 변환 (원본 파일과 같은 위치에 출력)

```bash
python3 convert.py 파일.ncm
```

### 출력 폴더 지정

```bash
python3 convert.py 파일.ncm -o /sdcard/Download/
```

### 폴더 전체 배치 변환 (glob 패턴)

```bash
python3 convert.py 'ncms/*.ncm' -o /sdcard/Download/
```

- 입력 파일에서 읽은 `format` 메타데이터 값(`flac` 또는 `mp3`)에 따라 출력 확장자가 결정됩니다.
- `-o` / `--output-dir` 를 생략하면 원본 `.ncm` 파일과 같은 디렉터리에 출력합니다.
- 실패한 파일은 `[FAIL]` 로 출력되고, 하나라도 실패하면 종료 코드 1을 반환합니다.

### 실행 예시

```
[OK]   鸣潮先约电台 Casey Lee Williams - RUNNING FOR YOUR LIFE.ncm  →  ...RUNNING FOR YOUR LIFE.flac  (163.9 MB)
[OK]   YN-R1（音融三喜） - Side Quest King.ncm  →  ...Side Quest King.flac  (98.8 MB)

완료: 13/13 성공
```

---

## 저장소 구조

```
ncm-to-flac/
├── convert.py          # CLI 진입점
├── ncm_core.py         # NCM 헤더 파서 + AES/RC4 복호화 엔진
├── ncm_tags.py         # mutagen 기반 FLAC/MP3/WAV 태그 라이터
├── tests/
│   ├── test_core.py    # ncm_core 유닛 테스트
│   ├── test_tags.py    # ncm_tags 유닛 테스트
│   └── test_e2e.py     # 실제 NCM 파일 변환 E2E 검증
├── docs/
│   └── plans/
│       └── 2026-05-20-ncm-converter.md  # 구현 계획 문서
├── .learnings/         # 개발 중 오류/학습 기록
└── CLAUDE.md           # 프로젝트 작업 규칙 및 요약
```

- 테스트는 로컬 `ncms/` 샘플 디렉터리를 참조하며, 이 디렉터리와 참조 구현 `ncmc/` 는 `.gitignore` 처리되어 저장소에 포함되지 않습니다.
- `tests/test_e2e.py` 는 `/home/ubuntu/ncm/ncms` 경로의 샘플을 기준으로 작성되어 있습니다.

---

## NCM 복호화 방식 (기술 상세)

NCM은 NetEase Cloud Music이 오프라인 재생용으로 사용하는 독점 암호화 포맷으로, 내부에 FLAC 또는 MP3 오디오가 암호화되어 있습니다.

### 바이너리 레이아웃

```
Offset        Size    Content
──────────────────────────────────────────────────────────
[0 ~ 7]       8 B     Magic: "CTENFDAM"
[8 ~ 9]       2 B     Gap (skip)
[10 ~ 13]     4 B     key_length (uint32 LE)
[14 ~ 14+K]   K B     Key block  → XOR 0x64 → AES-128-ECB(CORE_KEY) → PKCS7 unpad → [17:] = RC4 key
[14+K ~ 17+K] 4 B     meta_length (uint32 LE)
[18+K ~ ...]  M B     Meta block → XOR 0x63 → strip prefix → base64 → AES-128-ECB(META_KEY) → JSON
[...]         5 B     CRC32 + padding (skip)
[...]         4 B     cover_frame_length (uint32 LE)
[...]         4 B     cover_data_length  (uint32 LE)
[...]         D B     Cover image (JPEG/PNG)
[...]         EOF     Audio stream (RC4 stream cipher)
```

### 복호화 단계

1. **RC4 키 추출**: Key block을 XOR `0x64` → AES-128-ECB(`CORE_KEY`) 복호화 → PKCS7 unpad → 앞 17바이트 `neteasecloudmusic` 제거 → `rc4_key`
2. **메타데이터 복호화**: Meta block을 XOR `0x63` → 앞 22바이트 `163 key(Don't modify):` 제거 → base64 디코드 → AES-128-ECB(`META_KEY`) 복호화 → 앞 6바이트 `music:` 제거 → JSON 파싱
3. **커스텀 RC4 키박스**: 표준 KSA에 `last_byte` 누적 변수를 추가한 방식 (`build_key_box`)
4. **오디오 복호화**: 256바이트 키스트림을 사전 계산한 뒤(`compute_keystream_256`) 64KB 청크마다 `numpy.tile` XOR로 스트리밍 복호화 (`stream_decrypt_audio`)

> **주의**: PRGA 키스트림은 `key_box[c]` 단일 룩업입니다. `key_box[key_box[c]]` 이중 룩업은 오동작합니다.

---

## 테스트

```bash
python3 tests/test_e2e.py
```

- `tests/test_core.py`, `tests/test_tags.py` 는 `pytest` 기반 테스트입니다.
- 샘플 NCM/FLAC 파일이 `ncms/` 에 없으면 일부 테스트는 건너뛰거나 실패할 수 있습니다.

## 검증 기록

개발 계획 및 `.learnings/done-tasks.md` 기록에 따르면, 로컬 샘플 13개 NCM 파일(34MB ~ 164MB FLAC) 변환을 검증했습니다.

| 검증 항목 | 결과 |
|-----------|------|
| 변환 성공률 | 13/13 |
| FLAC magic (`fLaC`) | 정상 |
| 메타데이터 (title/artist/album) | 보존 |
| 앨범아트 embedded (JPEG) | 정상 |

## 참조 프로젝트

- [kingwingfly/ncmc](https://github.com/kingwingfly/ncmc) — Rust 구현체 (로컬 참조용 `ncmc/` 는 gitignore 대상)

## 라이선스

MIT
