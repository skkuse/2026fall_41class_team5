"""Step 2: metadata-only inventory of the review sources + safe extraction into private_data/work/<zip-sha256>/.

Never modifies the raw data root. Prints counts only. Usage:
  python -I -m tools.ingest.inventory_reviews --raw-root <data dir> --out private_data
"""

from __future__ import annotations

import argparse
import json
import zipfile
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

from .reviews_lib import audit_zip, decode_zip_name, is_junk, nfc, sha256_file

UNNAMED_DIR = "이름미지정_강의평"
SHARED_DIR = "강의평수집_공유용"  # extracted collection folders handed over after the zips (same file naming)
LISTS_DIR = "everytime 기준 강의"


@dataclass
class FileRec:
    container: str  # e.g. "zip:4. 공과대학" or "dir:이름미지정_강의평"
    rel_path: str  # NFC path inside the container
    abs_path: str  # where we read it from (work dir or raw folder)
    sha256: str
    size: int


def _extract_zip(zf: zipfile.ZipFile, dest: Path) -> None:
    marker = dest / ".extracted"
    if marker.exists():
        return
    dest.mkdir(parents=True, exist_ok=True)
    base = dest.resolve()
    for info in zf.infolist():
        name = decode_zip_name(info)
        if info.is_dir() or is_junk(name):
            continue
        target = (dest / PurePosixPath(name)).resolve()
        if base not in target.parents:  # defence in depth; audit_zip already rejected '..'
            raise ValueError(f"escape attempt: {name[:40]}")
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, open(target, "wb") as dst:
            while block := src.read(1 << 20):
                dst.write(block)
    marker.write_text("ok\n")


def build_inventory(raw_root: Path, out_dir: Path, extract: bool = True) -> dict:
    rev_dir = Path(raw_root) / "강의평"
    work = Path(out_dir) / "work"
    summary: dict = {"zips": [], "folders": [], "rejected_zips": []}
    files: list[FileRec] = []

    for zp in sorted(rev_dir.glob("*.zip")):
        zsha = sha256_file(zp)
        label = f"zip:{nfc(zp.stem)}"
        with zipfile.ZipFile(zp) as zf:
            rep = audit_zip(zf)
            entry = {
                "name": nfc(zp.name),
                "sha256": zsha,
                "zip_bytes": zp.stat().st_size,
                "entries": rep.entries,
                "files": rep.files,
                "junk_entries": rep.junk,
                "uncompressed_bytes": rep.uncompressed,
                "ratio": rep.ratio,
                "max_entry_ratio": rep.max_entry_ratio,
                "ext_mix": rep.ext_mix,
                "safe": rep.safe,
                "issues": rep.issues[:10],
                "extracted_to": None,
            }
            if rep.safe and extract:
                dest = work / zsha
                _extract_zip(zf, dest)
                entry["extracted_to"] = f"work/{zsha}"
                for p in sorted(dest.rglob("*")):
                    if p.is_file() and p.name != ".extracted":
                        rel = nfc(p.relative_to(dest).as_posix())
                        files.append(FileRec(label, rel, str(p), sha256_file(p), p.stat().st_size))
            elif not rep.safe:
                summary["rejected_zips"].append(entry["name"])
        summary["zips"].append(entry)

    udir = rev_dir / UNNAMED_DIR
    if udir.is_dir():
        ext = Counter()
        n = 0
        for p in sorted(udir.rglob("*")):
            if p.is_file() and not is_junk(p.name):
                ext[p.suffix.lower() or "(none)"] += 1
                n += 1
                files.append(
                    FileRec(
                        f"dir:{UNNAMED_DIR}",
                        nfc(p.relative_to(udir).as_posix()),
                        str(p),
                        sha256_file(p),
                        p.stat().st_size,
                    )
                )
        summary["folders"].append({"name": UNNAMED_DIR, "files": n, "ext_mix": dict(ext)})

    sdir = rev_dir / SHARED_DIR
    if sdir.is_dir():  # extracted collection folders: only .txt pages; the content hash drops what zips already had
        n = 0
        for p in sorted(sdir.rglob("*.txt")):
            if p.is_file() and not is_junk(p.name) and "scraper" not in p.relative_to(sdir).parts:
                n += 1
                files.append(
                    FileRec(f"dir:{SHARED_DIR}", nfc(p.relative_to(sdir).as_posix()), str(p), sha256_file(p), p.stat().st_size)
                )
        summary["folders"].append({"name": SHARED_DIR, "files": n, "ext_mix": {".txt": n}})

    # duplicates (by content hash) among review candidates
    cand = [f for f in files if f.rel_path.endswith(".txt")]
    groups: dict[str, list[FileRec]] = defaultdict(list)
    for f in cand:
        groups[f.sha256].append(f)
    dup_groups = [g for g in groups.values() if len(g) > 1]
    cross = [g for g in dup_groups if len({x.container for x in g}) > 1]
    summary["totals"] = {
        "txt_files": len(cand),
        "unique_sha256": len(groups),
        "duplicate_groups": len(dup_groups),
        "duplicate_extra_files": sum(len(g) - 1 for g in dup_groups),
        "cross_container_duplicate_groups": len(cross),
        "zero_byte_files": sum(1 for f in cand if f.size == 0),
    }
    return {"summary": summary, "files": files}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-root", required=True)
    ap.add_argument("--out", default="private_data")
    a = ap.parse_args(argv)
    out = Path(a.out)
    inv = build_inventory(Path(a.raw_root), out)
    (out / "manifest").mkdir(parents=True, exist_ok=True)
    doc = {"summary": inv["summary"], "files": [asdict(f) | {"abs_path": None} for f in inv["files"]]}
    (out / "manifest" / "inventory.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    t = inv["summary"]["totals"]
    print(f"zips={len(inv['summary']['zips'])} rejected={len(inv['summary']['rejected_zips'])} totals={t}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
