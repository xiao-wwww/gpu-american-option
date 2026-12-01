#include "crr_auto.hpp"
#include "crr_workload.hpp"

#include <charconv>
#include <chrono>
#include <fstream>
#include <map>
#include <stdexcept>
#include <string_view>
#include <utility>

namespace crr {
namespace detail {
struct CalibrationTable {
    std::string device;
    std::map<std::pair<int,std::size_t>, std::string> cells;
    const char* error = nullptr;
};
}
namespace {
using detail::CalibrationTable;
using Clock = std::chrono::steady_clock;

class Timer {
    double* value_;
    Clock::time_point start_;
public:
    Timer(AutoTrace* trace, double AutoTrace::*field)
        : value_(trace ? &(trace->*field) : nullptr) {
        if (value_) start_ = Clock::now();
    }
    ~Timer() {
        if (value_) *value_ += std::chrono::duration<double,std::milli>(Clock::now() - start_).count();
    }
};

bool next_line(std::string_view& input, std::string_view& line) {
    if (input.empty()) return false;
    const auto pos = input.find('\n');
    line = input.substr(0,pos);
    input.remove_prefix(pos == input.npos ? input.size() : pos + 1);
    if (!line.empty() && line.back() == '\r') line.remove_suffix(1);
    return true;
}

template<class Int>
bool positive(std::string_view field, Int& value) {
    const auto end = field.data() + field.size();
    auto parsed = std::from_chars(field.data(),end,value);
    return parsed.ec == std::errc{} && parsed.ptr == end && value > 0;
}

const char* parse(std::string_view input, CalibrationTable& table, std::string_view& identity) {
    std::string_view row;
    if (!next_line(input,row)) return "invalid-calibration";
    if (row == "CRR_CALIBRATION_V1") return "stale-calibration";
    if (row != "CRR_CALIBRATION_V2" || !next_line(input,identity) ||
        !next_line(input,row) || row != "steps,batch,method") return "invalid-calibration";
    while (next_line(input,row)) {
        const auto first = row.find(',');
        const auto last = row.rfind(',');
        int steps;
        std::size_t count;
        if (first == row.npos || first == last || !positive(row.substr(0,first),steps) ||
            !positive(row.substr(first+1,last-first-1),count)) return "invalid-calibration";
        auto method = row.substr(last+1);
        if (method != "cpu-rolling" && method != "gpu-rolling" && method != "gpu-values256")
            return "invalid-calibration";
        if (!table.cells.emplace(std::make_pair(steps,count),method).second)
            return "invalid-calibration";
    }
    return table.cells.empty() ? "invalid-calibration" : nullptr;
}

CalibrationTable load(const std::string& path, AutoTrace* trace) {
    CalibrationTable table;
    std::string contents;
    {
        Timer timer(trace,&AutoTrace::read_ms);
        std::ifstream file(path,std::ios::binary);
        if (!file) {
            table.error = "missing-calibration";
            return table;
        }
        char block[4096];
        while (file.read(block,sizeof block) || file.gcount() != 0)
            contents.append(block, static_cast<std::size_t>(file.gcount()));
        if (!file.eof() || file.bad()) {
            table.error = "invalid-calibration";
            return table;
        }
    }
    std::string_view identity;
    {
        Timer timer(trace,&AutoTrace::parse_ms);
        table.error = parse(contents,table,identity);
    }
    if (!table.error) {
        Timer timer(trace,&AutoTrace::identity_ms);
        const auto& host = calibration_host_fingerprint();
        if (identity.substr(0,host.size()) != host) table.error = "stale-calibration";
        else if (identity.size() == host.size()) table.error = "invalid-calibration";
        else table.device = identity.substr(host.size());
    }
    return table;
}

struct Decision {
    const char* method;
    const char* reason;
};

bool in_domain(const std::vector<Option>& options, int steps, AutoTrace* trace) {
    Timer timer(trace,&AutoTrace::route_ms);
    if (steps <= 0) throw std::invalid_argument("steps must be positive");
    return !options.empty() && matches_workload(options);
}

Decision choose(const CalibrationTable& table, int steps, std::size_t batch, AutoTrace* trace) {
    const char* method;
    {
        Timer timer(trace,&AutoTrace::route_ms);
        if (table.error) return {"cpu-rolling", table.error};
        const auto it = table.cells.find({steps,batch});
        if (it == table.cells.end()) return {"cpu-rolling","unmeasured-shape"};
        if (it->second == "cpu-rolling") return {"cpu-rolling","calibrated-cpu"};
        method = it->second.c_str();
    }
    // CPU choices cannot enable GPU work. A device check is needed only at
    // the point a GPU recommendation could actually be dispatched.
    Timer timer(trace,&AutoTrace::identity_ms);
    const auto& device = calibration_device_identity();
    if (device == "none") return {"cpu-rolling","no-gpu"};
    if (table.device != device) return {"cpu-rolling","stale-calibration"};
    return {method,"calibrated"};
}

AutoResult execute(const std::vector<Option>& options, int steps, Decision choice, AutoTrace* trace) {
    Timer timer(trace,&AutoTrace::price_ms);
    AutoResult run{{}, choice.method, choice.reason};
#ifdef CRR_ENABLE_CUDA
    if (run.actual_method != "cpu-rolling") {
        auto method = run.actual_method == "gpu-rolling" ? GpuMethod::Rolling : GpuMethod::Values256;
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
constexpr Decision outside{"cpu-rolling","unsupported-portfolio"};
}

CalibrationContext::CalibrationContext(const std::string& path, AutoTrace* trace) : path_(path) {
    refresh(trace);
}

void CalibrationContext::refresh(AutoTrace* trace) {
    std::lock_guard<std::mutex> lock(refresh_mutex_);
    std::shared_ptr<const CalibrationTable> next = std::make_shared<CalibrationTable>(load(path_,trace));
    std::atomic_store(&table_, std::move(next));
}

AutoResult CalibrationContext::price(const std::vector<Option>& options, int steps, AutoTrace* trace) const {
    if (!in_domain(options,steps,trace)) return execute(options,steps,outside,trace);
    auto snapshot = std::atomic_load(&table_);
    return execute(options,steps,choose(*snapshot,steps,options.size(),trace),trace);
}

AutoResult price_auto(const std::vector<Option>& options, int steps,
                      const std::string& path, AutoTrace* trace) {
    if (!in_domain(options,steps,trace)) return execute(options,steps,outside,trace);
    auto table = load(path,trace);
    return execute(options,steps,choose(table,steps,options.size(),trace),trace);
}

AutoResult price_auto(const std::vector<Option>& options, int steps, const std::string& path) {
    return price_auto(options,steps,path,nullptr);
}
}
