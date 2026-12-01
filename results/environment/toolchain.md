# 2026-12-01 本机工具链

PowerShell 的沙箱内实测 `wsl.exe --list --verbose` 和 `wsl.exe -d Ubuntu-22.04 -- uname -sr` 均退出 1，错误标识分别为 `Wsl/EnumerateDistros/Service/E_ACCESSDENIED` 和 `Wsl/Service/E_ACCESSDENIED`。经授权从沙箱外访问后，Ubuntu 22.04.5 LTS 成功启动。初始工具版本、CPU 编译实测及 WSL 可用资源见 [WSL 输出](wsl.txt) 和 [Windows 输出](windows.txt)。

首次检查时，Ubuntu 的 PATH 以及 /usr、/opt 和用户主目录中均未找到可执行的 cmake、nvcc、nsys 或 ncu。Windows 的 PATH 与 Program Files 的可读目录中也未发现这四个工具。正式 CUDA 编译在 WSL 内使用仓库忽略的 `.local/toolchain/`。所有组件为 Linux x86_64，归档均用发布清单的 SHA256 复核。CUDA 工具包与运行库来自 [NVIDIA 12.9.1 清单](https://developer.download.nvidia.cn/compute/cuda/redist/redistrib_12.9.1.json)，CMake 使用 [PyPI 3.31.6 清单](https://pypi.org/pypi/cmake/3.31.6/json) 所列 wheel，经清华 PyPI 镜像下载。

| 文件 | SHA256 |
| --- | --- |
| cuda_nvcc-linux-x86_64-12.9.86-archive.tar.xz | `7a1a5b652e5ef85c82b721d10672fc9a2dbaab44e9bd3c65a69517bf53998c35` |
| cuda_cudart-linux-x86_64-12.9.79-archive.tar.xz | `1f6ad42d4f530b24bfa35894ccf6b7209d2354f59101fd62ec4a6192a184ce99` |
| cuda_cccl-linux-x86_64-12.9.27-archive.tar.xz | `8b1a5095669e94f2f9afd7715533314d418179e9452be61e2fde4c82a3e542aa` |
| cuda_cupti-linux-x86_64-12.9.79-archive.tar.xz | `f779a24e8f0177b4ce45cbf118cb470139fb5107858df96689d0a0aa01f0fba1` |
| cmake-3.31.6-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl | `1c8b05df0602365da91ee6a3336fe57525b137706c4ab5675498f662ae1dbcec` |

从清单选择对应组件的 `linux-x86_64.relative_path`，以 `https://developer.download.nvidia.cn/compute/cuda/redist/` 为基础 URL 下载。重建时将上述 CUDA 归档分别用 `tar --strip-components=1` 展开至同一目录 `.local/toolchain/cuda/`。其中运行库位于 `lib/`，可在该目录的同级创建 `lib64 -> lib` 符号链接。将 wheel 的 `cmake/data/` 展开到 `.local/toolchain/cmake/`，为其 `bin/` 下的程序设置可执行权限。

从仓库根目录执行 `bash results/environment/check_cuda.sh` 可编译并在 GPU 执行最小双精度 kernel，回读值及命令见 [CUDA 实测](cuda.txt)。
