// Link-time test doubles exercise the production selector without a CUDA
// runtime. Pricing dispatch is counted, not used as hardware evidence.
#include "crr_auto.hpp"
#include "crr_workload.hpp"

#include <atomic>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <thread>

namespace {
thread_local std::string current_device = "simulated-A";
std::atomic<int> identity_queries{0}, gpu_dispatches{0};

void require(bool value, const char* message) {
    if (!value) throw std::runtime_error(message);
}

struct Fixture {
    std::filesystem::path dir;
    Fixture() {
        auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
        for (unsigned k = 0;; ++k) {
            dir = std::filesystem::temp_directory_path() /
                  ("crr-selector-device-"+std::to_string(stamp)+"-"+std::to_string(k));
            if (std::filesystem::create_directory(dir)) return;
        }
    }
    ~Fixture() {
        std::error_code ec;
        std::filesystem::remove_all(dir,ec);
    }
    std::string path() const { return (dir/"fixture.csv").string(); }
    void write(const std::string& device) const {
        std::ofstream out(path());
        out << "CRR_CALIBRATION_V2\n" << crr::calibration_host_fingerprint() << device
            << "\nsteps,batch,method\n31,1,cpu-rolling\n32,1,gpu-values256\n";
        out.close();
        require(bool(out),"writing fixture");
    }
};
}

namespace crr {
const std::string& calibration_host_fingerprint() {
    static const std::string host = "test-host|gpu=";
    return host;
}
const std::string& calibration_device_identity() {
    ++identity_queries;
    return current_device;
}

GpuResult gpu(const std::vector<Option>& opts, int steps, GpuMethod, GpuClockTrace*) {
    ++gpu_dispatches;
    GpuResult result;
    for (const auto& o : opts) result.prices.push_back(rolling(o,steps));
    return result;
}
}

int main() try {
    Fixture fixture;
    fixture.write("simulated-A");
    crr::CalibrationContext context(fixture.path());
    const std::vector<crr::Option> batch{crr::calibration_option(0)};
    require(context.price(batch,31).selection_reason == "calibrated-cpu", "CPU recommendation");
    require(context.price(batch,33).selection_reason == "unmeasured-shape", "unmeasured shape");
    require(crr::price_auto(batch,32,(fixture.dir/"absent.csv").string()).selection_reason ==
            "missing-calibration","missing calibration");
    require(identity_queries == 0 && gpu_dispatches == 0, "unnecessary device access");
    require(context.price(batch,32).actual_method == "gpu-values256", "first device did not match");
    current_device = "simulated-B";
    require(context.price(batch,32).selection_reason == "stale-calibration", "device switch went unnoticed");
    require(gpu_dispatches == 1, "dispatched on a different device");

    // One shared snapshot, two thread-local current devices.
    std::atomic<bool> worker_ok{false};
    std::thread other([&] {
        current_device = "simulated-A";
        worker_ok = context.price(batch,32).actual_method == "gpu-values256";
    });
    const bool retained = context.price(batch,32).actual_method == "cpu-rolling";
    other.join();
    require(worker_ok && retained && gpu_dispatches == 2, "cross-thread device contamination");
    fixture.write("simulated-B");
    require(context.price(batch,32).selection_reason == "stale-calibration", "snapshot changed before refresh");
    context.refresh();
    require(context.price(batch,32).selection_reason == "calibrated", "refresh did not bind new table");

    // Readers during a refresh see one complete table. They never read the
    // file, which is changed only by this single writer before each refresh.
    std::atomic<bool> start{false}, valid{true};
    std::thread reader([&] {
        current_device = "simulated-B";
        while (!start.load()) std::this_thread::yield();
        for (int i = 0; i < 100; ++i) {
            auto run = context.price(batch,32);
            if (run.selection_reason != "calibrated" && run.selection_reason != "stale-calibration")
                valid = false;
        }
    });
    start = true;
    for (int i = 0; i < 8; ++i) {
        fixture.write(i % 2 ? "simulated-B" : "simulated-A");
        context.refresh();
    }
    reader.join();
    require(valid, "reader observed a partially refreshed table");
    std::cout << "Simulated device switching, shared snapshots and concurrent refresh passed\n";
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
