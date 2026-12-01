#!/usr/bin/env bash
# Run from the repository root. NSYS may point to a private installation.
set -euo pipefail
if [[ $# -lt 1 || $# -gt 3 || ! ${2-64} =~ ^[1-9][0-9]*$ ]]; then
    echo "usage: bash bench/profile.sh path/to/crr_bench [positive_batch_size] [gpu_method]" >&2
    exit 2
fi
binary=$1
batch=${2-64}
method=${3-gpu-rolling}
case "$method" in
    gpu-rolling) fused=0 ;;
    gpu-tail128) fused=128 ;;
    gpu-tail256) fused=256 ;;
    gpu-values128|gpu-values256|gpu-stocks128|gpu-stocks256) fused=1024 ;;
    *) echo "unsupported method: $method" >&2; exit 2 ;;
esac
nsys=${NSYS:-nsys}
stamp=$(date -u +%Y%m%dT%H%M%SZ)
capture=$method-n1024-b$batch-$stamp
archive=.local/profiles/$capture
records=${PROFILE_RESULTS:-results/profile}/$capture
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
    "$binary" "$method" 1024 "$batch" 1 1
"$nsys" export --type=sqlite -o "$archive/report.sqlite" "$archive/report.nsys-rep"
sha256sum "$archive/report.nsys-rep" "$archive/report.sqlite" > "$records/SHA256SUMS"
cat "$records/SHA256SUMS"
python3 bench/profile_summary.py "$archive/report.sqlite" 1024 1 --fused-levels "$fused" > "$records/kernels.csv"
cat "$records/kernels.csv"
) > "$archive/capture.log" 2>&1
