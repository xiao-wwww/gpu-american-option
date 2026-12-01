#include "crr_identity.hpp"

#include <fstream>
#include <cstring>
#include <sstream>
#ifdef __linux__
#include <sys/utsname.h>
#endif
#ifdef _MSC_VER
#include <intrin.h>
#endif
#ifdef CRR_ENABLE_CUDA
#include <cuda_runtime_api.h>
#ifdef __linux__
#include <dlfcn.h>
#endif
#endif

namespace crr {
namespace {
std::string host_identity() {
    std::ostringstream out;
#ifdef __linux__
    utsname system{};
    if (!uname(&system)) out << system.machine << '|' << system.release << '|';
    std::ifstream cpu("/proc/cpuinfo");
    std::string line;
    while (std::getline(cpu, line)) {
        if (line.rfind("model name", 0) == 0) {
            out << line.substr(line.find(':') + 1);
            break;
        }
    }
#elif defined(_MSC_VER) && (defined(_M_X64) || defined(_M_IX86))
    int words[4]{};
    __cpuid(words, static_cast<int>(0x80000000u));
    if (static_cast<unsigned>(words[0]) >= 0x80000004u) {
        char brand[49]{};
        for (int i = 0; i < 3; ++i) {
            __cpuid(words, static_cast<int>(0x80000002u+i));
            std::memcpy(brand + 16*i, words, 16);
        }
        out << brand;
    }
#endif
    return out.str();
}

#if defined(CRR_ENABLE_CUDA) && defined(__linux__)
std::string driver_release() {
    void* nvml = dlopen("libnvidia-ml.so.1", RTLD_LAZY);
    if (!nvml) return "unknown";
    auto init = reinterpret_cast<int(*)()>(dlsym(nvml, "nvmlInit_v2"));
    auto version = reinterpret_cast<int(*)(char*,unsigned)>(dlsym(nvml, "nvmlSystemGetDriverVersion"));
    auto shutdown = reinterpret_cast<int(*)()>(dlsym(nvml, "nvmlShutdown"));
    char release[96]{};
    std::string result = "unknown";
    if (init && version && shutdown && init() == 0) {
        if (version(release, sizeof(release)) == 0) result = release;
        shutdown();
    }
    dlclose(nvml);
    return result;
}
#endif
}

const std::string& calibration_host_fingerprint() {
    static const std::string prefix = std::string("crr-v2|engine=") + CRR_ENGINE_HASH +
        "|config=" + CRR_BUILD_CONFIG + "|host=" + host_identity() + "|gpu=";
    return prefix;
}

const std::string& calibration_device_identity() {
    static const std::string unavailable = "none";
#ifdef CRR_ENABLE_CUDA
    int device;
    if (cudaGetDevice(&device) != cudaSuccess) return unavailable;
    // CUDA ordinals map to devices for the life of a runtime process. The
    // calling thread can change its current device between any two calls.
    thread_local int cached_device = -1;
    thread_local std::string cached_identity;
    if (device == cached_device) return cached_identity;
    int runtime, driver;
    cudaDeviceProp p{};
    if (cudaGetDeviceProperties(&p, device) != cudaSuccess ||
        cudaRuntimeGetVersion(&runtime) != cudaSuccess || cudaDriverGetVersion(&driver) != cudaSuccess)
        return unavailable;
    std::ostringstream out;
    out << p.name << "|uuid=";
    const char hex[] = "0123456789abcdef";
    for (unsigned char byte : p.uuid.bytes) out << hex[byte >> 4] << hex[byte & 15];
    out << "|cc=" << p.major << '.' << p.minor << "|sm=" << p.multiProcessorCount
        << "|shared=" << p.sharedMemPerBlockOptin << "|vram=" << p.totalGlobalMem
        << "|runtime=" << runtime << "|driver_api=" << driver;
#ifdef __linux__
    static const std::string release = driver_release();
    out << "|driver=" << release;
#endif
    cached_identity = out.str();
    cached_device = device;
    return cached_identity;
#else
    return unavailable;
#endif
}

std::string calibration_fingerprint() {
    return calibration_host_fingerprint() + calibration_device_identity();
}
}
