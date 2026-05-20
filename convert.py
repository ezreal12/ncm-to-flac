"""
NCM 파일을 FLAC/MP3로 무손실 변환하는 CLI 스크립트.

사용법:
  python3 convert.py <파일들>                  # 원본 위치에 변환
  python3 convert.py <파일들> -o <출력폴더>   # 지정 폴더에 변환
  python3 convert.py 'ncms/*.ncm' -o /tmp/out
"""
from __future__ import annotations

import argparse
import glob
import sys
from pathlib import Path

from ncm_core import NcmHeader, parse_ncm_header, stream_decrypt_audio
from ncm_tags import write_tags


def convert_file(src: Path, output_dir: Path | None = None) -> Path:
    """NCM 파일 하나를 변환. 성공 시 출력 경로 반환."""
    header: NcmHeader = parse_ncm_header(src)
    ext = header.meta.format  # "flac" or "mp3"

    if output_dir is None:
        dst = src.with_suffix(f".{ext}")
    else:
        output_dir.mkdir(parents=True, exist_ok=True)
        dst = output_dir / src.with_suffix(f".{ext}").name

    stream_decrypt_audio(src, dst, header)

    write_tags(
        dst,
        music_name=header.meta.music_name,
        artist=header.meta.artist,
        album=header.meta.album,
        duration_ms=header.meta.duration_ms,
        cover=header.cover_bytes,
    )

    return dst


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="convert.py",
        description="NCM 파일을 FLAC/MP3로 무손실 변환합니다.",
    )
    parser.add_argument(
        "files",
        nargs="+",
        help="변환할 .ncm 파일 경로 (glob 패턴 가능: 'ncms/*.ncm')",
    )
    parser.add_argument(
        "-o", "--output-dir",
        metavar="DIR",
        help="출력 디렉토리 (생략 시 원본 파일과 같은 위치)",
    )
    args = parser.parse_args()

    output_dir = Path(args.output_dir) if args.output_dir else None

    # glob 패턴 확장
    ncm_paths: list[Path] = []
    for pattern in args.files:
        expanded = glob.glob(pattern)
        if expanded:
            ncm_paths.extend(Path(p) for p in sorted(expanded))
        else:
            ncm_paths.append(Path(pattern))

    if not ncm_paths:
        print("변환할 NCM 파일이 없습니다.", file=sys.stderr)
        return 1

    failed = 0
    for ncm_path in ncm_paths:
        try:
            dst = convert_file(ncm_path, output_dir)
            size_mb = dst.stat().st_size / 1024 / 1024
            print(f"[OK]   {ncm_path.name}  →  {dst.name}  ({size_mb:.1f} MB)")
        except Exception as e:
            print(
                f"[FAIL] {ncm_path.name}  —  {type(e).__name__}: {e}",
                file=sys.stderr,
            )
            failed += 1

    total = len(ncm_paths)
    ok = total - failed
    print(f"\n완료: {ok}/{total} 성공" + (f", {failed} 실패" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
