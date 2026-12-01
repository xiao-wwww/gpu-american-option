#!/usr/bin/env bash
# Run from the repository root. NSYS may point to a private installation.
set -euo pipefail
if [[ $# != 1 ]]; then
    echo "usage: bash bench/profile.sh path/to/crr_bench" >&2
    exit 2
fi
binary=$1
nsys=${NSYS:-nsys}
stamp=$(date -u +%Y%m%dT%H%M%SZ)
capture=gpu-rolling-n1024-b64-$stamp
archive=.local/profiles/$capture
records=results/profile/$capture
mkdir -p "$archive" "$records"
exec > >(tee "$records/capture.log") 2>&1
set -x
git rev-parse HEAD
sha256sum "$binary"
"$nsys" --version
"$nsys" profile --sample=none --cpuctxsw=none --trace=cuda -o "$archive/report" \
    "$binary" gpu-rolling 1024 64 1 1
"$nsys" export --type=sqlite -o "$archive/report.sqlite" "$archive/report.nsys-rep"
sha256sum "$archive/report.nsys-rep" "$archive/report.sqlite" > "$records/SHA256SUMS"
cat "$records/SHA256SUMS"
python3 bench/profile_summary.py "$archive/report.sqlite" 1024 1 > "$records/kernels.csv"
cat "$records/kernels.csv"
