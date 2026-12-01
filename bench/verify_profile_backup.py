"""Read each recorded capture and compare its bytes with the delivery manifest."""
import argparse
import csv
import hashlib
from pathlib import Path


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    repo = Path(__file__).resolve().parents[1]
    local = (repo/".local/profiles").resolve()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", type=Path, help="approved copy containing the capture subdirectories")
    args = parser.parse_args()
    root = args.backup.resolve() if args.backup else local
    if args.backup and (root == local or local in root.parents):
        parser.error("backup path points inside the source capture directory")
    with (repo/"results/delivery/profile-inventory.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    matched, size = 0, 0
    for record in rows:
        relative = Path(record["path"]).relative_to(".local/profiles")
        path = (root/relative).resolve()
        if root not in path.parents:
            raise ValueError(f"file outside evidence directory: {relative}")
        try:
            if args.backup and (local/relative).exists() and path.samefile(local/relative):
                state = "SAME_SOURCE_FILE"
            elif path.stat().st_size != int(record["bytes"]) or sha256(path) != record["sha256"]:
                state = "MISMATCH"
            else:
                state = "MATCH"
                matched += 1
                size += int(record["bytes"])
        except OSError as error:
            state = type(error).__name__
        print(state, relative.as_posix())
    print(f"matched={matched}/{len(rows)} verified_bytes={size}")
    print("backup_copy=read_back; verify independent storage separately" if args.backup and matched == len(rows)
          else "backup_copy=unverified")
    return 0 if rows and matched == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
