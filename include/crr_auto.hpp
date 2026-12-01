#pragma once

#include "crr_gpu.hpp"
#include "crr_identity.hpp"

namespace crr {
struct AutoResult {
    GpuResult result;
    std::string actual_method;
    std::string selection_reason;
};

AutoResult price_auto(const std::vector<Option>& options, int steps,
                      const std::string& calibration_path);
}
