#!/usr/bin/env bash
# Run from the repository root with bash.
export LC_ALL=C
date -u +'%Y-%m-%dT%H:%M:%SZ'
uname -sr
cat /etc/os-release
id -u
lscpu | grep -E '^(Architecture|CPU\(s\)|Model name):'
free -h
df -h --output=size,used,avail,pcent,target / .
for command in git g++ clang++ cmake nvcc nvidia-smi nsys ncu; do
    if command -v "$command"; then
        if [[ "$command" == nvidia-smi ]]; then
            nvidia-smi --query-gpu=name,memory.total,compute_cap,driver_version --format=csv
        else
            "$command" --version | head -n 2
        fi
    else
        echo "$command missing on PATH"
    fi
done
echo "Nonstandard tools in /usr /opt and current user home (user paths abbreviated)"
find /usr /opt "$HOME" -xdev \( -name nvcc -o -name cmake -o -name nsys -o -name ncu \) -type f -executable 2>/dev/null | sed "s|$HOME|~|g"
if command -v g++ >/dev/null; then
    set -ex
    mkdir -p build/smoke
    g++ -std=c++17 -O2 results/environment/cpu_smoke.cpp -o build/smoke/cpu_smoke
    build/smoke/cpu_smoke
fi
