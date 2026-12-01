#pragma once

#include <string>

namespace crr {
// V2 separates the build/host prefix from the current thread's device. Only
// GPU recommendations require querying the device portion at dispatch.
const std::string& calibration_host_fingerprint();
const std::string& calibration_device_identity();
std::string calibration_fingerprint();
}
