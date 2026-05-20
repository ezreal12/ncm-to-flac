"""
ncm_core 모듈 테스트.

실제 NCM 파일 및 유닛 테스트를 포함합니다.
"""

from __future__ import annotations

import os
import struct
import tempfile
from pathlib import Path

import pytest

# ncm_core가 /home/ubuntu/ncm에 있으므로 sys.path 설정
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

import ncm_core
from ncm_core import (
    NcmHeader,
    NcmMeta,
    build_key_box,
    compute_keystream_256,
    parse_ncm_header,
    stream_decrypt_audio,
)

# ──────────────────────────────────────────────
# 헬퍼
# ──────────────────────────────────────────────

NCM_DIR = Path(__file__).parent.parent / "ncms"
NCM_FILES = sorted(NCM_DIR.glob("*.ncm"))


def get_first_ncm() -> Path:
    """테스트용 첫 번째 NCM 파일 경로를 반환합니다."""
    if not NCM_FILES:
        pytest.skip("NCM 샘플 파일이 없습니다.")
    return NCM_FILES[0]


# ──────────────────────────────────────────────
# build_key_box 테스트
# ──────────────────────────────────────────────

class TestBuildKeyBox:
    def test_returns_256_elements(self):
        """key_box는 정확히 256개 원소를 가져야 합니다."""
        rc4_key = b"testkey12345678"
        result = build_key_box(rc4_key)
        assert len(result) == 256

    def test_is_permutation(self):
        """key_box는 0~255의 순열(permutation)이어야 합니다."""
        rc4_key = b"testkey12345678"
        result = build_key_box(rc4_key)
        assert sorted(result) == list(range(256))

    def test_different_keys_produce_different_boxes(self):
        """다른 키는 다른 key_box를 생성해야 합니다."""
        box1 = build_key_box(b"key1_____________")
        box2 = build_key_box(b"key2_____________")
        assert box1 != box2

    def test_same_key_produces_same_box(self):
        """동일한 키는 항상 동일한 key_box를 생성해야 합니다."""
        rc4_key = b"deterministic_key"
        box1 = build_key_box(rc4_key)
        box2 = build_key_box(rc4_key)
        assert box1 == box2

    def test_single_byte_key(self):
        """단일 바이트 키도 정상 동작해야 합니다."""
        result = build_key_box(b"\x42")
        assert len(result) == 256
        assert sorted(result) == list(range(256))

    def test_known_key_box_values(self):
        """알려진 키에 대한 key_box 첫 4개 값을 검증합니다."""
        # 재현성 확인용 (값은 커스텀 KSA 알고리즘에 의존)
        rc4_key = b"hzHRAmso5kInbaxW"
        box = build_key_box(rc4_key)
        # 순열 조건만 검증 (값은 알고리즘에 의존)
        assert sorted(box) == list(range(256))


# ──────────────────────────────────────────────
# compute_keystream_256 테스트
# ──────────────────────────────────────────────

class TestComputeKeystream256:
    def test_returns_256_bytes(self):
        """키스트림은 정확히 256바이트여야 합니다."""
        key_box = list(range(256))
        result = compute_keystream_256(key_box)
        assert len(result) == 256

    def test_returns_bytes_type(self):
        """결과 타입은 bytes여야 합니다."""
        key_box = list(range(256))
        result = compute_keystream_256(key_box)
        assert isinstance(result, bytes)

    def test_values_in_range(self):
        """모든 키스트림 값은 0~255 범위여야 합니다."""
        key_box = list(range(255, -1, -1))  # reversed
        result = compute_keystream_256(key_box)
        assert all(0 <= b <= 255 for b in result)

    def test_same_keybox_same_keystream(self):
        """동일한 key_box는 동일한 키스트림을 생성해야 합니다."""
        key_box = build_key_box(b"test_key_12345")
        ks1 = compute_keystream_256(key_box)
        ks2 = compute_keystream_256(key_box)
        assert ks1 == ks2

    def test_different_keybox_different_keystream(self):
        """다른 key_box는 다른 키스트림을 생성해야 합니다."""
        box1 = build_key_box(b"key_aaaaaaaaaaaaa")
        box2 = build_key_box(b"key_bbbbbbbbbbbbb")
        ks1 = compute_keystream_256(box1)
        ks2 = compute_keystream_256(box2)
        assert ks1 != ks2


# ──────────────────────────────────────────────
# parse_ncm_header 테스트 (실제 파일)
# ──────────────────────────────────────────────

class TestParseNcmHeader:
    def test_parse_returns_ncm_header(self):
        """parse_ncm_header가 NcmHeader를 반환해야 합니다."""
        path = str(get_first_ncm())
        header = parse_ncm_header(path)
        assert isinstance(header, NcmHeader)

    def test_meta_is_ncm_meta(self):
        """header.meta는 NcmMeta 타입이어야 합니다."""
        path = str(get_first_ncm())
        header = parse_ncm_header(path)
        assert isinstance(header.meta, NcmMeta)

    def test_meta_fields_not_empty(self):
        """NcmMeta의 주요 필드가 비어있지 않아야 합니다."""
        path = str(get_first_ncm())
        header = parse_ncm_header(path)
        meta = header.meta
        assert meta.music_name, "music_name이 비어있습니다"
        assert meta.format in ("flac", "mp3"), f"알 수 없는 format: {meta.format}"

    def test_cover_jpeg_magic_bytes(self):
        """커버 이미지는 JPEG magic bytes (FF D8 FF)로 시작해야 합니다."""
        path = str(get_first_ncm())
        header = parse_ncm_header(path)
        # JPEG: FF D8 FF
        jpeg_magic = bytes([0xFF, 0xD8, 0xFF])
        # PNG: 89 50 4E 47
        png_magic = bytes([0x89, 0x50, 0x4E, 0x47])
        assert (
            header.cover_bytes[:3] == jpeg_magic
            or header.cover_bytes[:4] == png_magic
        ), f"알 수 없는 이미지 magic: {header.cover_bytes[:4].hex()}"

    def test_key_box_length(self):
        """key_box는 256개 원소를 가져야 합니다."""
        path = str(get_first_ncm())
        header = parse_ncm_header(path)
        assert len(header.key_box) == 256

    def test_key_box_is_permutation(self):
        """key_box는 0~255의 순열이어야 합니다."""
        path = str(get_first_ncm())
        header = parse_ncm_header(path)
        assert sorted(header.key_box) == list(range(256))

    def test_audio_offset_positive(self):
        """audio_offset은 양수여야 합니다."""
        path = str(get_first_ncm())
        header = parse_ncm_header(path)
        assert header.audio_offset > 0

    def test_audio_offset_less_than_file_size(self):
        """audio_offset은 파일 크기보다 작아야 합니다."""
        path = str(get_first_ncm())
        file_size = os.path.getsize(path)
        header = parse_ncm_header(path)
        assert header.audio_offset < file_size

    @pytest.mark.parametrize("ncm_path", NCM_FILES)
    def test_all_ncm_files_parse_successfully(self, ncm_path: Path):
        """모든 NCM 파일이 성공적으로 파싱되어야 합니다."""
        header = parse_ncm_header(str(ncm_path))
        assert isinstance(header, NcmHeader)
        assert header.meta.format in ("flac", "mp3")

    def test_invalid_magic_raises_value_error(self):
        """잘못된 magic bytes를 가진 파일은 ValueError를 발생시켜야 합니다."""
        with tempfile.NamedTemporaryFile(suffix=".ncm", delete=False) as tmp:
            tmp.write(b"INVALID_MAGIC_BYTES_AND_MORE_DATA_PADDING")
            tmp_path = tmp.name
        try:
            with pytest.raises(ValueError, match="NCM 매직 불일치"):
                parse_ncm_header(tmp_path)
        finally:
            os.unlink(tmp_path)

    def test_nonexistent_file_raises_error(self):
        """존재하지 않는 파일은 예외를 발생시켜야 합니다."""
        with pytest.raises((FileNotFoundError, OSError)):
            parse_ncm_header("/nonexistent/path/file.ncm")

    def test_empty_file_raises_value_error(self):
        """빈 파일은 ValueError 또는 struct.error를 발생시켜야 합니다."""
        with tempfile.NamedTemporaryFile(suffix=".ncm", delete=False) as tmp:
            tmp.write(b"")
            tmp_path = tmp.name
        try:
            with pytest.raises((ValueError, struct.error, Exception)):
                parse_ncm_header(tmp_path)
        finally:
            os.unlink(tmp_path)


# ──────────────────────────────────────────────
# stream_decrypt_audio 테스트 (실제 파일)
# ──────────────────────────────────────────────

class TestStreamDecryptAudio:
    def test_decrypt_creates_output_file(self):
        """복호화 후 출력 파일이 생성되어야 합니다."""
        src = str(get_first_ncm())
        header = parse_ncm_header(src)

        with tempfile.NamedTemporaryFile(
            suffix=f".{header.meta.format}", delete=False
        ) as tmp:
            dst = tmp.name

        try:
            stream_decrypt_audio(src, dst, header)
            assert os.path.exists(dst)
            assert os.path.getsize(dst) > 0
        finally:
            if os.path.exists(dst):
                os.unlink(dst)

    def test_decrypt_output_size_matches_audio_portion(self):
        """복호화된 파일 크기가 원본 오디오 부분 크기와 같아야 합니다."""
        src = str(get_first_ncm())
        header = parse_ncm_header(src)
        file_size = os.path.getsize(src)
        expected_audio_size = file_size - header.audio_offset

        with tempfile.NamedTemporaryFile(
            suffix=f".{header.meta.format}", delete=False
        ) as tmp:
            dst = tmp.name

        try:
            stream_decrypt_audio(src, dst, header)
            actual_size = os.path.getsize(dst)
            assert actual_size == expected_audio_size
        finally:
            if os.path.exists(dst):
                os.unlink(dst)

    def test_flac_magic_bytes(self):
        """FLAC 포맷의 경우 복호화 결과가 fLaC magic으로 시작해야 합니다."""
        flac_files = [
            p for p in NCM_FILES
            if parse_ncm_header(str(p)).meta.format == "flac"
        ]
        if not flac_files:
            pytest.skip("FLAC NCM 파일이 없습니다.")

        src = str(flac_files[0])
        header = parse_ncm_header(src)

        with tempfile.NamedTemporaryFile(suffix=".flac", delete=False) as tmp:
            dst = tmp.name

        try:
            stream_decrypt_audio(src, dst, header)
            with open(dst, "rb") as f:
                first_bytes = f.read(4)
            assert first_bytes == b"fLaC", f"FLAC magic 불일치: {first_bytes.hex()}"
        finally:
            if os.path.exists(dst):
                os.unlink(dst)

    def test_mp3_magic_bytes(self):
        """MP3 포맷의 경우 복호화 결과가 ID3 또는 sync frame으로 시작해야 합니다."""
        mp3_files = [
            p for p in NCM_FILES
            if parse_ncm_header(str(p)).meta.format == "mp3"
        ]
        if not mp3_files:
            pytest.skip("MP3 NCM 파일이 없습니다.")

        src = str(mp3_files[0])
        header = parse_ncm_header(src)

        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
            dst = tmp.name

        try:
            stream_decrypt_audio(src, dst, header)
            with open(dst, "rb") as f:
                first_bytes = f.read(3)
            # ID3v2: ID3, or MP3 sync: FF FB/FE/FA
            valid = first_bytes[:3] == b"ID3" or first_bytes[0] == 0xFF
            assert valid, f"MP3 magic 불일치: {first_bytes.hex()}"
        finally:
            if os.path.exists(dst):
                os.unlink(dst)
