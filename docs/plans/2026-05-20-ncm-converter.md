# NCM → FLAC/MP3 무손실 변환기 구현 플랜

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Ubuntu Python 스크립트로 NetEase Cloud Music(.ncm) 암호화 파일을 품질 손실 없이 FLAC/MP3로 변환하며, 앨범 아트와 메타데이터를 완전 보존한다.

**Architecture:** 2개 독립 모듈(핵심 파싱+복호화 / 태그 라이터)을 병렬 구현 후, 단일 CLI 진입점(`convert.py`)으로 통합. 오디오 데이터는 raw 바이트 레벨 복호화만 수행 — 재인코딩 없음.

**Tech Stack:** Python 3.13, `cryptography` 43.0.0 (AES-128-ECB), `mutagen` 1.47.0 (FLAC/MP3/WAV 태그), stdlib(`struct`, `io`, `base64`, `json`, `argparse`)

---

## NCM 파일 포맷 완전 명세

### 바이너리 레이아웃

```
오프셋          크기         설명
──────────────────────────────────────────────────────────────
[0 ~ 7]         8 bytes     Magic: b"CTENFDAM" (검증 필수)
[8 ~ 9]         2 bytes     Gap (무시)
[10 ~ 13]       4 bytes     key_length: uint32 LE
[14 ~ 14+K-1]   K bytes     Key block (암호화된 RC4 키)
[14+K ~ 17+K]   4 bytes     meta_length: uint32 LE
[18+K ~ 17+K+M] M bytes     Meta block (암호화된 JSON 메타데이터)
[18+K+M ~ 21+K+M] 4 bytes  CRC32 (무시)
[22+K+M]        1 byte      padding (무시)
[23+K+M ~ 26+K+M] 4 bytes  cover_frame_length: uint32 LE (전체 할당 크기)
[27+K+M ~ 30+K+M] 4 bytes  cover_data_length: uint32 LE (실제 이미지 크기)
[31+K+M ~ 31+K+M+D-1] D bytes  커버 이미지 (JPEG, D = cover_data_length)
[31+K+M+D ~ 31+K+M+F-1]   padding (F = cover_frame_length)
[31+K+M+F ~ EOF]           오디오 데이터 (RC4 변형 스트림 암호화)
```

### 하드코딩 암호화 상수

```python
MAGIC          = b"CTENFDAM"
CORE_KEY       = b"hzHRAmso5kInbaxW"         # 16 bytes, Key block AES 키
META_KEY       = b"#14ljk_!\\]&0U<'("         # 16 bytes, Meta block AES 키
KEY_MASK       = 0x64                          # Key block XOR 마스크
META_MASK      = 0x63                          # Meta block XOR 마스크
KEY_PREFIX     = b"neteasecloudmusic"          # 17 bytes, RC4 키 앞 검증 프리픽스
META_PREFIX    = b"163 key(Don't modify):"     # 22 bytes, 메타 프리픽스
MUSIC_MARKER   = b"music:"                     # 6 bytes, JSON 직전 마커
```

### Key Block 복호화 파이프라인

```
1. raw_key[i] ^= KEY_MASK (0x64)           → XOR 디마스킹
2. AES-128-ECB-PKCS7 복호화 (CORE_KEY)    → 평문
3. 앞 17바이트 = b"neteasecloudmusic" 검증
4. rc4_key = 평문[17:]                     → RC4 실제 키
```

### Meta Block 복호화 파이프라인

```
1. raw_meta[i] ^= META_MASK (0x63)                    → XOR 디마스킹
2. 앞 22바이트 = b"163 key(Don't modify):" 검증
3. base64.b64decode(raw_meta[22:])                    → 바이너리
4. AES-128-ECB-PKCS7 복호화 (META_KEY)               → 평문
5. 앞 6바이트 = b"music:" 검증
6. json.loads(평문[6:])                               → dict
```

### RC4 커스텀 KSA (Key Schedule Algorithm)

표준 RC4와 다른 점: `last_byte` 누적 변수 추가.

```python
def build_key_box(rc4_key: bytes) -> list[int]:
    key_box = list(range(256))
    last_byte = 0
    key_offset = 0
    for i in range(256):
        c = (key_box[i] + last_byte + rc4_key[key_offset]) & 0xFF
        key_offset = (key_offset + 1) % len(rc4_key)
        key_box[i], key_box[c] = key_box[c], key_box[i]
        last_byte = c
    return key_box
```

### RC4 커스텀 PRGA (키스트림 생성)

**핵심 발견:** i는 u8 (0-255) 범위로 wraparound → 키스트림이 256바이트마다 완전 반복.

```python
def compute_keystream_256(key_box: list[int]) -> bytes:
    """256바이트 주기 키스트림 사전 계산 (이후 tile XOR로 전체 복호화)"""
    ks = bytearray(256)
    for idx in range(256):
        i = (idx + 1) & 0xFF
        a = key_box[i]
        b = key_box[(a + i) & 0xFF]
        c = (a + b) & 0xFF
        ks[idx] = key_box[key_box[c]]
    return bytes(ks)
```

### 오디오 스트리밍 복호화 (64KB 청크 단위)

```python
CHUNK = 256 * 256  # 64KB, 256의 배수 → 항상 키스트림 위치 0에서 시작

def stream_decrypt_audio(f_in, f_out, key_box: list[int]) -> None:
    ks = compute_keystream_256(key_box)
    ks_np = ... # numpy array (성능)
    while chunk := f_in.read(CHUNK):
        # numpy XOR (tile keystream)
        arr = np.frombuffer(chunk, dtype=np.uint8)
        ks_tile = np.tile(ks_np, (len(arr) // 256) + 1)[:len(arr)]
        f_out.write((arr ^ ks_tile).tobytes())
```

### 메타데이터 JSON 구조

```json
{
  "musicId":   "123456",
  "musicName": "곡 제목",
  "artist":    [["아티스트명", 12345], ...],
  "album":     "앨범명",
  "albumPic":  "https://...",
  "bitrate":   999000,
  "duration":  123456,
  "format":    "flac"    // 또는 "mp3" → 출력 파일 확장자 결정
}
```

---

## 파일 구조

```
/home/ubuntu/ncm/
├── ncm_core.py        # Task 1: 복호화 엔진 + 바이너리 파서
├── ncm_tags.py        # Task 2: 메타데이터 태그 라이터
├── convert.py         # Task 3: CLI 통합 진입점
└── tests/
    ├── test_core.py   # Task 1: 유닛 테스트
    ├── test_tags.py   # Task 2: 유닛 테스트
    └── test_e2e.py    # Task 3: 통합 + 검증 테스트
```

---

## Task 1: `ncm_core.py` — 복호화 엔진 + 바이너리 파서

**[병렬 Phase 1 - Agent A]** — `ncm_tags.py`와 독립적으로 동시 구현 가능.

**파일 생성:**
- `ncm_core.py`
- `tests/test_core.py`

**의존성:** `cryptography`, `numpy` (stdlib + pip 설치된 것만 사용)

### 전체 구현 코드

```python
# ncm_core.py
"""NCM 파일 복호화 엔진 및 바이너리 파서."""
from __future__ import annotations

import base64
import json
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import padding as crypto_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

# ── 암호화 상수 ──────────────────────────────────────────────────────────────
MAGIC = b"CTENFDAM"
CORE_KEY = b"hzHRAmso5kInbaxW"
META_KEY = b"#14ljk_!\\]&0U<'("
KEY_MASK = 0x64
META_MASK = 0x63
KEY_PREFIX = b"neteasecloudmusic"
META_PREFIX = b"163 key(Don't modify):"
MUSIC_MARKER = b"music:"
CHUNK = 256 * 256  # 64KB 청크


# ── 데이터 클래스 ─────────────────────────────────────────────────────────────
@dataclass
class NcmMeta:
    music_name: str
    artist: str        # ", " 구분 join된 문자열
    album: str
    format: str        # "flac" 또는 "mp3"
    duration_ms: int
    bitrate: int


@dataclass
class NcmHeader:
    meta: NcmMeta
    cover_bytes: bytes
    key_box: list[int]
    audio_offset: int  # 오디오 데이터 시작 파일 오프셋


# ── 암호화 함수 ───────────────────────────────────────────────────────────────
def _aes128_ecb_decrypt(key: bytes, data: bytes) -> bytes:
    cipher = Cipher(algorithms.AES(key), modes.ECB(), backend=default_backend())
    dec = cipher.decryptor()
    raw = dec.update(data) + dec.finalize()
    unpadder = crypto_padding.PKCS7(128).unpadder()
    return unpadder.update(raw) + unpadder.finalize()


def build_key_box(rc4_key: bytes) -> list[int]:
    key_box = list(range(256))
    last_byte = 0
    key_offset = 0
    for i in range(256):
        c = (key_box[i] + last_byte + rc4_key[key_offset]) & 0xFF
        key_offset = (key_offset + 1) % len(rc4_key)
        key_box[i], key_box[c] = key_box[c], key_box[i]
        last_byte = c
    return key_box


def compute_keystream_256(key_box: list[int]) -> bytes:
    ks = bytearray(256)
    for idx in range(256):
        i = (idx + 1) & 0xFF
        a = key_box[i]
        b = key_box[(a + i) & 0xFF]
        c = (a + b) & 0xFF
        ks[idx] = key_box[key_box[c]]
    return bytes(ks)


# ── 파서 ─────────────────────────────────────────────────────────────────────
def _read_block(f, mask: int) -> bytes:
    length = struct.unpack("<I", f.read(4))[0]
    data = bytearray(f.read(length))
    for i in range(len(data)):
        data[i] ^= mask
    return bytes(data)


def _decrypt_key_block(data: bytes) -> bytes:
    decrypted = _aes128_ecb_decrypt(CORE_KEY, data)
    if not decrypted.startswith(KEY_PREFIX):
        raise ValueError(f"Invalid key prefix: {decrypted[:17]}")
    return decrypted[len(KEY_PREFIX):]


def _decrypt_meta_block(data: bytes) -> dict:
    if not data.startswith(META_PREFIX):
        raise ValueError("Invalid meta prefix")
    b64_data = base64.b64decode(data[len(META_PREFIX):])
    decrypted = _aes128_ecb_decrypt(META_KEY, b64_data)
    if not decrypted.startswith(MUSIC_MARKER):
        raise ValueError("Invalid music marker")
    return json.loads(decrypted[len(MUSIC_MARKER):])


def _parse_meta(raw: dict) -> NcmMeta:
    artists_raw = raw.get("artist", [])
    artist_str = ", ".join(
        a[0] if isinstance(a, list) and a else str(a)
        for a in artists_raw
    )
    return NcmMeta(
        music_name=str(raw.get("musicName", "")),
        artist=artist_str,
        album=str(raw.get("album", "")),
        format=str(raw.get("format", "flac")).lower(),
        duration_ms=int(raw.get("duration", 0)),
        bitrate=int(raw.get("bitrate", 0)),
    )


def parse_ncm_header(filepath: str | Path) -> NcmHeader:
    """NCM 파일 헤더를 파싱하여 NcmHeader 반환. 오디오 데이터는 읽지 않음."""
    with open(filepath, "rb") as f:
        # Magic 검증
        magic = f.read(8)
        if magic != MAGIC:
            raise ValueError(f"Not a NCM file (magic={magic!r}): {filepath}")
        f.read(2)  # gap

        # Key block
        key_data = _read_block(f, KEY_MASK)
        rc4_key = _decrypt_key_block(key_data)
        key_box = build_key_box(rc4_key)

        # Meta block
        meta_data = _read_block(f, META_MASK)
        meta_dict = _decrypt_meta_block(meta_data)
        meta = _parse_meta(meta_dict)

        # CRC + padding (5 bytes skip)
        f.read(5)

        # Cover image
        cover_frame_len = struct.unpack("<I", f.read(4))[0]
        cover_data_len = struct.unpack("<I", f.read(4))[0]
        cover_bytes = f.read(cover_data_len)
        f.read(cover_frame_len - cover_data_len)  # padding skip

        audio_offset = f.tell()

    return NcmHeader(
        meta=meta,
        cover_bytes=cover_bytes,
        key_box=key_box,
        audio_offset=audio_offset,
    )


# ── 오디오 스트리밍 복호화 ────────────────────────────────────────────────────
def stream_decrypt_audio(src_path: str | Path, dst_path: str | Path, header: NcmHeader) -> None:
    """오디오 스트림을 64KB 청크로 복호화하여 dst_path에 저장."""
    ks = np.frombuffer(compute_keystream_256(header.key_box), dtype=np.uint8)

    with open(src_path, "rb") as f_in, open(dst_path, "wb") as f_out:
        f_in.seek(header.audio_offset)
        while True:
            chunk = f_in.read(CHUNK)
            if not chunk:
                break
            arr = np.frombuffer(chunk, dtype=np.uint8)
            n = len(arr)
            ks_tile = np.tile(ks, (n // 256) + 1)[:n]
            f_out.write((arr ^ ks_tile).tobytes())
```

### 테스트 코드

```python
# tests/test_core.py
import pytest
from ncm_core import (
    build_key_box, compute_keystream_256,
    _aes128_ecb_decrypt, parse_ncm_header, CORE_KEY, META_KEY,
)
from pathlib import Path

SAMPLE_NCM = next(Path("/home/ubuntu/ncm/ncms").glob("*.ncm"), None)

# ── AES 복호화 테스트 ─────────────────────────────────────────────────────────
def test_aes_ecb_roundtrip():
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives import padding
    key = b"0123456789abcdef"
    plaintext = b"hello world!!!!!"  # 16 bytes
    cipher = Cipher(algorithms.AES(key), modes.ECB(), backend=default_backend())
    enc = cipher.encryptor()
    padder = padding.PKCS7(128).padder()
    padded = padder.update(plaintext) + padder.finalize()
    encrypted = enc.update(padded) + enc.finalize()
    assert _aes128_ecb_decrypt(key, encrypted) == plaintext

# ── RC4 키박스 테스트 ─────────────────────────────────────────────────────────
def test_key_box_length():
    kb = build_key_box(b"testkey")
    assert len(kb) == 256

def test_key_box_is_permutation():
    kb = build_key_box(b"testkey")
    assert sorted(kb) == list(range(256))

def test_key_box_different_keys():
    kb1 = build_key_box(b"key1")
    kb2 = build_key_box(b"key2")
    assert kb1 != kb2

# ── 키스트림 테스트 ──────────────────────────────────────────────────────────
def test_keystream_256_length():
    kb = build_key_box(b"testkey")
    ks = compute_keystream_256(kb)
    assert len(ks) == 256

def test_keystream_deterministic():
    kb = build_key_box(b"testkey")
    assert compute_keystream_256(kb) == compute_keystream_256(kb)

# ── 실제 NCM 파싱 테스트 ──────────────────────────────────────────────────────
@pytest.mark.skipif(SAMPLE_NCM is None, reason="No NCM sample")
def test_parse_ncm_header_magic():
    header = parse_ncm_header(SAMPLE_NCM)
    assert header.meta.format in ("flac", "mp3")
    assert header.meta.music_name != ""
    assert header.audio_offset > 0

@pytest.mark.skipif(SAMPLE_NCM is None, reason="No NCM sample")
def test_parse_ncm_cover():
    header = parse_ncm_header(SAMPLE_NCM)
    assert len(header.cover_bytes) > 0
    # JPEG magic
    assert header.cover_bytes[:3] == b"\xff\xd8\xff"

@pytest.mark.skipif(SAMPLE_NCM is None, reason="No NCM sample")
def test_parse_invalid_file(tmp_path):
    bad = tmp_path / "bad.ncm"
    bad.write_bytes(b"NOTANCMF" + b"\x00" * 100)
    with pytest.raises(ValueError, match="Not a NCM file"):
        parse_ncm_header(bad)
```

---

## Task 2: `ncm_tags.py` — 메타데이터 태그 라이터

**[병렬 Phase 1 - Agent B]** — `ncm_core.py`와 독립적으로 동시 구현 가능.

**파일 생성:**
- `ncm_tags.py`
- `tests/test_tags.py`

**의존성:** `mutagen` 1.47.0

### 전체 구현 코드

```python
# ncm_tags.py
"""FLAC/MP3 출력 파일에 메타데이터 및 앨범 아트 태그를 작성한다."""
from __future__ import annotations

from pathlib import Path

from mutagen.flac import FLAC, Picture
from mutagen.id3 import (
    APIC, TALB, TLEN, TPE1, TIT2,
    ID3, ID3NoHeaderError, Encoding
)
from mutagen.id3._specs import PictureType


def _detect_image_mime(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return "image/jpeg"  # fallback


def write_flac_tags(path: str | Path, music_name: str, artist: str,
                    album: str, duration_ms: int, cover: bytes) -> None:
    audio = FLAC(str(path))
    audio["title"] = [music_name]
    audio["artist"] = [artist]
    audio["album"] = [album]

    if cover:
        pic = Picture()
        pic.data = cover
        pic.type = PictureType.COVER_FRONT
        pic.mime = _detect_image_mime(cover)
        pic.width = 0
        pic.height = 0
        pic.depth = 0
        audio.clear_pictures()
        audio.add_picture(pic)

    audio.save()


def write_mp3_tags(path: str | Path, music_name: str, artist: str,
                   album: str, duration_ms: int, cover: bytes) -> None:
    try:
        tags = ID3(str(path))
    except ID3NoHeaderError:
        tags = ID3()

    tags.add(TIT2(encoding=Encoding.UTF8, text=[music_name]))
    tags.add(TPE1(encoding=Encoding.UTF8, text=[artist]))
    tags.add(TALB(encoding=Encoding.UTF8, text=[album]))
    tags.add(TLEN(encoding=Encoding.UTF8, text=[str(duration_ms)]))

    if cover:
        tags.add(APIC(
            encoding=Encoding.UTF8,
            mime=_detect_image_mime(cover),
            type=3,       # COVER_FRONT
            desc="Cover",
            data=cover,
        ))

    tags.save(str(path), v2_version=3)


def write_tags(path: str | Path, music_name: str, artist: str,
               album: str, duration_ms: int, cover: bytes) -> None:
    """파일 확장자에 따라 FLAC 또는 MP3 태그 작성."""
    ext = Path(path).suffix.lower()
    if ext == ".flac":
        write_flac_tags(path, music_name, artist, album, duration_ms, cover)
    elif ext in (".mp3", ".wav"):
        write_mp3_tags(path, music_name, artist, album, duration_ms, cover)
    else:
        raise ValueError(f"Unsupported format: {ext}")
```

### 테스트 코드

```python
# tests/test_tags.py
import pytest
from pathlib import Path
from mutagen.flac import FLAC, Picture
from mutagen.id3 import ID3
from ncm_tags import write_flac_tags, write_mp3_tags, write_tags, _detect_image_mime

FAKE_JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 100
FAKE_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100

def test_detect_jpeg():
    assert _detect_image_mime(FAKE_JPEG) == "image/jpeg"

def test_detect_png():
    assert _detect_image_mime(FAKE_PNG) == "image/png"

def test_write_flac_tags(tmp_path):
    # 빈 FLAC 파일 생성
    flac_path = tmp_path / "test.flac"
    flac_path.write_bytes(b"fLaC" + b"\x00" * 200)
    
    # mutagen이 최소 유효 FLAC을 요구하므로 실제 빈 FLAC 생성
    import subprocess
    result = subprocess.run(
        ["python3", "-c",
         f"from mutagen.flac import FLAC; f=FLAC(); f.save('{flac_path}')"],
        capture_output=True
    )
    if result.returncode != 0:
        pytest.skip("Cannot create empty FLAC")
    
    write_flac_tags(flac_path, "테스트곡", "아티스트", "앨범", 180000, FAKE_JPEG)
    
    audio = FLAC(str(flac_path))
    assert audio["title"] == ["테스트곡"]
    assert audio["artist"] == ["아티스트"]
    assert audio["album"] == ["앨범"]
    pictures = audio.pictures
    assert len(pictures) == 1
    assert pictures[0].mime == "image/jpeg"

def test_write_mp3_tags(tmp_path):
    # 빈 MP3 파일 (ID3 헤더 없음도 처리)
    mp3_path = tmp_path / "test.mp3"
    mp3_path.write_bytes(b"\xff\xfb" + b"\x00" * 500)  # 기본 MP3 프레임
    
    write_mp3_tags(mp3_path, "테스트곡", "아티스트", "앨범", 180000, FAKE_JPEG)
    
    tags = ID3(str(mp3_path))
    assert str(tags["TIT2"]) == "테스트곡"
    assert str(tags["TPE1"]) == "아티스트"
    assert str(tags["TALB"]) == "앨범"
    apic = tags.get("APIC:")
    assert apic is not None
    assert apic.mime == "image/jpeg"
```

---

## Task 3: `convert.py` — CLI 통합 및 E2E 검증

**[Phase 2 - Phase 1 완료 후]** — `ncm_core.py` + `ncm_tags.py` 모두 완료 후 시작.

**파일 생성:**
- `convert.py`
- `tests/test_e2e.py`

**의존성:** `ncm_core`, `ncm_tags`

### CLI 설계

```
사용법:
  python3 convert.py <ncm파일들>                # 원본 파일 위치에 변환
  python3 convert.py <ncm파일들> -o <출력폴더>  # 지정 폴더에 변환
  python3 convert.py /home/ubuntu/ncm/ncms/*.ncm

출력:
  [OK] 입력파일.ncm → 출력파일.flac (12.3 MB)
  [FAIL] 문제파일.ncm — ValueError: Not a NCM file
```

### 전체 구현 코드

```python
# convert.py
"""NCM 파일을 FLAC/MP3로 변환하는 CLI 스크립트."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ncm_core import parse_ncm_header, stream_decrypt_audio
from ncm_tags import write_tags


def convert_file(src: Path, output_dir: Path | None = None) -> Path:
    """NCM 파일 하나를 변환. 성공 시 출력 경로 반환."""
    header = parse_ncm_header(src)
    ext = header.meta.format  # "flac" or "mp3"

    if output_dir is None:
        dst = src.with_suffix(f".{ext}")
    else:
        output_dir.mkdir(parents=True, exist_ok=True)
        dst = output_dir / src.with_suffix(f".{ext}").name

    # 오디오 복호화 (스트리밍, 메모리 효율적)
    stream_decrypt_audio(src, dst, header)

    # 메타데이터 + 앨범 아트 태그 삽입
    write_tags(
        dst,
        music_name=header.meta.music_name,
        artist=header.meta.artist,
        album=header.meta.album,
        duration_ms=header.meta.duration_ms,
        cover=header.meta.cover_bytes,  # NcmHeader.cover_bytes 활용
    )

    return dst


def main() -> int:
    parser = argparse.ArgumentParser(
        description="NCM 파일을 FLAC/MP3로 무손실 변환"
    )
    parser.add_argument("files", nargs="+", help="변환할 .ncm 파일 경로")
    parser.add_argument("-o", "--output-dir", help="출력 디렉토리 (기본: 원본 위치)")
    args = parser.parse_args()

    output_dir = Path(args.output_dir) if args.output_dir else None
    failed = 0

    for pattern in args.files:
        for ncm_path in sorted(Path().glob(pattern)) or [Path(pattern)]:
            try:
                dst = convert_file(ncm_path, output_dir)
                size_mb = dst.stat().st_size / 1024 / 1024
                print(f"[OK] {ncm_path.name} → {dst.name} ({size_mb:.1f} MB)")
            except Exception as e:
                print(f"[FAIL] {ncm_path.name} — {type(e).__name__}: {e}", file=sys.stderr)
                failed += 1

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
```

### E2E 검증 테스트

```python
# tests/test_e2e.py
"""실제 NCM 샘플 파일로 변환 + 무결성 검증"""
import pytest
from pathlib import Path
from mutagen.flac import FLAC
from mutagen.id3 import ID3
from ncm_core import parse_ncm_header, stream_decrypt_audio
from ncm_tags import write_tags
from convert import convert_file

NCM_DIR = Path("/home/ubuntu/ncm/ncms")
SAMPLE_NCMS = list(NCM_DIR.glob("*.ncm"))

@pytest.mark.skipif(not SAMPLE_NCMS, reason="No NCM samples")
@pytest.mark.parametrize("ncm_path", SAMPLE_NCMS[:3], ids=lambda p: p.name[:30])
def test_full_conversion(ncm_path, tmp_path):
    dst = convert_file(ncm_path, tmp_path)
    
    # 1. 출력 파일 존재 + 크기 > 0
    assert dst.exists()
    assert dst.stat().st_size > 1024, "변환 파일이 너무 작음 (1KB 미만)"

    ext = dst.suffix.lower()

    # 2. 오디오 포맷 magic bytes 검증
    with open(dst, "rb") as f:
        magic = f.read(4)
    if ext == ".flac":
        assert magic == b"fLaC", f"FLAC magic 불일치: {magic!r}"
    elif ext == ".mp3":
        assert magic[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"ID3"), \
            f"MP3 magic 불일치: {magic!r}"

    # 3. 메타데이터 검증
    header = parse_ncm_header(ncm_path)
    if ext == ".flac":
        audio = FLAC(str(dst))
        assert audio.get("title", [""])[0] == header.meta.music_name
        assert audio.get("artist", [""])[0] == header.meta.artist
        assert audio.get("album", [""])[0] == header.meta.album
        
        # 4. 앨범 아트 검증
        pics = audio.pictures
        assert len(pics) >= 1, "앨범 아트 없음"
        pic = pics[0]
        assert len(pic.data) > 1000, "앨범 아트 데이터 너무 작음"
        assert pic.data[:3] == b"\xff\xd8\xff" or pic.data[:4] == b"\x89PNG", \
            "앨범 아트 이미지 magic 불일치"
    
    elif ext == ".mp3":
        try:
            tags = ID3(str(dst))
            assert "TIT2" in tags
            assert "APIC:" in tags
            assert len(tags["APIC:"].data) > 1000
        except Exception as e:
            pytest.fail(f"MP3 태그 읽기 실패: {e}")
```

---

## Task 4: 실제 변환 + 수동 검증

**[Phase 3 - 모든 구현 완료 후]**

### 실행 방법

```bash
# 1. 모든 NCM 샘플 변환
cd /home/ubuntu/ncm
python3 convert.py ncms/*.ncm -o /tmp/ncm_output/

# 2. 출력 목록 확인
ls -lh /tmp/ncm_output/

# 3. FLAC 메타데이터 검증
python3 -c "
from mutagen.flac import FLAC
from pathlib import Path

for f in sorted(Path('/tmp/ncm_output').glob('*.flac'))[:5]:
    audio = FLAC(str(f))
    pics = audio.pictures
    print(f'파일: {f.name[:50]}')
    print(f'  제목: {audio.get(\"title\", [\"없음\"])[0]}')
    print(f'  아티스트: {audio.get(\"artist\", [\"없음\"])[0]}')
    print(f'  앨범아트: {len(pics)}개, {len(pics[0].data) if pics else 0} bytes')
    print(f'  길이: {audio.info.length:.1f}초')
    print()
"

# 4. 앨범 아트 이미지 추출 + 검증
python3 -c "
from mutagen.flac import FLAC
from pathlib import Path

f = next(Path('/tmp/ncm_output').glob('*.flac'))
audio = FLAC(str(f))
if audio.pictures:
    cover = audio.pictures[0].data
    print(f'앨범 아트: {len(cover)} bytes, magic={cover[:4].hex()}')
    # JPEG: ffd8ff__ or PNG: 89504e47
    assert cover[:3] == bytes.fromhex('ffd8ff') or cover[:4] == bytes.fromhex('89504e47')
    print('앨범 아트 이미지 포맷: 정상')
"
```

### 합격 기준

| 검증 항목 | 기준 |
|-----------|------|
| 변환 성공률 | 모든 NCM 파일 100% 변환 완료 |
| 파일 크기 | 원본 NCM과 ±5% 이내 (재인코딩 없으므로 거의 동일) |
| FLAC magic | 출력 파일 첫 4바이트 = `fLaC` |
| MP3 magic | 출력 파일 첫 2바이트 = `FF FB`/`FF F3`/`ID3` |
| 메타데이터 | title, artist, album 모두 비어있지 않음 |
| 앨범 아트 | 파일 내 embedded, 크기 > 10KB, JPEG/PNG magic 정상 |
| 오류 없음 | stderr 출력 없음 |

---

## 구현 순서 요약

```
[Phase 1 - 병렬]
  Agent A: ncm_core.py + tests/test_core.py
  Agent B: ncm_tags.py + tests/test_tags.py

[Phase 2 - 순차, Phase 1 완료 후]
  Agent C: convert.py + tests/test_e2e.py

[Phase 3 - 수동 검증]
  실제 NCM 파일 변환 + 합격 기준 확인
```
