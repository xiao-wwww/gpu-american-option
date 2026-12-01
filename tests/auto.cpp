#include "crr_auto.hpp"
#include "crr_workload.hpp"

#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
using namespace crr;
namespace fs = std::filesystem;

void require(bool ok, const std::string& description) {
    if (!ok) throw std::runtime_error(description);
}

// Isolate recipes from user calibrations and from other test processes.
struct Tables {
    fs::path dir;
    Tables() {
        const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
        for (int i = 0; ; ++i) {
            dir = fs::temp_directory_path() /
                  ("crr-auto-" + std::to_string(stamp) + "-" + std::to_string(i));
            if (fs::create_directory(dir)) break;
        }
    }
    ~Tables() {
        std::error_code ec;
        fs::remove_all(dir, ec);
    }
    std::string write(const char* name, const std::string& contents) const {
        const fs::path path = dir / name;
        std::ofstream out(path);
        out << contents;
        out.close();
        require(bool(out), "writing test calibration");
        return path.string();
    }
};

void check_prices(const AutoResult& result, const std::vector<Option>& inputs, int n,
                  const std::string& method, const std::string& reason) {
    const std::string context = "expected " + method + "/" + reason + ", got " +
                                result.actual_method + "/" + result.selection_reason;
    require(result.actual_method == method && result.selection_reason == reason, context);
    require(result.result.prices.size() == inputs.size(), "wrong auto batch length: " + context);
    for (std::size_t i = 0; i < inputs.size(); ++i) {
        const double expected = rolling(inputs[i], n);
        require(std::abs(result.result.prices[i] - expected) <= 1e-8,
                "auto price differs from CPU at index " + std::to_string(i));
    }
    std::cout << "steps=" << n << " batch=" << inputs.size() << " actual=" << method
              << " reason=" << reason << " fallback=" << result.result.fallback << '\n';
}

void check_rejects(const std::vector<Option>& inputs, int n, const std::string& path) {
    try {
        (void)price_auto(inputs, n, path);
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::runtime_error("auto accepted invalid contract or step count");
}
}

int main() try {
    const Tables tables;
    const std::string fingerprint = calibration_fingerprint();
    require(!fingerprint.empty(), "empty calibration fingerprint");
    const std::string version = "CRR_CALIBRATION_V2\n";
    const std::string columns = "steps,batch,method\n";
    const std::string header = version + fingerprint + "\n" + columns;
    const std::string rows = "31,3,cpu-rolling\n32,3,gpu-rolling\n33,3,gpu-values256\n";
    const auto current = tables.write("current.csv", header + rows);
    const std::vector<Option> inputs = {calibration_option(0), calibration_option(1), calibration_option(2)};
    auto check = [&](const std::vector<Option>& batch, int n, const std::string& path,
                     const std::string& method, const std::string& reason) {
        check_prices(price_auto(batch, n, path), batch, n, method, reason);
    };
    check(inputs, 31, current, "cpu-rolling", "calibrated-cpu");
    check(inputs, 31, (tables.dir / "missing.csv").string(), "cpu-rolling", "missing-calibration");
    check(inputs, 31, tables.write("older.csv", version + "changed-host:" + fingerprint + "\n" + columns + rows),
          "cpu-rolling", "stale-calibration");
    check(inputs, 31, tables.write("version.csv", "broken\n" + fingerprint + "\n" + columns + rows),
          "cpu-rolling", "invalid-calibration");
    check(inputs, 31, tables.write("malformed.csv", header + rows + "x,7,gpu-values256\n"),
          "cpu-rolling", "invalid-calibration");
    check(inputs, 31, tables.write("duplicate.csv", header + rows + "31,3,gpu-rolling\n"),
          "cpu-rolling", "invalid-calibration");
    check(inputs, 31, tables.write("unknown.csv", header + rows + "40,6,unknown\n"),
          "cpu-rolling", "invalid-calibration");
    check(inputs, 34, current, "cpu-rolling", "unmeasured-shape");
    check({inputs[0], inputs[1]}, 31, current, "cpu-rolling", "unmeasured-shape");

    for (int which = 0; which < 3; ++which) {
        auto mixed = inputs;
        if (which == 0) mixed[1].style = Style::European;
        if (which == 1) mixed[1].maturity = 0;
        if (which == 2) mixed[1].volatility = 0;
        check(mixed, 32, current, "cpu-rolling", "unsupported-portfolio");
    }
    // Perturb each part of the measured financial workload separately.
    for (int which = 0; which < 7; ++which) {
        auto altered = inputs;
        auto& o = altered[0];
        if (which == 0) o.spot += 0.01;
        if (which == 1) o.strike += 0.01;
        if (which == 2) o.rate += 0.001;
        if (which == 3) o.dividend += 0.001;
        if (which == 4) o.volatility += 0.01;
        if (which == 5) o.maturity += 0.01;
        if (which == 6) o.kind = Kind::Call;
        check(altered, 32, current, "cpu-rolling", "unsupported-portfolio");
    }
    check({inputs[1], inputs[0], inputs[2]}, 32, current, "cpu-rolling", "unsupported-portfolio");
    check(inputs,31,tables.write("v1.csv","CRR_CALIBRATION_V1\n"+fingerprint+"\n"+columns+rows),
          "cpu-rolling","stale-calibration");

    // The path overload observes replacements on the next call. A context
    // keeps its snapshot until refresh, including after a deletion.
    const auto changing = tables.write("changing.csv",header+rows);
    AutoTrace init;
    CalibrationContext context(changing,&init);
    require(init.price_ms == 0 && init.route_ms == 0, "unexpected work in initialization");
    auto context_check = [&](const std::string& reason) {
        AutoTrace trace;
        check_prices(context.price(inputs,31,&trace),inputs,31,"cpu-rolling",reason);
        require(trace.read_ms == 0 && trace.parse_ms == 0 && trace.identity_ms == 0,
                "reused CPU decision performed file or identity work");
    };
    context_check("calibrated-cpu");
    tables.write("changing.csv",header+"99,3,cpu-rolling\n");
    check(inputs,31,changing,"cpu-rolling","unmeasured-shape");
    context_check("calibrated-cpu");
    context.refresh();
    context_check("unmeasured-shape");
    fs::remove(changing);
    context.refresh();
    context_check("missing-calibration");
    tables.write("changing.csv",header+rows+"invalid\n");
    context.refresh();
    context_check("invalid-calibration");
    tables.write("changing.csv",header+rows);
    context.refresh();
    context_check("calibrated-cpu");
    require(price_auto({}, 1, current).result.prices.empty(), "empty batch returned a price");
    check_rejects({}, 0, current);
    auto bad = inputs;
    bad[1].spot = std::numeric_limits<double>::quiet_NaN();
    check_rejects(bad, 32, current);
    bad[1] = inputs[1];
    bad[1].rate = 100;
    check_rejects(bad, 33, current);

#ifdef CRR_ENABLE_CUDA
    check(inputs, 32, current, "gpu-rolling", "calibrated");
    const auto fused = price_auto(inputs, 33, current);
    check_prices(fused, inputs, 33, "gpu-values256", "calibrated");
    require(!fused.result.fallback && fused.result.fused_levels == 33, "fusion did not execute");
    // At the first N exceeding the real two-row shared capacity, request
    // fusion explicitly via the table and observe the actual device path.
    const int unsupported = static_cast<int>(fused.result.shared_limit_bytes / (2*sizeof(double)));
    require(unsupported > 33, "implausible shared memory limit");
    const auto big = tables.write("big.csv", header + std::to_string(unsupported) +
                                             ",1,gpu-values256\n");
    const std::vector<Option> single{inputs[0]};
    const auto fallback = price_auto(single, unsupported, big);
    check_prices(fallback, single, unsupported, "gpu-rolling", "device-fallback");
    require(fallback.result.fallback && fallback.result.fused_levels == 0,
            "missing rolling fallback evidence");
#else
    check(inputs, 32, current, "cpu-rolling", "no-gpu");
    check(inputs, 33, current, "cpu-rolling", "no-gpu");
#endif
    std::cout << "Auto pricing checks passed\n";
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
