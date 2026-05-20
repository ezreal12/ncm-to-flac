"""
NCM 변환 결과물(FLAC/MP3)에 메타데이터와 앨범 아트를 임베딩하는 태그 라이터 모듈.
"""

from __future__ import annotations

from pathlib import Path

from mutagen.flac import FLAC, Picture
from mutagen.id3 import (
    APIC,
    ID3,
    TALB,
    TLEN,
    TPE1,
    TIT2,
    Encoding,
    ID3NoHeaderError,
)
from mutagen.id3 import PictureType


def _detect_image_mime(data: bytes) -> str:
    """이미지 바이트에서 MIME 타입을 감지한다."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return "image/jpeg"  # fallback


def write_flac_tags(
    path: str | Path,
    music_name: str,
    artist: str,
    album: str,
    duration_ms: int,
    cover: bytes | None,
) -> None:
    """FLAC 파일에 메타데이터와 앨범 아트를 임베딩한다.

    Args:
        path: FLAC 파일 경로
        music_name: 트랙 제목
        artist: 아티스트명
        album: 앨범명
        duration_ms: 재생 시간 (밀리초)
        cover: 앨범 아트 바이트 (없으면 None)
    """
    audio = FLAC(str(path))
    audio["title"] = [music_name]
    audio["artist"] = [artist]
    audio["album"] = [album]

    if cover:
        pic = Picture()
        pic.data = cover
        pic.type = PictureType.COVER_FRONT  # = 3
        pic.mime = _detect_image_mime(cover)
        pic.width = 0
        pic.height = 0
        pic.depth = 0
        audio.clear_pictures()
        audio.add_picture(pic)

    audio.save()


def write_mp3_tags(
    path: str | Path,
    music_name: str,
    artist: str,
    album: str,
    duration_ms: int,
    cover: bytes | None,
) -> None:
    """MP3/WAV 파일에 ID3v2 메타데이터와 앨범 아트를 임베딩한다.

    Args:
        path: MP3/WAV 파일 경로
        music_name: 트랙 제목
        artist: 아티스트명
        album: 앨범명
        duration_ms: 재생 시간 (밀리초)
        cover: 앨범 아트 바이트 (없으면 None)
    """
    try:
        tags = ID3(str(path))
    except ID3NoHeaderError:
        tags = ID3()

    tags.add(TIT2(encoding=Encoding.UTF8, text=[music_name]))
    tags.add(TPE1(encoding=Encoding.UTF8, text=[artist]))
    tags.add(TALB(encoding=Encoding.UTF8, text=[album]))
    tags.add(TLEN(encoding=Encoding.UTF8, text=[str(duration_ms)]))

    if cover:
        tags.add(
            APIC(
                encoding=Encoding.UTF8,
                mime=_detect_image_mime(cover),
                type=3,  # COVER_FRONT
                desc="Cover",
                data=cover,
            )
        )

    tags.save(str(path), v2_version=3)


def write_tags(
    path: str | Path,
    music_name: str,
    artist: str,
    album: str,
    duration_ms: int,
    cover: bytes | None,
) -> None:
    """파일 확장자를 자동 감지하여 적절한 태그 라이터를 호출한다.

    Args:
        path: 오디오 파일 경로 (.flac / .mp3 / .wav)
        music_name: 트랙 제목
        artist: 아티스트명
        album: 앨범명
        duration_ms: 재생 시간 (밀리초)
        cover: 앨범 아트 바이트 (없으면 None)

    Raises:
        ValueError: 지원하지 않는 확장자인 경우
    """
    ext = Path(path).suffix.lower()
    if ext == ".flac":
        write_flac_tags(path, music_name, artist, album, duration_ms, cover)
    elif ext in (".mp3", ".wav"):
        write_mp3_tags(path, music_name, artist, album, duration_ms, cover)
    else:
        raise ValueError(f"Unsupported format: {ext}")
