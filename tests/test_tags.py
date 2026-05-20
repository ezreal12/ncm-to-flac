"""
ncm_tags 모듈 단위 테스트.

FLAC/MP3 파일에 메타데이터와 앨범 아트가 올바르게 임베딩되는지 검증한다.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from mutagen.flac import FLAC
from mutagen.id3 import ID3

from ncm_tags import (
    _detect_image_mime,
    write_flac_tags,
    write_mp3_tags,
    write_tags,
)

# ──────────────────────────────────────────────────────────────
# 픽스처
# ──────────────────────────────────────────────────────────────

NCMS_DIR = Path(__file__).parent.parent / "ncms"
SAMPLE_FLAC = NCMS_DIR / "鸣潮先约电台 - Catch Me If You Can.flac"

# 최소 PNG (1×1 투명 픽셀)
_PNG_1PX = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\n"
    b"IDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)

# 최소 JPEG 시그니처 (실제 이미지가 아니어도 MIME 감지에 사용)
_JPEG_MAGIC = b"\xff\xd8\xff\xe0" + b"\x00" * 16


@pytest.fixture()
def flac_path(tmp_path: Path) -> Path:
    """tmp_path에 FLAC 샘플 파일을 복사한다."""
    dst = tmp_path / "sample.flac"
    shutil.copy(SAMPLE_FLAC, dst)
    return dst


@pytest.fixture()
def empty_flac_path(tmp_path: Path) -> Path:
    """mutagen으로 빈 FLAC 파일을 생성한다."""
    path = tmp_path / "empty.flac"
    audio = FLAC()
    audio.save(str(path))
    return path


@pytest.fixture()
def mp3_path(tmp_path: Path) -> Path:
    """ID3NoHeaderError 처리를 확인하기 위한 가짜 MP3 파일을 생성한다."""
    path = tmp_path / "fake.mp3"
    path.write_bytes(b"\xff\xfb" + b"\x00" * 500)
    return path


# ──────────────────────────────────────────────────────────────
# _detect_image_mime 테스트
# ──────────────────────────────────────────────────────────────


class TestDetectImageMime:
    def test_jpeg_magic(self) -> None:
        assert _detect_image_mime(b"\xff\xd8\xff" + b"\x00" * 10) == "image/jpeg"

    def test_png_magic(self) -> None:
        assert _detect_image_mime(b"\x89PNG\r\n\x1a\n" + b"\x00" * 10) == "image/png"

    def test_unknown_fallback(self) -> None:
        assert _detect_image_mime(b"\x00\x01\x02\x03") == "image/jpeg"

    def test_jpeg_priority_over_other(self) -> None:
        # FF D8 FF 로 시작하면 PNG 바이트가 뒤에 있어도 JPEG
        data = b"\xff\xd8\xff" + b"\x89PNG\r\n\x1a\n"
        assert _detect_image_mime(data) == "image/jpeg"


# ──────────────────────────────────────────────────────────────
# write_flac_tags 테스트
# ──────────────────────────────────────────────────────────────


class TestWriteFlacTags:
    def test_basic_tags_written(self, flac_path: Path) -> None:
        write_flac_tags(flac_path, "테스트 제목", "테스트 아티스트", "테스트 앨범", 180_000, None)
        audio = FLAC(str(flac_path))
        assert audio["title"] == ["테스트 제목"]
        assert audio["artist"] == ["테스트 아티스트"]
        assert audio["album"] == ["테스트 앨범"]

    def test_korean_metadata_utf8(self, flac_path: Path) -> None:
        title = "개화 (Blooming)"
        artist = "신유미"
        album = "鸣潮 OST"
        write_flac_tags(flac_path, title, artist, album, 210_000, None)
        audio = FLAC(str(flac_path))
        assert audio["title"] == [title]
        assert audio["artist"] == [artist]
        assert audio["album"] == [album]

    def test_cover_art_embedded(self, flac_path: Path) -> None:
        write_flac_tags(flac_path, "Title", "Artist", "Album", 0, _PNG_1PX)
        audio = FLAC(str(flac_path))
        assert len(audio.pictures) >= 1
        pic = audio.pictures[0]
        assert pic.type == 3  # COVER_FRONT
        assert pic.mime == "image/png"
        assert pic.data == _PNG_1PX

    def test_jpeg_cover_mime_detected(self, flac_path: Path) -> None:
        write_flac_tags(flac_path, "T", "A", "B", 0, _JPEG_MAGIC)
        audio = FLAC(str(flac_path))
        assert audio.pictures[0].mime == "image/jpeg"

    def test_no_cover_no_pictures_added(self, empty_flac_path: Path) -> None:
        write_flac_tags(empty_flac_path, "T", "A", "B", 0, None)
        audio = FLAC(str(empty_flac_path))
        assert len(audio.pictures) == 0

    def test_existing_picture_replaced(self, flac_path: Path) -> None:
        # 먼저 PNG 아트 추가
        write_flac_tags(flac_path, "T", "A", "B", 0, _PNG_1PX)
        # JPEG 아트로 교체
        write_flac_tags(flac_path, "T", "A", "B", 0, _JPEG_MAGIC)
        audio = FLAC(str(flac_path))
        assert len(audio.pictures) == 1
        assert audio.pictures[0].mime == "image/jpeg"


# ──────────────────────────────────────────────────────────────
# write_mp3_tags 테스트
# ──────────────────────────────────────────────────────────────


class TestWriteMp3Tags:
    def test_basic_tags_written(self, mp3_path: Path) -> None:
        write_mp3_tags(mp3_path, "MP3 제목", "MP3 아티스트", "MP3 앨범", 200_000, None)
        tags = ID3(str(mp3_path))
        assert str(tags["TIT2"]) == "MP3 제목"
        assert str(tags["TPE1"]) == "MP3 아티스트"
        assert str(tags["TALB"]) == "MP3 앨범"

    def test_duration_tag_written(self, mp3_path: Path) -> None:
        write_mp3_tags(mp3_path, "T", "A", "B", 123_456, None)
        tags = ID3(str(mp3_path))
        assert str(tags["TLEN"]) == "123456"

    def test_cover_art_embedded(self, mp3_path: Path) -> None:
        write_mp3_tags(mp3_path, "T", "A", "B", 0, _PNG_1PX)
        tags = ID3(str(mp3_path))
        apic = tags.getall("APIC")[0]
        assert apic.type == 3  # COVER_FRONT
        assert apic.mime == "image/png"
        assert apic.data == _PNG_1PX

    def test_jpeg_cover_mime_detected(self, mp3_path: Path) -> None:
        write_mp3_tags(mp3_path, "T", "A", "B", 0, _JPEG_MAGIC)
        tags = ID3(str(mp3_path))
        apic = tags.getall("APIC")[0]
        assert apic.mime == "image/jpeg"

    def test_no_cover_no_apic(self, mp3_path: Path) -> None:
        write_mp3_tags(mp3_path, "T", "A", "B", 0, None)
        tags = ID3(str(mp3_path))
        assert len(tags.getall("APIC")) == 0

    def test_id3_no_header_handled(self, tmp_path: Path) -> None:
        """ID3NoHeaderError 발생 시 새 태그를 생성해야 한다."""
        path = tmp_path / "no_header.mp3"
        path.write_bytes(b"\xff\xfb" + b"\x00" * 200)
        write_mp3_tags(path, "새 태그", "아티스트", "앨범", 0, None)
        tags = ID3(str(path))
        assert str(tags["TIT2"]) == "새 태그"

    def test_korean_metadata_utf8(self, mp3_path: Path) -> None:
        title = "One More Wish（日文版）"
        artist = "Cö shu Nie"
        album = "鸣潮"
        write_mp3_tags(mp3_path, title, artist, album, 0, None)
        tags = ID3(str(mp3_path))
        assert str(tags["TIT2"]) == title
        assert str(tags["TPE1"]) == artist
        assert str(tags["TALB"]) == album


# ──────────────────────────────────────────────────────────────
# write_tags (자동 감지) 테스트
# ──────────────────────────────────────────────────────────────


class TestWriteTags:
    def test_flac_extension_dispatched(self, flac_path: Path) -> None:
        write_tags(flac_path, "자동 감지 제목", "아티스트", "앨범", 0, None)
        audio = FLAC(str(flac_path))
        assert audio["title"] == ["자동 감지 제목"]

    def test_mp3_extension_dispatched(self, mp3_path: Path) -> None:
        write_tags(mp3_path, "MP3 자동 감지", "아티스트", "앨범", 0, None)
        tags = ID3(str(mp3_path))
        assert str(tags["TIT2"]) == "MP3 자동 감지"

    def test_wav_extension_dispatched(self, tmp_path: Path) -> None:
        path = tmp_path / "fake.wav"
        path.write_bytes(b"\xff\xfb" + b"\x00" * 200)
        write_tags(path, "WAV 제목", "아티스트", "앨범", 0, None)
        tags = ID3(str(path))
        assert str(tags["TIT2"]) == "WAV 제목"

    def test_unsupported_extension_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "audio.ogg"
        path.write_bytes(b"\x00" * 10)
        with pytest.raises(ValueError, match="Unsupported format"):
            write_tags(path, "T", "A", "B", 0, None)

    def test_unknown_extension_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "audio.aac"
        path.write_bytes(b"\x00" * 10)
        with pytest.raises(ValueError, match="Unsupported format"):
            write_tags(path, "T", "A", "B", 0, None)

    def test_cover_through_write_tags_flac(self, flac_path: Path) -> None:
        write_tags(flac_path, "T", "A", "B", 0, _PNG_1PX)
        audio = FLAC(str(flac_path))
        assert len(audio.pictures) >= 1
        assert audio.pictures[0].data == _PNG_1PX

    def test_cover_through_write_tags_mp3(self, mp3_path: Path) -> None:
        write_tags(mp3_path, "T", "A", "B", 0, _PNG_1PX)
        tags = ID3(str(mp3_path))
        assert tags.getall("APIC")[0].data == _PNG_1PX
