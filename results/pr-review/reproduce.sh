#!/usr/bin/env bash
# Run from the delivery checkout on the original WSL Ubuntu-22.04 machine.
set -euo pipefail
repo=$(git rev-parse --show-toplevel)
revision=${1:-647e4aad4b8ab1d4604015d4b7ef495357c69b58}
revision=$(git -C "$repo" rev-parse --verify "$revision^{commit}")
root=$(mktemp -d /var/tmp/crr-pr-review-XXXXXXXX)
printf 'Local validation directory: %s\n' "$root"
test "$(findmnt -T "$root" -n -o FSTYPE)" = ext4
mkdir "$root/source" "$root/evidence"
git -C "$repo" archive "$revision" | tar -x -C "$root/source"
cd "$root/source"
export PATH="$repo/.local/toolchain/cmake/bin:$repo/.local/toolchain/cuda/bin:$PATH"
export LC_ALL=C
logs="$root/evidence"
table=results/auto-20261202/admission/calibration.csv
{
    echo "source_commit=$revision"
    echo "start_utc=$(date -u -Iseconds)"
    echo "validation_root=$root"
    echo "WSL_DISTRO_NAME=${WSL_DISTRO_NAME:-unknown}"
    findmnt -n -o TARGET,SOURCE,FSTYPE -T "$root"
    uname -r
    c++ --version
    cmake --version
    nvcc --version
    python3 --version
    nvidia-smi --query-gpu=name,driver_version,compute_cap --format=csv
    sha256sum "$table"
} > "$logs/environment.txt" 2>&1

for kind in cpu cuda; do
    echo "Running $kind build, CTest, Demo and numerical checks"
    build="$root/build-$kind"
    options=(-DCRR_ENABLE_CUDA=OFF)
    demo_options=()
    methods=(cpu-rolling auto auto-reuse)
    if [[ $kind == cuda ]]; then
        options=(-DCRR_ENABLE_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=120 -DCMAKE_CUDA_FLAGS=-lineinfo)
        demo_options=(--gpu --calibration "$table")
        methods=(cpu-rolling gpu-rolling gpu-values256 auto auto-reuse)
    fi
    {
        set -x
        cmake -S . -B "$build" -DCMAKE_BUILD_TYPE=Release "${options[@]}"
        cmake --build "$build" --parallel 4
        ctest --test-dir "$build" --output-on-failure
        set +x
    } > "$logs/build-$kind.txt" 2>&1
    "$build/crr_bench" --fingerprint > "$logs/fingerprint-$kind.txt"
    if [[ $kind == cuda ]]; then
        test "$(cat "$logs/fingerprint-$kind.txt")" = "$(sed -n '2p' "$table")"
    fi
    {
        set -x
        python3 demo/run.py "$build" "${demo_options[@]}"
        set +x
    } > "$logs/demo-$kind.txt" 2>&1
    # Separate processes provide one numeric-check CSV row per requested method.
    # These calls use the Demo portfolio. They are not the Demo's timing samples.
    for method in "${methods[@]}"; do
        args=("$method" 512 256 1 1)
        if [[ $kind == cuda && $method == auto* ]]; then args+=("$table"); fi
        "$build/crr_bench" "${args[@]}" > "$logs/check-$kind-$method.csv"
    done
done
echo "end_utc=$(date -u -Iseconds)" >> "$logs/environment.txt"
printf 'Validation complete. Logs: %s\n' "$logs"
