"""
E2E 검증: 실제 NCM 샘플 파일 변환 후 무결성 확인.

검증 항목:
  1. 오디오 포맷 magic bytes (fLaC / FF FB 등)
  2. 메타데이터 title / artist / album
  3. 앨범아트 embedded + JPEG/PNG magic
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from convert import convert_file
from ncm_core import parse_ncm_header
from mutagen.flac import FLAC
from mutagen.id3 import ID3

NCM_DIR = Path("/home/ubuntu/ncm/ncms")
OUT_DIR = Path("/tmp/ncm_test_output")

MP3_MAGICS = {b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xe3"}


def check_flac(dst: Path, expected_title: str, expected_artist: str, expected_album: str):
    with open(dst, "rb") as f:
        magic = f.read(4)
    assert magic == b"fLaC", f"FLAC magic 불일치: {magic.hex()}"

    audio = FLAC(str(dst))
    assert audio.get("title", [""])[0] == expected_title, \
        f"title 불일치: {audio.get('title')} != {expected_title}"
    assert audio.get("artist", [""])[0] == expected_artist, \
        f"artist 불일치: {audio.get('artist')} != {expected_artist}"
    assert audio.get("album", [""])[0] == expected_album, \
        f"album 불일치: {audio.get('album')} != {expected_album}"

    pics = audio.pictures
    assert len(pics) >= 1, "앨범아트 없음"
    cover = pics[0].data
    assert len(cover) > 10_000, f"앨범아트 너무 작음: {len(cover)} bytes"
    assert (cover[:3] == b"\xff\xd8\xff" or cover[:4] == b"\x89PNG"), \
        f"앨범아트 image magic 불일치: {cover[:4].hex()}"
    print(f"  [FLAC] magic=OK, title=OK, artist=OK, album=OK, cover={len(cover)//1024}KB")


def check_mp3(dst: Path, expected_title: str):
    with open(dst, "rb") as f:
        magic = f.read(3)
    is_id3 = magic == b"ID3"
    is_mp3 = magic[:2] in MP3_MAGICS
    assert is_id3 or is_mp3, f"MP3 magic 불일치: {magic.hex()}"

    try:
        tags = ID3(str(dst))
        assert "TIT2" in tags, "TIT2 태그 없음"
        apic = tags.get("APIC:")
        assert apic is not None, "APIC 앨범아트 없음"
        assert len(apic.data) > 10_000, f"앨범아트 너무 작음: {len(apic.data)} bytes"
        cover = apic.data
        assert (cover[:3] == b"\xff\xd8\xff" or cover[:4] == b"\x89PNG"), \
            f"앨범아트 image magic 불일치: {cover[:4].hex()}"
        print(f"  [MP3]  magic=OK, TIT2=OK, cover={len(cover)//1024}KB")
    except Exception as e:
        raise AssertionError(f"MP3 태그 검증 실패: {e}")


def run_e2e():
    ncm_files = sorted(NCM_DIR.glob("*.ncm"))
    if not ncm_files:
        print("NCM 샘플 파일 없음 — 건너뜀")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    passed = 0
    failed = 0

    for ncm_path in ncm_files:
        print(f"\n▶ {ncm_path.name}")
        try:
            header = parse_ncm_header(ncm_path)
            dst = convert_file(ncm_path, OUT_DIR)

            size_mb = dst.stat().st_size / 1024 / 1024
            print(f"  출력: {dst.name} ({size_mb:.1f} MB)")

            if dst.suffix.lower() == ".flac":
                check_flac(
                    dst,
                    expected_title=header.meta.music_name,
                    expected_artist=header.meta.artist,
                    expected_album=header.meta.album,
                )
            else:
                check_mp3(dst, expected_title=header.meta.music_name)

            print("  ✓ 검증 통과")
            passed += 1
        except Exception as e:
            print(f"  ✗ 실패: {e}")
            failed += 1

    print(f"\n{'='*60}")
    print(f"결과: {passed}/{passed+failed} 통과" + (f"  ({failed} 실패)" if failed else "  — 전체 성공"))
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    run_e2e()
