#pragma once

#include "crr_gpu.hpp"
#include "crr_identity.hpp"

#include <memory>
#include <mutex>

namespace crr {
struct AutoResult {
    GpuResult result;
    std::string actual_method;
    std::string selection_reason;
};

// Diagnostic recordings accumulate on the supplied trace. Use one trace per
// operation / thread. Production calls do not query a clock.
struct AutoTrace {
    double read_ms = 0, parse_ms = 0, identity_ms = 0, route_ms = 0, price_ms = 0;
};

namespace detail { struct CalibrationTable; }

// An explicit snapshot: construct or refresh after publishing a replacement
// file by atomic rename. Concurrent price() calls can share one context.
// A refresh publishes either a complete new table or a conservative CPU
// state. Calls already in progress may finish with the preceding snapshot.
class CalibrationContext {
public:
    explicit CalibrationContext(const std::string& path, AutoTrace* trace = nullptr);
    void refresh(AutoTrace* trace = nullptr);
    AutoResult price(const std::vector<Option>& options, int steps, AutoTrace* trace = nullptr) const;
private:
    const std::string path_;
    std::mutex refresh_mutex_;
    std::shared_ptr<const detail::CalibrationTable> table_;
};

// Path-based calls see the file available at the start of that invocation.
AutoResult price_auto(const std::vector<Option>& options, int steps,
                      const std::string& calibration_path);
AutoResult price_auto(const std::vector<Option>& options, int steps,
                      const std::string& calibration_path, AutoTrace* trace);
}
