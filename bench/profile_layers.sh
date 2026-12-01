#!/usr/bin/env bash
# Sample three rollback launches from the measured batch after one warm-up.
set -euo pipefail
binary=${1:?usage: bash bench/profile_layers.sh path/to/crr_bench output_dir}
records=${2:?supply an output directory}
ncu=${NCU:-ncu}
archive=.local/profiles/fusion-layers-$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$archive" "$records"
sha256sum "$binary" > "$records/binary.sha256"
"$ncu" --version > "$records/version.txt"
for width in 1024 512 32; do
    skip=$((1024 + 1024 - width))
    report="$archive/width-$width"
    (
        set -x
        "$ncu" --kernel-name-base function -k rollback --launch-skip "$skip" --launch-count 1 \
            --clock-control none --cache-control none --section ComputeWorkloadAnalysis \
            --section MemoryWorkloadAnalysis --section InstructionStats --section Occupancy \
            --section SchedulerStats --section WarpStateStats --section SourceCounters \
            --export "$report" "$binary" gpu-rolling 1024 1024 1 1
    ) > "$records/width-$width.log" 2>&1 || {
        cat "$records/width-$width.log"
        exit 1
    }
    if [[ ! -s $report.ncu-rep ]]; then
        cat "$records/width-$width.log"
        exit 1
    fi
    "$ncu" --import "$report.ncu-rep" --page details --csv > "$records/width-$width.csv"
    sha256sum "$report.ncu-rep" >> "$records/SHA256SUMS"
done
