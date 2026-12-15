#include "sleep_internal.hpp"

#include <dlfcn.h>
#include <openssl/sha.h>
#include <sys/utsname.h>

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <set>
#include <sstream>

namespace anpm::sleep_detail {

namespace {

constexpr uint32_t kKernelRepeats = 64;

const std::array<std::pair<BigRat, BigRat>, 4> &cycle_probes() {
    static const std::array<std::pair<BigRat, BigRat>, 4> kProbes = {{
        {BigRat(0), BigRat(0)},
        {BigRat(207), BigRat(100)},
        {BigRat(45, 2), BigRat(1, 3)},
        {BigRat(int64_t{1} << 62), BigRat(199)},
    }};
    return kProbes;
}

fs::path find_so_path(const void *symbol) {
    Dl_info info{};
    if (::dladdr(symbol, &info) != 0 && info.dli_fname && *info.dli_fname) {
        return resolve_path(fs::path(info.dli_fname));
    }
    return {};
}

std::string cpu_model_name(const std::string &fallback) {
    std::ifstream in("/proc/cpuinfo");
    std::string line;
    while (std::getline(in, line)) {
        if (line.rfind("model name", 0) == 0) {
            auto colon = line.find(':');
            if (colon != std::string::npos) {
                std::string val = line.substr(colon + 1);
                size_t i = 0;
                while (i < val.size() && std::isspace(static_cast<unsigned char>(val[i]))) ++i;
                while (!val.empty() && std::isspace(static_cast<unsigned char>(val.back())))
                    val.pop_back();
                if (i < val.size()) return val.substr(i);
            }
        }
    }
    return fallback;
}

struct EvalOutcome {
    bool range_deferred = false;
    json rows;
    bool operator==(const EvalOutcome &o) const {
        if (range_deferred != o.range_deferred) return false;
        if (range_deferred) return true;
        return rows == o.rows;
    }
};

json profile_image(const DirectImageCpp &image, const std::vector<RootRec> &roots,
                   const fs::path &store_path, const CheckFn &check) {
    size_t traces = 0;
    std::vector<double> kernel;
    const auto &probes = cycle_probes();
    const std::map<std::string, std::vector<LinkRec>> no_links;

    for (const auto &root : roots) {
        if (check) check();
        auto row = image.lookup_execution_id(root.key);
        json reference = root.record.executable_fields();
        if (!row || row->value("numeric_qualified", false) != root.record.numeric_qualified)
            throw CandidateMismatchError("Qualification differs for " + root.key_hex);
        bool graph_eq = false;
        if (reference.contains("graph") && row->contains("graph")) {
            graph_eq = (reference["graph"] == (*row)["graph"]);
        } else if (!reference.contains("graph") && !row->contains("graph")) {
            graph_eq = true;
        }
        if (!graph_eq || reference["program"] != (*row)["program"])
            throw CandidateMismatchError(
                "Logical nodes, result or ordered operands differ for " + root.key_hex);
        if (root.pattern.empty()) continue;

        bool is_price = (root.contract.at("domain") == "purchase_adjustment");
        for (size_t i = 0; i < probes.size(); ++i) {
            const auto &[base, percent] = probes[i];
            json binding = {
                {"base", base.to_string()},
                {is_price ? "parameter" : "rate", percent.to_string()},
                {"unit", is_price ? "USD" : "litres"},
            };
            json direct_parts = json::array({
                json{{"bindings", binding}, {"contract", root.contract}},
            });
            json arena_parts = json::array({
                json{{"bindings", binding}, {"contract", root.contract}, {"graph", reference["graph"]}},
            });

            EvalOutcome direct_out;
            try {
                direct_out.rows = image.run_direct(store_path, direct_parts, no_links).rows;
            } catch (const NativeRangeSleepError &) {
                direct_out.range_deferred = true;
            }

            EvalOutcome native_out;
            try {
                native_out.rows = run_native_arena_parts(arena_parts, {});
            } catch (const NativeRangeSleepError &) {
                native_out.range_deferred = true;
            }

            if (!(direct_out == native_out))
                throw CandidateMismatchError(
                    "Native result, trace or range deferral differs for " + root.key_hex);
            ++traces;
            if (i == 1) {
                uint64_t ns = image.clock_direct(store_path, direct_parts, no_links, kKernelRepeats);
                kernel.push_back(static_cast<double>(ns) / static_cast<double>(kKernelRepeats));
            }
        }
    }

    Digest zero_key{};
    bool has_zero_root = std::any_of(roots.begin(), roots.end(),
                                     [&](const RootRec &r) { return r.key == zero_key; });
    if (!has_zero_root && image.lookup_execution_id(zero_key).has_value())
        throw CandidateMismatchError("Unknown contract unexpectedly resolved");

    return {
        {"roots_verified", roots.size()},
        {"numeric_probes", traces},
        {"median_root_kernel_ns", kernel.empty() ? json(nullptr) : json(median_cpp(kernel))},
        {"kernel_repetitions", kKernelRepeats},
    };
}

std::vector<double> parse_positive_samples(const json &arr) {
    if (!arr.is_array() || arr.empty())
        throw std::invalid_argument("Missing or invalid public request latency samples");
    std::vector<double> vals;
    vals.reserve(arr.size());
    for (const auto &v : arr) {
        if (!is_strict_number(v))
            throw std::invalid_argument("Missing or invalid public request latency samples");
        double d = v.get<double>();
        if (!std::isfinite(d) || d <= 0.0)
            throw std::invalid_argument("Missing or invalid public request latency samples");
        vals.push_back(d);
    }
    return vals;
}

bool approx_equal(double a, double b) {
    return a == b || std::abs(a - b) <= 1e-12 * std::max({1.0, std::abs(a), std::abs(b)});
}

json ranked_primary(const json &report, const std::map<std::string, json> &measured,
                    const json &baseline, const std::string &incumbent_mode) {
    const auto &summary = report.at("summary");
    double limit = summary.at("p95_limit_us").get<double>();
    std::string baseline_id = "direct:" + baseline.at("layout").get<std::string>();

    fs::path arena_so = arena_library_path_cpp();
    Bytes lib_bytes = read_entire_file(arena_so);
    std::string lib_sha = to_hex(sha256_bytes(lib_bytes.data(), lib_bytes.size()));

    if (report.value("selection_policy", "") != kSelectionPolicy ||
        report.value("baseline_arena_sha256", "") != baseline.at("arena_sha256").get<std::string>() ||
        report.value("baseline_layout", "") != baseline.at("layout").get<std::string>() ||
        report.value("baseline_serving_mode", "") != incumbent_mode ||
        report.at("native_library_sha256").get<std::string>() != lib_sha) {
        throw std::invalid_argument(
            "Primary evaluation does not match this policy, serving baseline or native library");
    }

    const auto &protocol = report.at("protocol");
    fs::path ref = reference_dir_cpp();
    Bytes wl_bytes = read_entire_file(ref / "workload.json");
    Bytes sealed_bytes = read_entire_file(ref / "sealed.json");
    if (summary.at("baseline_id").get<std::string>() != baseline_id ||
        protocol.at("workload_sha256").get<std::string>() !=
            to_hex(sha256_bytes(wl_bytes.data(), wl_bytes.size())) ||
        protocol.at("holdout_sha256").get<std::string>() !=
            to_hex(sha256_bytes(sealed_bytes.data(), sealed_bytes.size()))) {
        throw std::invalid_argument("Primary evaluation differs from the frozen workload or baseline");
    }

    json rows = json::array();
    std::set<std::string> row_hashes;
    for (const auto &r : report.at("candidates")) {
        if (r.is_object() && r.value("arm", "") == "direct") {
            rows.push_back(r);
            row_hashes.insert(r.at("arena_sha256").get<std::string>());
        }
    }
    json heldout = json::parse(sealed_bytes.begin(), sealed_bytes.end());
    size_t checked_roots = baseline.at("numeric_probes").get<size_t>() / cycle_probes().size();
    size_t expected_checks = checked_roots * heldout.at("numeric_inputs").size() +
                             heldout.at("public_pairs").size() + 6;
    std::set<std::string> measured_keys;
    for (const auto &[k, _] : measured) {
        (void)_;
        measured_keys.insert(k);
    }
    if (rows.size() != measured.size() || row_hashes != measured_keys)
        throw std::invalid_argument("Independent ranking does not cover the current packed layouts");

    const auto &by_cand = report.at("checks").at("by_candidate");
    const auto &pub_setup = report.at("checks").at("public_setup");
    const auto &pub_us = report.at("measurements").at("public_us");
    size_t blocks = protocol.at("blocks").get<size_t>();

    for (const auto &row : rows) {
        const std::string sha = row.at("arena_sha256").get<std::string>();
        const std::string rid = row.at("id").get<std::string>();
        const auto &actual = measured.at(sha);
        json trials = by_cand.contains(rid) ? by_cand[rid] : json::array();
        json setup = pub_setup.contains(rid) ? pub_setup[rid] : json::object();
        bool preflight = (setup.contains("logical_roots") &&
                          is_strict_int(setup["logical_roots"]) &&
                          setup["logical_roots"].get<size_t>() == baseline.at("roots_verified").get<size_t>() &&
                          setup.value("public_workloads", 0) > 0);
        bool sealed = trials.is_array() && !trials.empty();
        if (sealed) {
            for (const auto &t : trials) {
                if (!t.is_object() || !t.contains("passed") || !t["passed"].is_boolean() ||
                    !t["passed"].get<bool>()) {
                    sealed = false;
                    break;
                }
            }
        }
        if (rid != "direct:" + actual.at("layout").get<std::string>() ||
            row.at("layout") != actual.at("layout") ||
            row.at("packed_bytes") != actual.at("image_bytes") ||
            row.at("preflight_passed") != preflight ||
            row.at("sealed_passed") != sealed ||
            (sealed && !actual.value("equivalent", false))) {
            throw std::invalid_argument(
                "Independent graph size or correctness results disagree with the packed layout");
        }
        if (sealed && trials.size() != expected_checks)
            throw std::invalid_argument("Incomplete sealed behavior panel for " + rid);
        if (preflight &&
            row.at("packed_bytes").get<int64_t>() < baseline.at("image_bytes").get<int64_t>() &&
            row.at("public_p95_us").get<double>() <= limit && trials.empty()) {
            throw std::invalid_argument(
                "Missing sealed checks for a size- and latency-qualified layout");
        }
        json samples_j = pub_us.contains(rid) ? pub_us[rid] : json::array();
        if (preflight) {
            auto samples = parse_positive_samples(samples_j);
            if (samples.size() != blocks ||
                !approx_equal(p95_cpp(samples), row.at("public_p95_us").get<double>())) {
                throw std::invalid_argument(
                    "Primary public latency differs from the underlying request timings");
            }
        }
    }

    auto cal = parse_positive_samples(protocol.at("calibration_us"));
    (void)p95_cpp(cal);
    double cal_min = *std::min_element(cal.begin(), cal.end());
    double cal_max = *std::max_element(cal.begin(), cal.end());
    double tolerance = std::max(0.05, 2.0 * (cal_max - cal_min) / median_cpp(cal));
    auto base_samples = parse_positive_samples(pub_us.at(baseline_id));
    if (!approx_equal(tolerance, protocol.at("tolerance").get<double>()) ||
        !approx_equal(limit, p95_cpp(base_samples) * (1.0 + tolerance))) {
        throw std::invalid_argument("Primary latency limit exceeds its measured baseline tolerance");
    }

    json ranked = ranked_challengers_cpp(rows, baseline_id, limit);
    json ranked_ids = json::array();
    for (const auto &r : ranked) ranked_ids.push_back(r.at("id"));
    std::string expected_winner = ranked.empty() ? baseline_id : ranked[0].at("id").get<std::string>();
    if (summary.at("ranked") != ranked_ids || summary.at("winner").get<std::string>() != expected_winner)
        throw std::invalid_argument("Primary selection does not follow the packed-size ranking");
    return ranked;
}

void verify_attempt(const json &attempt, const json &row, const json &report,
                    const json &baseline, const std::string &incumbent_mode) {
    const auto &profiles = attempt.at("profiles");
    if (attempt.at("selected_shadow") != row.at("id") ||
        attempt.at("selected_arena_sha256") != row.at("arena_sha256") ||
        attempt.at("baseline_serving_mode").get<std::string>() != incumbent_mode ||
        !tracked_deployment_cpp(profiles)) {
        throw std::invalid_argument(
            "Deployment attempt has the wrong graph, baseline or foreground measurements");
    }
    std::map<std::string, double> pub_lat;
    const std::array<std::pair<std::string, std::string>, 3> specs = {{
        {"baseline", incumbent_mode},
        {"candidate", "leased"},
        {"switch", "switch"},
    }};
    for (const auto &[mode, expected] : specs) {
        const auto &workers = profiles.at(mode);
        std::string digest = (mode == "baseline")
                                 ? baseline.at("arena_sha256").get<std::string>()
                                 : row.at("arena_sha256").get<std::string>();
        json expected_hash = (expected == "growing") ? json(nullptr) : json(digest);
        std::vector<double> timed;
        int traced_count = 0;
        for (const auto &w : workers) {
            auto samples = parse_positive_samples(w.at("public_us"));
            if (w.at("arena_sha256") != expected_hash ||
                w.at("mode").get<std::string>() != expected ||
                !is_strict_int(w.at("teacher_positions")) ||
                w.at("teacher_positions").get<int64_t>() != 0 ||
                !is_strict_number(w.at("public_p95_us")) ||
                !approx_equal(w.at("public_p95_us").get<double>(), p95_cpp(samples))) {
                throw std::invalid_argument(
                    "A public inference profile disagrees with its serving mode, teacher or raw timings");
            }
            if (mode != "switch") {
                if (!w.contains("traced") || !w["traced"].is_boolean())
                    throw std::invalid_argument("Missing untraced public inference profiles");
                if (w["traced"].get<bool>()) ++traced_count;
                else timed.push_back(w["public_p95_us"].get<double>());
            }
        }
        if (mode != "switch") {
            if (timed.size() != 3 || traced_count != 1)
                throw std::invalid_argument("Missing untraced public inference profiles");
            double med = median_cpp(timed);
            pub_lat[mode] = med;
            if (!approx_equal(attempt.at("measured").at(mode).at("public_p95_us").get<double>(), med))
                throw std::invalid_argument("Deployment latency disagrees with raw timed workers");
        }
    }
    const auto &control = profiles.at("baseline")[0].at("cases");
    bool behaviors = control.is_object() && control.size() == 2 &&
                     control.contains("pair") && control.contains("equality") &&
                     control == profiles.at("candidate")[0].at("cases") &&
                     control == profiles.at("switch")[0].at("cases");
    double limit = std::min(report.at("summary").at("p95_limit_us").get<double>(),
                            pub_lat["baseline"] * (1.0 + report.at("protocol").at("tolerance").get<double>()));
    std::map<std::string, bool> gates = {
        {"behavior", behaviors},
        {"source_stable", true},
        {"packed_size", row.at("packed_bytes").get<int64_t>() < baseline.at("image_bytes").get<int64_t>()},
        {"tail_latency", pub_lat["candidate"] <= limit},
    };
    bool all_ok = true;
    for (const auto &[k, v] : gates) {
        all_ok = all_ok && v;
        if (!attempt.at("gates").contains(k) || !attempt.at("gates")[k].is_boolean() ||
            attempt.at("gates")[k].get<bool>() != v) {
            throw std::invalid_argument(
                "Deployment decision disagrees with measured behavior, packed bytes or public latency");
        }
    }
    if (!approx_equal(attempt.at("p95_limit_us").get<double>(), limit) ||
        !attempt.at("eligible").is_boolean() || attempt.at("eligible").get<bool>() != all_ok) {
        throw std::invalid_argument(
            "Deployment decision disagrees with measured behavior, packed bytes or public latency");
    }
}

std::pair<std::optional<json>, std::string> evaluate_qualification(
    const fs::path &folder, const std::string &source,
    const std::map<std::string, json> &measured, const json &baseline,
    const std::string &incumbent_mode, const json &previous,
    const std::string &runtime, const CheckFn &check, json &evidence) {
    fs::path decision_path = folder / "decision.json";
    std::error_code ec;
    if (!fs::exists(decision_path, ec)) {
        return {std::nullopt,
                "This learned state and incumbent need an independent packed-size and public latency qualification."};
    }
    Bytes data = read_entire_file(decision_path);
    json decision = json::parse(data.begin(), data.end());
    if (!decision.is_object() || decision.value("selection_policy", "") != kSelectionPolicy) {
        return {std::nullopt,
                "This is a historical decision. A fresh qualification under the packed graph policy is required."};
    }
    if (!decision.contains("fixture") || !decision["fixture"].is_boolean() ||
        decision["fixture"].get<bool>() != false ||
        decision.value("source", "") != source ||
        decision.value("baseline_head", json()) != previous ||
        decision.value("runtime_sha256", "") != runtime ||
        decision.value("baseline_arena_sha256", "") != baseline.at("arena_sha256").get<std::string>()) {
        return {std::nullopt,
                "Independent evidence does not match the current source, serving runtime or incumbent."};
    }
    if (check) check();
    Bytes primary = read_entire_file(folder / "results.json");
    std::string digest = to_hex(sha256_bytes(primary.data(), primary.size()));
    if (decision.value("primary_report_sha256", "") != digest) {
        return {std::nullopt,
                "The primary benchmark checksum differs from the independent decision."};
    }
    json report = json::parse(primary.begin(), primary.end());
    if (report.value("source", "") != source)
        throw std::invalid_argument("Primary measurements have a different learned source");
    json ranked = ranked_primary(report, measured, baseline, incumbent_mode);
    evidence["selection_policy"] = kSelectionPolicy;
    evidence["primary_sha256"] = digest;
    evidence["decision_sha256"] = to_hex(sha256_bytes(data.data(), data.size()));
    if (ranked.empty()) {
        return {std::nullopt,
                "No smaller packed graph passed the independent behavior and primary latency checks."};
    }
    if (decision.value("foreground_protocol", "") != kForegroundProtocol) {
        return {std::nullopt, "Missing measured activity on the actual public serving path."};
    }
    std::vector<json> attempts;
    if (decision.contains("deployment_attempts") && decision["deployment_attempts"].is_array()) {
        for (const auto &a : decision["deployment_attempts"]) attempts.push_back(a);
    }
    attempts.push_back(decision);
    if (attempts.size() > ranked.size())
        throw std::invalid_argument("Unexpected deployment attempt outside the packed-size ranking");
    for (size_t i = 0; i < attempts.size(); ++i) {
        verify_attempt(attempts[i], ranked[i], report, baseline, incumbent_mode);
        if (i + 1 < attempts.size() && attempts[i].at("eligible").get<bool>())
            throw std::invalid_argument("A smaller eligible packed graph passed deployment first");
    }
    std::string target = decision.at("selected_arena_sha256").get<std::string>();
    evidence["arena_sha256"] = target;
    evidence["tested_layout"] = measured.at(target).at("layout");
    evidence["gates"] = decision.at("gates");
    if (!decision.at("eligible").get<bool>()) {
        std::string failed;
        for (const char *g : {"behavior", "source_stable", "packed_size", "tail_latency"}) {
            if (!decision.at("gates").at(g).get<bool>()) {
                if (!failed.empty()) failed += ", ";
                std::string label(g);
                std::replace(label.begin(), label.end(), '_', ' ');
                failed += label;
            }
        }
        if (attempts.size() < ranked.size()) {
            return {std::nullopt,
                    "Independent deployment did not finish testing the remaining smaller layouts."};
        }
        return {std::nullopt,
                "The independently tested candidates did not pass deployment: " + failed + "."};
    }

    json q = decision.at("publication_qualification");
    check_qualification_cpp(q, source, target);
    const auto &sealed = report.at("checks").at("by_candidate").at(decision.at("selected_shadow").get<std::string>());
    size_t expected_heldout = sealed.size() + decision.at("profiles").at("baseline")[0].at("cases").size();
    bool fix_truthy = q.contains("fixture") && !q["fixture"].is_null() &&
                      (!q["fixture"].is_boolean() || q["fixture"].get<bool>());
    if (fix_truthy ||
        q.value("primary_sha256", "") != digest ||
        !q.contains("release_checkpointed") || !q["release_checkpointed"].is_boolean() ||
        q["release_checkpointed"].get<bool>() != false ||
        q.at("baseline_arena_sha256") != baseline.at("arena_sha256") ||
        q.at("baseline_packed_bytes") != baseline.at("image_bytes") ||
        q.at("candidate_packed_bytes") != measured.at(target).at("image_bytes") ||
        !approx_equal(q.at("candidate_p95_us").get<double>(),
                      decision.at("measured").at("candidate").at("public_p95_us").get<double>()) ||
        !approx_equal(q.at("limit_p95_us").get<double>(), decision.at("p95_limit_us").get<double>()) ||
        q.at("heldout_cases").get<size_t>() != expected_heldout) {
        return {std::nullopt,
                "The publication receipt disagrees with packed graph size, checked cases or public inference latency."};
    }
    q["decision_sha256"] = evidence["decision_sha256"];
    q["primary_report_sha256"] = digest;
    return {std::move(q),
            "Selected the smallest independently qualified packed graph within the public inference latency limit."};
}

} // namespace

fs::path arena_library_path_cpp() {
    if (const char *env = std::getenv("ANPM_ARENA_LIBRARY"); env && *env)
        return resolve_path(fs::path(env));
    fs::path p = find_so_path(reinterpret_cast<const void *>(&anpm_arena_abi_version));
    if (!p.empty()) return p;
    return fs::path("/home/david/.cache/anpm/20a8e6a8079f/build-Release/libanpm_arena.so");
}

fs::path reference_dir_cpp() {
    if (const char *env = std::getenv("ANPM_REFERENCE_DIR"); env && *env)
        return resolve_path(fs::path(env));
    static constexpr const char *kRel = "docs/experiments/2026-12-12-direct-consolidation";
    if (const char *root = std::getenv("ANPM_REPO_ROOT"); root && *root) {
        fs::path cand = resolve_path(fs::path(root)) / kRel;
        std::error_code ec;
        if (fs::is_directory(cand, ec)) return cand;
    }
    std::error_code ec;
    fs::path cur = fs::current_path(ec);
    while (!cur.empty()) {
        fs::path cand = cur / kRel;
        if (fs::is_regular_file(cand / "sealed.json", ec)) return cand;
        fs::path par = cur.parent_path();
        if (par == cur) break;
        cur = par;
    }
    return fs::path("/home/david/projects/anpm") / kRel;
}

std::string runtime_identity_cpp() {
    if (const char *env = std::getenv("ANPM_RUNTIME_IDENTITY"); env && *env && is_hex64(env))
        return std::string(env);
    SHA256_CTX ctx{};
    SHA256_Init(&ctx);
    auto hash_file = [&](const fs::path &p) {
        std::error_code ec;
        if (p.empty() || !fs::is_regular_file(p, ec)) return;
        Bytes b = read_entire_file(p);
        Digest d = sha256_bytes(b.data(), b.size());
        std::string name = p.filename().string();
        SHA256_Update(&ctx, name.data(), name.size());
        char nul = '\0';
        SHA256_Update(&ctx, &nul, 1);
        SHA256_Update(&ctx, d.data(), d.size());
    };
    hash_file(arena_library_path_cpp());
    hash_file(find_so_path(reinterpret_cast<const void *>(&anpm_store_open)));
    hash_file(find_so_path(reinterpret_cast<const void *>(&anpm_index_abi_version)));
    hash_file(find_so_path(reinterpret_cast<const void *>(&anpm_sleep_selection_policy)));
    fs::path ref = reference_dir_cpp();
    for (const char *name : {"workload.json", "sealed.json", "deployment-cases.json", "scan.json"}) {
        hash_file(ref / name);
    }
    struct utsname u {};
    std::string rel = (::uname(&u) == 0) ? u.release : "";
    std::string mach = (::uname(&u) == 0) ? u.machine : "";
    std::string cpu = cpu_model_name(mach);
    std::string meta = canonical_json(json::array({"anpm-cpp20", rel, mach, cpu}));
    SHA256_Update(&ctx, meta.data(), meta.size());
    Digest out{};
    SHA256_Final(out.data(), &ctx);
    return to_hex(out);
}

bool tracked_deployment_cpp(const json &profiles) {
    if (!profiles.is_object()) return false;
    const std::array<std::pair<const char *, size_t>, 3> specs = {{
        {"baseline", 4}, {"candidate", 4}, {"switch", 1},
    }};
    for (const auto &[mode, count] : specs) {
        if (!profiles.contains(mode) || !profiles[mode].is_array() ||
            profiles[mode].size() != count) {
            return false;
        }
        for (const auto &row : profiles[mode]) {
            if (!row.is_object()) return false;
            if (!row.contains("foreground") || !row["foreground"].is_object()) return false;
            const auto &fg = row["foreground"];
            if (fg.value("protocol", "") != kForegroundProtocol ||
                !fg.contains("marker_advanced") || !fg["marker_advanced"].is_boolean() ||
                !fg["marker_advanced"].get<bool>() ||
                !fg.contains("idle_before") || !fg["idle_before"].is_boolean() ||
                !fg["idle_before"].get<bool>() ||
                !fg.contains("idle_after") || !fg["idle_after"].is_boolean() ||
                !fg["idle_after"].get<bool>() ||
                !row.contains("public_us") || !row["public_us"].is_array() ||
                row["public_us"].empty() ||
                !fg.contains("timed_requests") || !is_strict_int(fg["timed_requests"]) ||
                fg["timed_requests"].get<size_t>() != row["public_us"].size()) {
                return false;
            }
        }
    }
    return true;
}

double p95_cpp(const std::vector<double> &samples) {
    if (samples.empty())
        throw std::invalid_argument("Missing or invalid public request latency samples");
    std::vector<double> sorted = samples;
    for (double v : sorted) {
        if (!std::isfinite(v) || v <= 0.0)
            throw std::invalid_argument("Missing or invalid public request latency samples");
    }
    std::sort(sorted.begin(), sorted.end());
    size_t idx = (95 * sorted.size() + 99) / 100 - 1;
    return sorted[idx];
}

double median_cpp(std::vector<double> values) {
    if (values.empty()) throw std::invalid_argument("Median of empty sequence");
    std::sort(values.begin(), values.end());
    size_t n = values.size();
    if (n % 2 == 1) return values[n / 2];
    return 0.5 * (values[n / 2 - 1] + values[n / 2]);
}

json run_cycle_cpp(const fs::path &store_path, const json &options, const CheckFn &check) {
    uint64_t start_ns = monotonic_ns();
    if (check) check();
    std::error_code ec;
    if (!fs::is_directory(store_path, ec))
        throw std::invalid_argument("Supply an existing ANPM store directory");

    std::optional<fs::path> qualification_dir;
    std::optional<json> expected_head;
    std::optional<std::string> expected_source;
    std::optional<std::string> expected_arena;
    std::optional<fs::path> component_journal;
    if (options.is_object()) {
        if (options.contains("qualification_dir") && options["qualification_dir"].is_string() &&
            !options["qualification_dir"].get_ref<const std::string &>().empty()) {
            qualification_dir = resolve_path(fs::path(options["qualification_dir"].get<std::string>()));
        }
        if (options.contains("expected_head") && !options["expected_head"].is_null())
            expected_head = options["expected_head"];
        if (options.contains("expected_source") && options["expected_source"].is_string())
            expected_source = options["expected_source"].get<std::string>();
        if (options.contains("expected_arena") && options["expected_arena"].is_string())
            expected_arena = options["expected_arena"].get<std::string>();
        if (options.contains("component_journal") && options["component_journal"].is_string() &&
            !options["component_journal"].get_ref<const std::string &>().empty()) {
            component_journal = resolve_path(fs::path(options["component_journal"].get<std::string>()));
        }
    }

    std::string source = source_identity_cpp(store_path, check);
    json previous = read_head_cpp(store_path);
    if ((expected_head && previous != *expected_head) ||
        (expected_source && source != *expected_source)) {
        throw StaleGenerationError("Learned state or serving head differs from the supplied baseline");
    }

    auto roots = load_roots_cpp(store_path, check);
    json heat = trace_uses_cpp(store_path, 1024, check);
    json scan = plan_scan_cpp(roots, store_path, heat);
    std::map<std::string, size_t> priority;
    for (size_t i = 0; i < scan["roots"].size(); ++i)
        priority[scan["roots"][i].at("contract").get<std::string>()] = i;
    auto groups = discover_groups_cpp(roots, check, &priority);

    size_t qual_num = 0;
    for (const auto &r : roots)
        if (!r.pattern.empty()) ++qual_num;
    json group_names = json::array();
    for (const auto &g : groups) group_names.push_back(g.name);

    json result = {
        {"status", "retained"},
        {"published", false},
        {"source", source},
        {"selected", "incumbent"},
        {"proposed_layout", nullptr},
        {"selection_policy", kSelectionPolicy},
        {"pathways", roots.size()},
        {"qualified_numeric_roots", qual_num},
        {"overlap_groups", std::move(group_names)},
        {"candidates", json::array()},
        {"teacher_positions", 0},
        {"head_before", previous},
        {"deployment", json::object()},
    };

    std::map<std::string, json> measured;
    std::vector<std::string> measured_order;
    auto cands = generate_candidates_cpp(groups);
    for (const auto &spec : cands) {
        if (check) check();
        auto [blob, charges] = pack_roots_cpp(roots, groups, spec.names, spec.nested, check);
        std::string digest = to_hex(sha256_bytes(blob.data(), blob.size()));
        if (measured.count(digest)) continue;
        std::string layout = "local";
        if (!spec.names.empty()) {
            std::vector<std::string> sorted_names = spec.names;
            std::sort(sorted_names.begin(), sorted_names.end());
            std::string joined;
            for (size_t i = 0; i < sorted_names.size(); ++i) {
                if (i > 0) joined.push_back('+');
                joined += sorted_names[i];
            }
            layout = (spec.nested ? "nested_" : "") + joined;
        }
        json row = {
            {"layout", layout},
            {"helpers", spec.names},
            {"nested", spec.nested},
            {"arena_sha256", digest},
            {"image_bytes", blob.size()},
            {"byte_breakdown", charges},
            {"helper_calls", charges.at("helper_reference_opcodes")},
        };
        if (!groups.empty()) {
            DirectImageCpp img(blob.data(), blob.size());
            try {
                json prof = profile_image(img, roots, store_path, check);
                for (auto it = prof.begin(); it != prof.end(); ++it) row[it.key()] = it.value();
                row["allocation"] = img.stats();
                row["equivalent"] = true;
            } catch (const CandidateMismatchError &exc) {
                row["equivalent"] = false;
                row["rejection"] = exc.what();
            }
        }
        measured_order.push_back(digest);
        measured.emplace(digest, std::move(row));
    }

    std::optional<json> qual;
    std::string reason;
    if (!groups.empty()) {
        std::string incumbent_mode = "growing";
        {
            anpm_sleep_lease *lease = nullptr;
            if (anpm_sleep_acquire_lease(store_path.c_str(), &lease) == ANPM_SLEEP_OK && lease) {
                char *info_c = nullptr;
                if (anpm_sleep_lease_info(lease, &info_c) == ANPM_SLEEP_OK && info_c) {
                    json info = json::parse(info_c);
                    anpm_sleep_free(info_c);
                    if (info.value("source", "") == source) incumbent_mode = "leased";
                }
                anpm_sleep_release_lease(lease);
            }
        }
        Bytes baseline_blob = incumbent_image_cpp(store_path, source, previous, check);
        std::string baseline_hash = to_hex(sha256_bytes(baseline_blob.data(), baseline_blob.size()));
        if (!measured.count(baseline_hash)) {
            DirectImageCpp img(baseline_blob.data(), baseline_blob.size());
            json prof = profile_image(img, roots, store_path, check);
            json brow = {
                {"layout", "incumbent"},
                {"arena_sha256", baseline_hash},
                {"image_bytes", baseline_blob.size()},
                {"equivalent", true},
            };
            for (auto it = prof.begin(); it != prof.end(); ++it) brow[it.key()] = it.value();
            measured_order.push_back(baseline_hash);
            measured.emplace(baseline_hash, std::move(brow));
        }
        const json &baseline = measured.at(baseline_hash);

        const json *smallest = nullptr;
        for (const auto &k : measured_order) {
            const auto &row = measured.at(k);
            if (!row.value("equivalent", false)) continue;
            if (!smallest ||
                row.at("image_bytes").get<size_t>() < smallest->at("image_bytes").get<size_t>() ||
                (row.at("image_bytes").get<size_t>() == smallest->at("image_bytes").get<size_t>() &&
                 row.at("layout").get<std::string>() < smallest->at("layout").get<std::string>())) {
                smallest = &row;
            }
        }
        if (smallest) result["smallest_image"] = smallest->at("layout");

        if (!baseline.value("equivalent", false)) {
            reason = "The serving baseline could not reproduce the canonical pathways.";
        } else if (!smallest ||
                   smallest->at("image_bytes").get<size_t>() >= baseline.at("image_bytes").get<size_t>()) {
            reason = "No verified arrangement is smaller than the incumbent packed graph.";
        } else {
            fs::path base;
            bool explicit_dir = false;
            if (qualification_dir) {
                base = *qualification_dir;
                explicit_dir = true;
            } else if (const char *env = std::getenv("ANPM_SLEEP_QUALIFICATION_DIR"); env && *env) {
                base = resolve_path(fs::path(env));
                explicit_dir = true;
            } else {
                const char *xdg = std::getenv("XDG_STATE_HOME");
                fs::path state_home = (xdg && *xdg)
                                          ? fs::path(xdg)
                                          : resolve_path(fs::path("~/.local/state"));
                base = resolve_path(state_home / "anpm" / "sleep-qualifications");
            }
            std::string runtime = runtime_identity_cpp();
            fs::path folder = fs::path(qualified_slot_cpp(base.string(), source, previous, runtime));
            if (explicit_dir && !fs::is_directory(folder, ec) &&
                fs::is_regular_file(base / "decision.json", ec)) {
                folder = base;
            }
            if (base == store_path || path_is_relative_to(base, store_path) ||
                path_is_relative_to(resolve_path(folder), store_path)) {
                throw std::invalid_argument(
                    "Deployment evidence must come from an independent directory outside the learned store");
            }
            try {
                auto [q_opt, r_msg] = evaluate_qualification(
                    folder, source, measured, baseline, incumbent_mode, previous,
                    runtime, check, result["deployment"]);
                qual = std::move(q_opt);
                reason = std::move(r_msg);
            } catch (const std::exception &exc) {
                reason = std::string("Invalid independent deployment evidence. The incumbent stays active (") +
                         exc.what() + ").";
            }
        }

        if (smallest && baseline.value("equivalent", false)) {
            const json *compared = smallest;
            if (result["deployment"].contains("arena_sha256") &&
                result["deployment"]["arena_sha256"].is_string()) {
                auto it = measured.find(result["deployment"]["arena_sha256"].get<std::string>());
                if (it != measured.end()) compared = &it->second;
            }
            if (compared->at("image_bytes").get<size_t>() < baseline.at("image_bytes").get<size_t>()) {
                result["proposed_layout"] = compared->at("layout");
            } else {
                result["proposed_layout"] = nullptr;
            }
            result["graph_comparison"] = {
                {"reference_layout", baseline.at("layout")},
                {"candidate_layout", compared->at("layout")},
                {"basis", result["deployment"].contains("arena_sha256") ? "independently tested"
                                                                        : "smallest verified"},
                {"reference_bytes", baseline.at("image_bytes")},
                {"candidate_bytes", compared->at("image_bytes")},
                {"bytes_saved", baseline.at("image_bytes").get<int64_t>() -
                                    compared->at("image_bytes").get<int64_t>()},
                {"reference_kernel_ns", baseline.at("median_root_kernel_ns")},
                {"candidate_kernel_ns", compared->at("median_root_kernel_ns")},
                {"smallest_layout", smallest->at("layout")},
                {"smallest_bytes", smallest->at("image_bytes")},
            };
        }
    } else {
        reason = roots.empty()
                     ? "The store is empty."
                     : "No checked numerical expression is shared across two roots.";
    }

    json cand_arr = json::array();
    for (const auto &k : measured_order) cand_arr.push_back(measured.at(k));
    result["candidates"] = std::move(cand_arr);
    result["candidate_count"] = measured.size();

    if (check) check();
    if (source_identity_cpp(store_path, check) != source || read_head_cpp(store_path) != previous)
        throw StaleGenerationError(
            "Learned state or serving head changed while evaluating sleep candidates");

    if (qual) {
        std::string target_sha = qual->at("arena_sha256").get<std::string>();
        if (expected_arena && target_sha != *expected_arena)
            throw StaleGenerationError("Qualified graph differs from the requested publication");
        const auto &row = measured.at(target_sha);
        std::vector<std::string> helpers;
        for (const auto &h : row.at("helpers")) helpers.push_back(h.get<std::string>());
        Bytes blob = pack_roots_cpp(roots, groups, helpers, row.at("nested").get<bool>(), check).first;
        if (check) check();
        std::string key = publish_or_stage_cpp(store_path, blob, source, previous, *qual, check, false);
        if (!previous["active"].is_string() || previous["active"].get<std::string>() != key) {
            result["selected"] = row.at("layout");
            result["status"] = "published";
            result["published"] = true;
        } else {
            reason = "This qualified generation already serves the store.";
        }
    }

    bool has_typed_component = std::any_of(roots.begin(), roots.end(), [](const RootRec &r) {
        return r.contract.is_object() && r.contract.value("policy", "") == "typed-component-v1";
    });
    if (previous["active"].is_null() && !qual && !expected_head && !expected_source &&
        !expected_arena && has_typed_component) {
        auto comp = consolidate_components_cpp(store_path, check, previous, component_journal);
        if (comp) {
            result["component_consolidation"] = *comp;
            if (comp->value("published", false)) {
                result["published"] = true;
                result["status"] = "published";
                result["selected"] = comp->at("selected");
                reason = comp->at("reason").get<std::string>();
            }
        }
    }

    result["reason"] = reason;
    result["head_after"] = read_head_cpp(store_path);
    result["elapsed_ms"] = static_cast<double>(monotonic_ns() - start_ns) / 1e6;
    return result;
}

} // namespace anpm::sleep_detail

using namespace anpm::sleep_detail;

extern "C" {

int anpm_sleep_runtime_identity(char out_hex[65]) {
    return wrap_c_api([&]() -> int {
        if (!out_hex) throw std::invalid_argument("Null output buffer");
        std::string hex = runtime_identity_cpp();
        std::memcpy(out_hex, hex.c_str(), 65);
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_tracked_deployment(const char *profiles_json) {
    return wrap_c_api([&]() -> int {
        if (!profiles_json) throw std::invalid_argument("Null argument");
        return tracked_deployment_cpp(json::parse(profiles_json)) ? ANPM_SLEEP_OK : ANPM_SLEEP_NONE;
    });
}

int anpm_sleep_run_cycle(const char *store_path, const char *options_json_or_null,
                         anpm_sleep_check_fn check, void *ctx, char **result_json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !result_json_out) throw std::invalid_argument("Null argument");
        json opts = (options_json_or_null && *options_json_or_null)
                        ? json::parse(options_json_or_null)
                        : json::object();
        json res = run_cycle_cpp(resolve_store_path(store_path), opts, make_check(check, ctx));
        *result_json_out = dup_string(res.dump());
        return ANPM_SLEEP_OK;
    });
}

} // extern "C"
