"""Download and unpack the NASA PCoE Battery Aging (ARC) dataset.

Source: NASA Ames Prognostics Center of Excellence (PCoE) data repository,
"Battery Data Set" (Saha & Goebel, 2007), hosted by the PHM Society.

The outer archive (~210 MB) contains six nested zips. By default this script
only extracts the first one (BatteryAgingARC-FY08Q4: B0005, B0006, B0007,
B0018) which is the four-cell subset used by most published work.

    python scripts/fetch_nasa.py              # 4-cell FY08Q4 subset
    python scripts/fetch_nasa.py --all-sets   # every nested archive

The .mat files land in data/raw/nasa/mat/ and are NOT committed.
"""

from __future__ import annotations

import argparse
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

DEFAULT_URL = "https://phm-datasets.s3.amazonaws.com/NASA/5.+Battery+Data+Set.zip"
ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw" / "nasa"
MAT_DIR = RAW_DIR / "mat"
DEFAULT_SET = "FY08Q4"


def download(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 1_000_000:
        print(f"[skip] already downloaded: {dest} ({dest.stat().st_size / 1e6:.1f} MB)")
        return dest

    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "cellwise-research/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        print(f"[get ] {url}\n       {total / 1e6:.1f} MB")
        done = 0
        with tmp.open("wb") as fh:
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                if total:
                    print(f"\r       {done / 1e6:6.1f} / {total / 1e6:.1f} MB  {100 * done / total:5.1f}%", end="")
        print()
    tmp.replace(dest)
    return dest


def _extract_mats(blob: bytes, out_dir: Path, label: str, overwrite: bool = False) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        for info in zf.infolist():
            name = info.filename
            if not name.lower().endswith(".mat"):
                continue
            target = out_dir / Path(name).name
            if target.exists() and not overwrite:
                count += 1
                continue
            with zf.open(info) as src, target.open("wb") as dst:
                dst.write(src.read())
            count += 1
    print(f"[unzip] {label}: {count} .mat file(s)")
    return count


def unpack(archive: Path, all_sets: bool = False) -> list[Path]:
    MAT_DIR.mkdir(parents=True, exist_ok=True)
    existing = sorted(MAT_DIR.glob("B*.mat"))
    if existing:
        print(f"[skip] {len(existing)} .mat files already present in {MAT_DIR}")
        return existing

    total = 0
    with zipfile.ZipFile(archive) as outer:
        entries = [i for i in outer.infolist() if not i.is_dir()]
        for info in entries:
            name = info.filename
            if name.lower().endswith(".mat"):
                target = MAT_DIR / Path(name).name
                with outer.open(info) as src, target.open("wb") as dst:
                    dst.write(src.read())
                total += 1
                continue
            if not name.lower().endswith(".zip"):
                continue
            if not all_sets and DEFAULT_SET not in name:
                print(f"[skip] {name} (use --all-sets to extract)")
                continue
            print(f"[read] {name} ({info.file_size / 1e6:.1f} MB)")
            blob = outer.read(info)
            total += _extract_mats(blob, MAT_DIR, Path(name).stem)
    return sorted(MAT_DIR.glob("B*.mat"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--all-sets", action="store_true", help="extract all six nested archives")
    ap.add_argument("--keep-zip", action="store_true", help="keep the outer archive")
    args = ap.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    archive = RAW_DIR / "nasa_battery_arc.zip"
    try:
        path = download(args.url, archive)
        mats = unpack(path, all_sets=args.all_sets)
    except Exception as exc:  # noqa: BLE001 - network failures must be explainable
        print(f"[fail] {type(exc).__name__}: {exc}", file=sys.stderr)
        print("       The dashboard still runs in DEMO mode without this download.", file=sys.stderr)
        return 1

    if not mats:
        print("[fail] no .mat files extracted", file=sys.stderr)
        return 2

    ids = sorted({p.stem for p in mats})
    print(f"[ok  ] {len(mats)} files, battery IDs: {', '.join(ids)}")
    print("[next] restart the dashboard; it rebuilds data/processed/ automatically")
    if not args.keep_zip and archive.exists():
        archive.unlink()
        print("[clean] removed the outer archive (use --keep-zip to keep it)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
