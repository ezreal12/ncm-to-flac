# NCM Converter

NetEase Cloud Music(.ncm) 암호화 파일을 **품질 손실 없이** FLAC / MP3로 변환하는 Python 스크립트.

- 오디오 데이터를 재인코딩하지 않고 복호화만 수행 → 완전 무손실
- 앨범 아트(JPEG/PNG) 및 메타데이터(제목/아티스트/앨범) 완전 보존
- 100MB+ 대용량 FLAC도 스트리밍 방식으로 처리 (메모리 효율적)
- Termux(Android) 환경에서 검증 완료

---

## 요구 사항

| 항목 | 버전 |
|------|------|
| Python | 3.10 이상 |
| cryptography | 43.0.0 이상 |
| mutagen | 1.47.0 이상 |
| numpy | 1.20 이상 |

```bash
pip install cryptography mutagen numpy
```

---

## 사용법

### 기본 변환 (원본 파일 위치에 저장)

```bash
python3 convert.py 파일.ncm
```

### 출력 폴더 지정

```bash
python3 convert.py 파일.ncm -o /sdcard/Download/
```

### 폴더 전체 배치 변환

```bash
python3 convert.py 'ncms/*.ncm' -o /sdcard/Download/
```

### 실행 예시

```
[OK]   鸣潮先约电台 Casey Lee Williams - RUNNING FOR YOUR LIFE.ncm  →  ...RUNNING FOR YOUR LIFE.flac  (163.9 MB)
[OK]   YN-R1（音融三喜） - Side Quest King.ncm  →  ...Side Quest King.flac  (98.8 MB)

완료: 13/13 성공
```

---

## 파일 구조

```
ncm/
├── convert.py          # CLI 진입점 — 여기를 실행하면 됨
├── ncm_core.py         # NCM 복호화 엔진 (AES + RC4 파서)
├── ncm_tags.py         # FLAC/MP3 메타데이터 태그 라이터
├── tests/
│   ├── test_core.py    # 복호화 유닛 테스트
│   ├── test_tags.py    # 태그 유닛 테스트
│   └── test_e2e.py     # 실제 NCM 파일 변환 E2E 검증
├── ncms/               # 샘플 NCM / FLAC 파일
├── ncmc/               # 참조 프로젝트 (Rust, kingwingfly/ncmc)
└── docs/
    └── plans/          # 구현 계획 문서
```

---

## NCM 파일 포맷 (기술 상세)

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
[...]         D B     Cover image (JPEG)
[...]         EOF     Audio stream (RC4 stream cipher)
```

### 복호화 알고리즘

**1단계 — RC4 키 추출 (Key Block)**

```
raw_key  XOR 0x64
       → AES-128-ECB 복호화 (CORE_KEY = "hzHRAmso5kInbaxW")
       → PKCS7 unpad
       → 앞 17바이트 "neteasecloudmusic" 제거
       → rc4_key
```

**2단계 — 메타데이터 복호화 (Meta Block)**

```
raw_meta XOR 0x63
        → 앞 22바이트 '163 key(Don't modify):' 제거
        → base64 decode
        → AES-128-ECB 복호화 (META_KEY)
        → 앞 6바이트 'music:' 제거
        → JSON 파싱 (musicName, artist, album, format, ...)
```

**3단계 — RC4 키박스 생성 (커스텀 KSA)**

표준 RC4 KSA와 동일하지만 `last_byte` 누적 변수를 사용:

```python
key_box = list(range(256))
last_byte = 0
for i in range(256):
    c = (key_box[i] + last_byte + rc4_key[i % len(rc4_key)]) & 0xFF
    key_box[i], key_box[c] = key_box[c], key_box[i]
    last_byte = c
```

**4단계 — 오디오 스트림 복호화 (커스텀 PRGA)**

키스트림이 256바이트 주기로 반복되므로 사전 계산 후 numpy tile XOR으로 고속 처리:

```python
# 256바이트 키스트림 사전 계산
for idx in range(256):
    i = (idx + 1) & 0xFF
    a = key_box[i]
    b = key_box[(a + i) & 0xFF]
    c = (a + b) & 0xFF
    keystream[idx] = key_box[c]      # ← 단일 룩업 (이중 룩업 아님)

# 64KB 청크 단위 스트리밍 XOR
ks_tile = np.tile(keystream, (chunk_size // 256) + 1)[:chunk_size]
decrypted = audio_chunk ^ ks_tile
```

> **주의**: PRGA는 `key_box[c]` 단일 룩업입니다. `key_box[key_box[c]]` 이중 룩업은 오동작합니다.

---

## 검증 결과

샘플 13개 NCM 파일(34MB ~ 164MB FLAC) 전체 변환 검증:

| 검증 항목 | 결과 |
|-----------|------|
| 변환 성공률 | 13/13 (100%) |
| FLAC magic (`fLaC`) | 전체 정상 |
| 메타데이터 (title/artist/album) | 전체 보존 |
| 앨범아트 embedded (JPEG) | 전체 정상, 116KB ~ 346KB |

---

## 참조 프로젝트

- [kingwingfly/ncmc](https://github.com/kingwingfly/ncmc) — Rust 구현체 (ncmc/ 디렉토리에 포함)

## 라이선스

MIT
