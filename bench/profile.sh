#!/usr/bin/env bash
# Run from the repository root. NSYS may point to a private installation.
set -euo pipefail
if [[ $# -lt 1 || $# -gt 2 || ! ${2-64} =~ ^[1-9][0-9]*$ ]]; then
    echo "usage: bash bench/profile.sh path/to/crr_bench [positive_batch_size]" >&2
    exit 2
fi
binary=$1
batch=${2-64}
nsys=${NSYS:-nsys}
stamp=$(date -u +%Y%m%dT%H%M%SZ)
capture=gpu-rolling-n1024-b$batch-$stamp
archive=.local/profiles/$capture
records=results/profile/$capture
mkdir -p "$archive" "$records"
# Keep the byte-for-byte transcript in the local archive. Publish a copy with
# terminal progress and account-specific paths removed.
publish_log() {
    tr '\r' '\n' < "$archive/capture.log" |
        sed -E '/^\[/d; s|/mnt/[a-z]/Users/[^/]+/Documents/[^/]+/||g; s|/tmp/nsys-[^/]+/|/tmp/<nsys-session>/|g; s/[[:blank:]]+$//' |
        tee "$records/capture.log"
}
trap publish_log EXIT
(
set -x
git rev-parse HEAD
sha256sum "$binary"
"$nsys" --version
"$nsys" profile --sample=none --cpuctxsw=none --trace=cuda -o "$archive/report" \
    "$binary" gpu-rolling 1024 "$batch" 1 1
"$nsys" export --type=sqlite -o "$archive/report.sqlite" "$archive/report.nsys-rep"
sha256sum "$archive/report.nsys-rep" "$archive/report.sqlite" > "$records/SHA256SUMS"
cat "$records/SHA256SUMS"
python3 bench/profile_summary.py "$archive/report.sqlite" 1024 1 > "$records/kernels.csv"
cat "$records/kernels.csv"
) > "$archive/capture.log" 2>&1
