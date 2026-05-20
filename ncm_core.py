"""
NCM (NetEase Cloud Music) 파일 복호화 모듈.

NCM 바이너리 포맷을 파싱하고, RC4 기반 스트리밍 오디오 복호화를 수행합니다.
"""

from __future__ import annotations

import base64
import json
import struct
from dataclasses import dataclass

import numpy as np
from cryptography.hazmat.decrepit.ciphers.algorithms import ARC4  # noqa: F401
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

# ──────────────────────────────────────────────
# 암호화 상수
# ──────────────────────────────────────────────
MAGIC = b"CTENFDAM"
CORE_KEY = b"hzHRAmso5kInbaxW"          # 16 bytes
META_KEY = b"#14ljk_!\\]&0U<'("          # 16 bytes
KEY_MASK: int = 0x64
META_MASK: int = 0x63
KEY_PREFIX = b"neteasecloudmusic"         # 17 bytes
META_PREFIX = b"163 key(Don't modify):"   # 22 bytes
MUSIC_MARKER = b"music:"                  # 6 bytes

# ──────────────────────────────────────────────
# 데이터 클래스
# ──────────────────────────────────────────────


@dataclass
class NcmMeta:
    music_name: str
    artist: str       # ", " join
    album: str
    format: str       # "flac" or "mp3"
    duration_ms: int
    bitrate: int


@dataclass
class NcmHeader:
    meta: NcmMeta
    cover_bytes: bytes
    key_box: list[int]
    audio_offset: int


# ──────────────────────────────────────────────
# AES-128-ECB 복호화 헬퍼
# ──────────────────────────────────────────────

def _aes_128_ecb_decrypt(data: bytes, key: bytes) -> bytes:
    """AES-128-ECB + PKCS7 패딩 제거 복호화."""
    cipher = Cipher(algorithms.AES(key), modes.ECB())
    decryptor = cipher.decryptor()
    padded = decryptor.update(data) + decryptor.finalize()

    unpadder = padding.PKCS7(128).unpadder()
    return unpadder.update(padded) + unpadder.finalize()


# ──────────────────────────────────────────────
# Key Block 복호화
# ──────────────────────────────────────────────

def _decode_key_block(raw: bytes) -> bytes:
    """
    Key Block을 복호화하여 rc4_key를 반환합니다.

    1. XOR 0x64 해제
    2. AES-128-ECB-PKCS7 복호화 (CORE_KEY)
    3. 앞 17바이트 == b"neteasecloudmusic" 검증
    4. rc4_key = 복호화_결과[17:]
    """
    unxored = bytes(b ^ KEY_MASK for b in raw)
    decrypted = _aes_128_ecb_decrypt(unxored, CORE_KEY)

    if not decrypted.startswith(KEY_PREFIX):
        raise ValueError(
            f"Key block prefix 불일치: expected {KEY_PREFIX!r}, got {decrypted[:17]!r}"
        )

    return decrypted[len(KEY_PREFIX):]


# ──────────────────────────────────────────────
# Meta Block 복호화
# ──────────────────────────────────────────────

def _decode_meta_block(raw: bytes) -> NcmMeta:
    """
    Meta Block을 복호화하여 NcmMeta를 반환합니다.

    1. XOR 0x63 해제
    2. 앞 22바이트 == b"163 key(Don't modify):" 검증
    3. base64 디코딩
    4. AES-128-ECB-PKCS7 복호화 (META_KEY)
    5. 앞 6바이트 == b"music:" 검증
    6. json.loads
    """
    unxored = bytes(b ^ META_MASK for b in raw)

    if not unxored.startswith(META_PREFIX):
        raise ValueError(
            f"Meta block prefix 불일치: expected {META_PREFIX!r}, got {unxored[:22]!r}"
        )

    b64_data = unxored[len(META_PREFIX):]
    decoded = base64.b64decode(b64_data)
    decrypted = _aes_128_ecb_decrypt(decoded, META_KEY)

    if not decrypted.startswith(MUSIC_MARKER):
        raise ValueError(
            f"Music marker 불일치: expected {MUSIC_MARKER!r}, got {decrypted[:6]!r}"
        )

    json_bytes = decrypted[len(MUSIC_MARKER):]
    info = json.loads(json_bytes)

    # artist 필드: 리스트[[name, id], ...] → "name, name" 형식
    raw_artists = info.get("artist", [])
    if isinstance(raw_artists, list):
        artist_names = []
        for entry in raw_artists:
            if isinstance(entry, list) and len(entry) >= 1:
                artist_names.append(str(entry[0]))
            elif isinstance(entry, str):
                artist_names.append(entry)
        artist_str = ", ".join(artist_names)
    else:
        artist_str = str(raw_artists)

    return NcmMeta(
        music_name=str(info.get("musicName", "")),
        artist=artist_str,
        album=str(info.get("album", "")),
        format=str(info.get("format", "")),
        duration_ms=int(info.get("duration", 0)),
        bitrate=int(info.get("bitrate", 0)),
    )


# ──────────────────────────────────────────────
# RC4 커스텀 KSA
# ──────────────────────────────────────────────

def build_key_box(rc4_key: bytes) -> list[int]:
    """
    표준 RC4와 다른 커스텀 KSA.

    last_byte 누적 변수를 추가로 사용합니다.
    """
    key_box = list(range(256))
    last_byte = 0
    key_offset = 0

    for i in range(256):
        c = (key_box[i] + last_byte + rc4_key[key_offset]) & 0xFF
        key_offset = (key_offset + 1) % len(rc4_key)
        key_box[i], key_box[c] = key_box[c], key_box[i]
        last_byte = c

    return key_box


# ──────────────────────────────────────────────
# RC4 커스텀 PRGA (256바이트 주기)
# ──────────────────────────────────────────────

def compute_keystream_256(key_box: list[int]) -> bytes:
    """
    256바이트 키스트림을 계산합니다.

    i는 u8 범위(0-255)로 wraparound → 키스트림이 256바이트마다 정확히 반복.
    """
    ks = bytearray(256)
    for idx in range(256):
        i = (idx + 1) & 0xFF      # i: 1~255, 0 (wraps)
        a = key_box[i]
        b = key_box[(a + i) & 0xFF]
        c = (a + b) & 0xFF
        ks[idx] = key_box[c]
    return bytes(ks)


# ──────────────────────────────────────────────
# NCM 헤더 파싱
# ──────────────────────────────────────────────

def parse_ncm_header(filepath: str) -> NcmHeader:
    """
    NCM 파일을 파싱하여 NcmHeader를 반환합니다.

    NCM 바이너리 포맷:
      [0~7]    8 bytes  Magic: CTENFDAM
      [8~9]    2 bytes  Gap (skip)
      [10~13]  4 bytes  key_length: uint32 LE
      [14~14+K-1]   K bytes  Key block (XOR 0x64)
      [14+K~17+K]   4 bytes  meta_length: uint32 LE
      [18+K~17+K+M] M bytes  Meta block (XOR 0x63)
      [18+K+M~21+K+M] 4 bytes  CRC32 (skip)
      [22+K+M]  1 byte   padding (skip)
      [23+K+M~26+K+M] 4 bytes  cover_frame_length: uint32 LE
      [27+K+M~30+K+M] 4 bytes  cover_data_length: uint32 LE
      [31+K+M~31+K+M+D-1] D bytes  Cover image
      [31+K+M+cover_frame_length ~ EOF]  Audio data (RC4 encrypted)

    Args:
        filepath: NCM 파일 경로

    Returns:
        NcmHeader 데이터클래스

    Raises:
        ValueError: 파일 형식이 올바르지 않을 때
        FileNotFoundError: 파일이 없을 때
    """
    with open(filepath, "rb") as f:
        # 매직 검증
        magic = f.read(8)
        if magic != MAGIC:
            raise ValueError(
                f"NCM 매직 불일치: expected {MAGIC!r}, got {magic!r}"
            )

        # Gap 2바이트 skip
        f.read(2)

        # Key block
        (key_length,) = struct.unpack("<I", f.read(4))
        key_raw = f.read(key_length)
        if len(key_raw) != key_length:
            raise ValueError(f"Key block 읽기 실패: expected {key_length}, got {len(key_raw)}")
        rc4_key = _decode_key_block(key_raw)

        # Meta block
        (meta_length,) = struct.unpack("<I", f.read(4))
        meta_raw = f.read(meta_length)
        if len(meta_raw) != meta_length:
            raise ValueError(f"Meta block 읽기 실패: expected {meta_length}, got {len(meta_raw)}")
        meta = _decode_meta_block(meta_raw)

        # CRC32 (4 bytes) + padding (1 byte) skip
        f.read(4)
        f.read(1)

        # Cover image
        (cover_frame_length,) = struct.unpack("<I", f.read(4))
        (cover_data_length,) = struct.unpack("<I", f.read(4))
        cover_bytes = f.read(cover_data_length)
        if len(cover_bytes) != cover_data_length:
            raise ValueError(
                f"Cover 읽기 실패: expected {cover_data_length}, got {len(cover_bytes)}"
            )

        # cover_frame_length 기준으로 audio_offset 계산
        # 현재 파일 포인터 위치: 31 + K + M 에 해당 (cover data 읽은 직후)
        # audio_offset = (cover data 시작) + cover_frame_length
        # cover data 시작 위치 = 현재 위치 - cover_data_length
        cover_start = f.tell() - cover_data_length
        audio_offset = cover_start + cover_frame_length

    key_box = build_key_box(rc4_key)

    return NcmHeader(
        meta=meta,
        cover_bytes=cover_bytes,
        key_box=key_box,
        audio_offset=audio_offset,
    )


# ──────────────────────────────────────────────
# 스트리밍 오디오 복호화
# ──────────────────────────────────────────────

def stream_decrypt_audio(src_path: str, dst_path: str, header: NcmHeader) -> None:
    """
    NCM 파일에서 암호화된 오디오를 복호화하여 dst_path에 씁니다.

    64KB(256 * 256) 청크 단위로 스트리밍 처리합니다.
    매 청크는 키스트림 인덱스 0에서 시작합니다 (256의 배수이므로).

    Args:
        src_path: 원본 NCM 파일 경로
        dst_path: 복호화된 오디오 출력 경로
        header: parse_ncm_header()로 얻은 NcmHeader
    """
    ks = np.frombuffer(compute_keystream_256(header.key_box), dtype=np.uint8)
    CHUNK = 256 * 256  # 65536 bytes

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
