#include "crr_auto.hpp"

#include <algorithm>
#include <charconv>
#include <fstream>
#include <map>
#include <stdexcept>
#include <string_view>
#include <utility>

namespace crr {
namespace {
struct Decision {
    std::string method = "cpu-rolling";
    std::string reason;
};

bool line(std::istream& in, std::string& s) {
    if (!std::getline(in,s)) return false;
    if (!s.empty() && s.back() == '\r') s.pop_back();
    return true;
}

template<class Int>
bool positive(std::string_view field, Int& value) {
    auto end = field.data() + field.size();
    auto parsed = std::from_chars(field.data(),end,value);
    return parsed.ec == std::errc{} && parsed.ptr == end && value > 0;
}

Decision lookup(const std::string& path, int n, std::size_t batch) {
    std::ifstream input(path);
    if (!input) return {"cpu-rolling","missing-calibration"};
    std::string s, identity;
    if (!line(input,s) || s != "CRR_CALIBRATION_V1" || !line(input,identity) ||
        !line(input,s) || s != "steps,batch,method") return {"cpu-rolling","invalid-calibration"};
    const std::string current = calibration_fingerprint();
    if (identity != current) return {"cpu-rolling","stale-calibration"};

    std::map<std::pair<int,std::size_t>, std::string> table;
    while (line(input,s)) {
        auto a = s.find(',');
        if (a == std::string::npos) return {"cpu-rolling","invalid-calibration"};
        auto b = s.find(',',a+1);
        const std::string_view row(s);
        int steps;
        std::size_t count;
        if (b == std::string::npos || !positive(row.substr(0,a),steps) ||
            !positive(row.substr(a+1,b-a-1),count)) return {"cpu-rolling","invalid-calibration"};
        auto method = s.substr(b+1);
        if (method != "cpu-rolling" && method != "gpu-rolling" && method != "gpu-values256")
            return {"cpu-rolling","invalid-calibration"};
        if (!table.emplace(std::make_pair(steps,count),std::move(method)).second)
            return {"cpu-rolling","invalid-calibration"};
    }
    if (!input.eof() || table.empty()) return {"cpu-rolling","invalid-calibration"};
    const auto hit = table.find({n,batch});
    if (hit == table.end()) return {"cpu-rolling","unmeasured-shape"};
    if (hit->second != "cpu-rolling" && current.find("|gpu=none") != std::string::npos)
        return {"cpu-rolling","no-gpu"};
    return {hit->second,"calibrated"};
}
}

AutoResult price_auto(const std::vector<Option>& options, int steps,
                      const std::string& calibration_path) {
    if (steps <= 0) throw std::invalid_argument("steps must be positive");
    const auto eligible = [](const Option& o) {
        return o.style == Style::American && o.maturity > 0 && o.volatility > 0;
    };
    auto choice = !options.empty() && std::all_of(options.begin(),options.end(),eligible)
        ? lookup(calibration_path, steps, options.size())
        : Decision{"cpu-rolling","unsupported-portfolio"};
    AutoResult run{{}, choice.method, choice.reason};
#ifdef CRR_ENABLE_CUDA
    if (choice.method != "cpu-rolling") {
        auto method = choice.method == "gpu-rolling" ? GpuMethod::Rolling : GpuMethod::Values256;
        run.result = gpu(options,steps,method);
        if (run.result.fallback) {
            run.actual_method = "gpu-rolling";
            run.selection_reason = "device-fallback";
        }
        return run;
    }
#endif
    run.result.prices.reserve(options.size());
    for (const auto& o : options) {
        run.result.prices.push_back(rolling(o,steps));
        if (o.volatility > 0 && o.maturity > 0)
            run.result.workspace_bytes = sizeof(double) * (3 * static_cast<std::size_t>(steps) + 2);
    }
    return run;
}
}
