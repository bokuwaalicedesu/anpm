#include "engine_internal.hpp"

#include <sys/stat.h>
#include <unistd.h>

#include <algorithm>
#include <array>
#include <cstring>
#include <mutex>
#include <random>
#include <regex>

namespace anpm::eng {

/* ============================================================================
 * moc_phrase_memory.py: Compact Binary Phrase Index (ANPMphr1) & Receipts
 * ============================================================================ */

namespace {

constexpr const char *kPhraseMagic = "ANPMphr1";
constexpr size_t kMagicLen = 8;
constexpr size_t kRecordWidth = 33; /* 32-byte key + 1-byte decision code */

/* 0 = None/rejected, 1 = GT, 2 = GE, 3 = LT, 4 = LE */
constexpr std::array<const char *, 5> kPhraseLabels = {nullptr, "GT", "GE", "LT", "LE"};

constexpr const char *kProbeSystem =
    "Judge a conditional on the current displayed oven reading. Each listed case is independent. "
    "Use the exact wording given. Reply with a JSON array of three integers in row order, "
    "1 if the condition is true and 0 if false. If a single current reading cannot determine "
    "the condition or its boundary is vague, reply with X. Output only the array or X.";

std::filesystem::path phrase_dir(const std::filesystem::path &store_path) {
    return expand_resolve_path(store_path.string()) / "phrase-lessons-v1";
}

Digest phrase_key_digest(const std::string &context_key, const std::string &cue) {
    if (trim_ws(context_key).empty() || trim_ws(cue).empty()) {
        throw std::invalid_argument("Phrase lessons require a nonempty context and cue");
    }
    std::string enc = canonical_json(json::array({context_key, cue}));
    return sha256_bytes(enc.data(), enc.size());
}

Bytes decode_phrase_index(const Bytes &raw) {
    if (raw.size() < kMagicLen + 32 ||
        std::memcmp(raw.data(), kPhraseMagic, kMagicLen) != 0) {
        throw std::invalid_argument("Invalid phrase index header or checksum");
    }
    size_t body_len = raw.size() - 32;
    size_t data_len = body_len - kMagicLen;
    if (data_len % kRecordWidth != 0) {
        throw std::invalid_argument("Invalid phrase index header or checksum");
    }
    Digest expected = sha256_bytes(raw.data(), body_len);
    if (std::memcmp(expected.data(), raw.data() + body_len, 32) != 0) {
        throw std::invalid_argument("Invalid phrase index header or checksum");
    }
    Bytes data(raw.begin() + kMagicLen, raw.begin() + static_cast<ptrdiff_t>(body_len));
    bool has_prev = false;
    Digest prev{};
    for (size_t off = 0; off < data.size(); off += kRecordWidth) {
        Digest cur{};
        std::memcpy(cur.data(), data.data() + off, 32);
        uint8_t code = data[off + 32];
        if ((has_prev && cur <= prev) || code >= kPhraseLabels.size()) {
            throw std::invalid_argument("Invalid phrase index record");
        }
        prev = cur;
        has_prev = true;
    }
    return data;
}

/* Strictly read-only: creates no directories or files when absent. */
Bytes load_phrase_index_data(const std::filesystem::path &dir) {
    std::filesystem::path p = dir / "bindings.bin";
    struct stat st {};
    if (::stat(p.c_str(), &st) != 0) {
        if (errno == ENOENT || errno == ENOTDIR) return {};
        throw std::runtime_error("Cannot stat phrase bindings index");
    }
    return decode_phrase_index(read_file_bytes(p));
}

size_t phrase_index_position(const Bytes &data, const Digest &key) {
    size_t lo = 0;
    size_t hi = data.size() / kRecordWidth;
    while (lo < hi) {
        size_t mid = (lo + hi) / 2;
        size_t off = mid * kRecordWidth;
        if (std::memcmp(data.data() + off, key.data(), 32) < 0) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    return lo * kRecordWidth;
}

std::optional<uint8_t> phrase_index_code(const Bytes &data, const Digest &key) {
    size_t off = phrase_index_position(data, key);
    if (off + kRecordWidth <= data.size() &&
        std::memcmp(data.data() + off, key.data(), 32) == 0) {
        return data[off + 32];
    }
    return std::nullopt;
}

std::filesystem::path phrase_journal_file(const std::filesystem::path &dir, const char *subdir,
                                          const Digest &key) {
    return dir / subdir / (to_hex(key) + ".json");
}

std::optional<json> read_json_if_exists(const std::filesystem::path &path) {
    struct stat st {};
    if (::stat(path.c_str(), &st) != 0) return std::nullopt;
    Bytes raw = read_file_bytes(path);
    return json::parse(raw.begin(), raw.end());
}

int label_to_code(const json &label_val) {
    if (label_val.is_null()) return 0;
    if (!label_val.is_string()) {
        throw std::invalid_argument("Qualifier must return a supported label or a rejection");
    }
    std::string s = label_val.get<std::string>();
    for (size_t i = 1; i < kPhraseLabels.size(); ++i) {
        if (s == kPhraseLabels[i]) return static_cast<int>(i);
    }
    throw std::invalid_argument("Qualifier must return a supported label or a rejection");
}

void validate_phrase_receipt(const json &row, const Digest &key) {
    if (!row.is_object() || !row.contains("sha256") || !row["sha256"].is_string() ||
        !row.contains("context") || !row["context"].is_string() ||
        !row.contains("cue") || !row["cue"].is_string() ||
        !row.contains("key") || !row["key"].is_string() ||
        !row.contains("label") || !row.contains("qualification") ||
        !row["qualification"].is_object() || !row["qualification"].contains("label")) {
        throw std::invalid_argument("Invalid phrase receipt");
    }
    json proof = row;
    proof.erase("sha256");
    std::string expected_sha = sha256_hex(canonical_json(proof));
    if (row["sha256"].get<std::string>() != expected_sha ||
        phrase_key_digest(row["context"].get<std::string>(), row["cue"].get<std::string>()) != key ||
        row["key"].get<std::string>() != to_hex(key) ||
        row["qualification"]["label"] != row["label"]) {
        throw std::invalid_argument("Invalid phrase receipt");
    }
    (void)label_to_code(row["label"]);
}

void publish_phrase_code(const std::filesystem::path &dir, const Digest &key, uint8_t code) {
    Bytes data = load_phrase_index_data(dir);
    auto prior = phrase_index_code(data, key);
    if (prior.has_value()) {
        if (*prior != code) {
            throw std::invalid_argument("Conflicting decision for the same phrase and frame");
        }
        return;
    }
    std::string parent_str = dir.parent_path().string();
    anpm_learning_before_commit(parent_str.c_str());

    size_t off = phrase_index_position(data, key);
    Bytes body;
    body.reserve(kMagicLen + data.size() + kRecordWidth + 32);
    body.insert(body.end(), kPhraseMagic, kPhraseMagic + kMagicLen);
    body.insert(body.end(), data.begin(), data.begin() + static_cast<ptrdiff_t>(off));
    body.insert(body.end(), key.begin(), key.end());
    body.push_back(code);
    body.insert(body.end(), data.begin() + static_cast<ptrdiff_t>(off), data.end());
    Digest sum = sha256_bytes(body.data(), body.size());
    body.insert(body.end(), sum.begin(), sum.end());

    std::filesystem::path target = dir / "bindings.bin";
    write_durable_bytes(target, body.data(), body.size());
    anpm_learning_committed(parent_str.c_str(),
                            code ? "Phrase binding admitted" : "Phrase rejection learned",
                            target.c_str());
}

std::optional<json> phrase_receipt_cpp(const std::filesystem::path &store_path,
                                       const std::string &context_key, const std::string &cue) {
    auto dir = phrase_dir(store_path);
    Digest key = phrase_key_digest(context_key, cue);
    auto row = read_json_if_exists(phrase_journal_file(dir, "receipts", key));
    if (!row) {
        return read_json_if_exists(phrase_journal_file(dir, "pending", key));
    }
    validate_phrase_receipt(*row, key);
    if (!phrase_index_code(load_phrase_index_data(dir), key).has_value()) {
        (*row)["status"] = "awaiting_publication";
    }
    return row;
}

/* ============================================================================
 * moc_phrase_learning.py Helpers
 * ============================================================================ */

bool match_cue_shape(std::string_view cue) {
    static const std::regex kCueShape(
        R"(^(?:(?:is|reads|measures|registers|lies|sits|stands|falls|comes in) (?:(?:not |strictly )?(?:above|below|over|under|beneath|beyond|(?:higher|lower|less|greater|more|hotter|colder|warmer|cooler) than)(?: or equal to)?|at (?:least|most)|no (?:higher|lower|less|greater|more|hotter|colder|warmer|cooler) than|at or (?:above|below|over|under|beneath|beyond))|(?:exceeds|surpasses|tops|outstrips)|does not (?:exceed|surpass|top|outstrip)|meets or (?:exceeds|surpasses))$)",
        std::regex::ECMAScript);
    std::string s(cue);
    return std::regex_match(s, kCueShape);
}

bool annotation_true_cpp(std::string_view text, const Rat &measured, const Rat &threshold,
                         const std::string &unit) {
    static const std::regex kAnn(
        R"(^([+-]?[0-9]+(?:\.[0-9]+)?)(?:\s*(?:\xc2\xb0)?\s*([FC]))?\s+(?:is |does )?(not )?(above|below|exceeds?|at/above|at/below|greater than|less than|at most|at least|higher than|lower than|hotter than|colder than)\s+([+-]?[0-9]+(?:\.[0-9]+)?)(?:\s*(?:\xc2\xb0)?\s*([FC]))?$)",
        std::regex::icase | std::regex::ECMAScript);
    std::string s(text);
    std::smatch m;
    if (!std::regex_match(s, m, kAnn)) return false;
    auto lhs = Rat::parse(m[1].str());
    auto rhs = Rat::parse(m[5].str());
    if (!lhs || !rhs || *lhs != measured || *rhs != threshold) return false;
    if (m[2].matched && ascii_lower(m[2].str()) != ascii_lower(unit)) return false;
    if (m[6].matched && ascii_lower(m[6].str()) != ascii_lower(unit)) return false;
    std::string word = ascii_lower(m[4].str());
    if (word == "exceed" || word == "exceeds" || word == "hotter than") word = "above";
    else if (word == "at/above") word = "at least";
    else if (word == "at/below") word = "at most";
    else if (word == "colder than") word = "below";
    bool res = conditional_compare_cpp(word, measured, threshold);
    return res != m[3].matched;
}

std::optional<json> branch_witness_cpp(const std::string &answer, const json &binding,
                                       const Rat &measured,
                                       const std::vector<std::string> &observed_units) {
    if (answer.size() > 1200) return std::nullopt;
    std::string text = trim_ws(replace_all(answer, "**", ""));
    std::string unit = binding.at("unit").get<std::string>();
    auto thresh_opt = Rat::parse(binding.at("threshold").get<std::string>());
    auto price_opt = Rat::parse(binding.at("price").get<std::string>());
    if (!thresh_opt || !price_opt) return std::nullopt;
    Rat threshold = *thresh_opt;
    Rat price = *price_opt;
    int yes_cnt = binding.at("yes").get<int>();
    int no_cnt = binding.at("no").get<int>();

    /* Split non-empty lines, stripping leading "- " */
    std::vector<std::string> lines;
    {
        size_t pos = 0;
        while (pos <= text.size()) {
            size_t nl = text.find('\n', pos);
            std::string_view raw_line =
                (nl == std::string::npos) ? std::string_view(text).substr(pos)
                                          : std::string_view(text).substr(pos, nl - pos);
            std::string ln = trim_ws(raw_line);
            if (ln.size() >= 2 && ln[0] == '-' && ln[1] == ' ') ln = trim_ws(ln.substr(2));
            if (!ln.empty()) lines.push_back(std::move(ln));
            if (nl == std::string::npos) break;
            pos = nl + 1;
        }
    }

    if (lines.size() == 4) {
        std::string gline =
            replace_all(replace_all(lines[1], "\xe2\x80\x9c", "\""), "\xe2\x80\x9d", "\"");
        static const std::regex kGate(
            R"re(^Gate check:\s*one setting \("SET TEMPERATURE"\) and one unit \("([FC])"\)\s*(?:-|\xe2\x80\x93|\xe2\x80\x94)\s*identified\.?$)re",
            std::regex::icase | std::regex::ECMAScript);
        std::smatch gm;
        if (!std::regex_match(gline, gm, kGate)) return std::nullopt;
        std::string gu = (ascii_lower(gm[1].str()) == "c") ? "C" : "F";
        std::set<std::string> obs_set(observed_units.begin(), observed_units.end());
        if (gu != unit || obs_set.size() != 1 || *obs_set.begin() != unit) return std::nullopt;
        lines.erase(lines.begin() + 1);
    }

    Rat temperature;
    int count = 0;
    Rat total;

    if (lines.size() == 3) {
        std::regex kTemp(
            R"(^(?:oven )?(?:temperature|reading|setting)\s*[:=]\s*([+-]?[0-9]+(?:\.[0-9]+)?)\s*(?:\xc2\xb0)?\s*)" +
                unit + R"(\.?$)",
            std::regex::icase | std::regex::ECMAScript);
        static const std::regex kSince(R"(^Since ([^,]+),\s*(bag count.*)$)",
                                       std::regex::icase | std::regex::ECMAScript);
        static const std::regex kBags(
            R"(^bag count\s*[:=]\s*(\d+)(?: bags?(?: of oats)?)?(?:\s*\(([^()]*)\))?\.?$)",
            std::regex::icase | std::regex::ECMAScript);
        static const std::regex kCost(
            R"(^subtotal(?: before tax)?\s*[:=]\s*(?:(\d+)\s*(?:[x*]|\xc3\x97)\s*(?:USD\s*|\$\s*)([+-]?[0-9]+(?:\.[0-9]+)?)\s*=\s*)?(?:USD\s*|\$\s*)([+-]?[0-9]+(?:\.[0-9]+)?)\.?$)",
            std::regex::icase | std::regex::ECMAScript);

        std::smatch tm, sm, nm, cm;
        if (!std::regex_match(lines[0], tm, kTemp)) return std::nullopt;
        std::string bag_line = lines[1];
        if (std::regex_match(lines[1], sm, kSince)) {
            if (!annotation_true_cpp(sm[1].str(), measured, threshold, unit)) return std::nullopt;
            bag_line = sm[2].str();
        }
        if (!std::regex_match(bag_line, nm, kBags)) return std::nullopt;
        if (!std::regex_match(lines[2], cm, kCost)) return std::nullopt;
        count = std::stoi(nm[1].str());
        if (cm[1].matched) {
            auto cp = Rat::parse(cm[2].str());
            if (!cp || std::stoi(cm[1].str()) != count || *cp != price) return std::nullopt;
        }
        if (nm[2].matched && !annotation_true_cpp(nm[2].str(), measured, threshold, unit)) {
            return std::nullopt;
        }
        auto t_opt = Rat::parse(tm[1].str());
        auto tot_opt = Rat::parse(cm[3].str());
        if (!t_opt || !tot_opt) return std::nullopt;
        temperature = *t_opt;
        total = *tot_opt;
    } else {
        std::regex kSimple(
            R"(^([+-]?[0-9]+(?:\.[0-9]+)?)\s*\xc2\xb0\s*)" + unit +
                R"(,\s*(\d+) bags?(?: of oats)?,\s*(?:USD\s*|\$\s*)([+-]?[0-9]+(?:\.[0-9]+)?)(?: before tax)?\.?$)",
            std::regex::icase | std::regex::ECMAScript);
        std::smatch sm;
        if (!std::regex_match(text, sm, kSimple)) return std::nullopt;
        auto t_opt = Rat::parse(sm[1].str());
        auto tot_opt = Rat::parse(sm[3].str());
        if (!t_opt || !tot_opt) return std::nullopt;
        temperature = *t_opt;
        count = std::stoi(sm[2].str());
        total = *tot_opt;
    }

    if (temperature != measured || (count != yes_cnt && count != no_cnt) ||
        total != Rat(count) * price) {
        return std::nullopt;
    }
    return json{{"reading", measured.to_compact_str()},
                {"threshold", threshold.to_compact_str()},
                {"selected_count", count},
                {"branch", count == yes_cnt},
                {"subtotal", total.to_decimal_str(2)}};
}

std::vector<json> probe_rows_cpp(const json &observation) {
    const json &b = observation.at("binding");
    std::string prompt = observation.at("prompt").get<std::string>();
    Digest d = sha256_bytes(prompt.data(), prompt.size());
    uint64_t seed = 0;
    for (int i = 0; i < 8; ++i) seed = (seed << 8) | static_cast<uint64_t>(d[i]);
    std::mt19937_64 rng(seed);

    auto thresh_rat = Rat::parse(b.at("threshold").get<std::string>());
    std::vector<int> candidates;
    candidates.reserve(400);
    for (int v = 51; v < 450; ++v) {
        if (!thresh_rat || Rat(v) != *thresh_rat) candidates.push_back(v);
    }
    /* Sample 2 distinct thresholds */
    std::uniform_int_distribution<size_t> d0(0, candidates.size() - 1);
    size_t i0 = d0(rng);
    int t0 = candidates[i0];
    candidates.erase(candidates.begin() + static_cast<ptrdiff_t>(i0));
    std::uniform_int_distribution<size_t> d1(0, candidates.size() - 1);
    int t1 = candidates[d1(rng)];

    std::array<int, 3> order = {-1, 0, 1};
    std::shuffle(order.begin(), order.end(), rng);
    std::uniform_int_distribution<int> step_dist(2, 27);

    std::vector<json> panels;
    for (int threshold : {t0, t1}) {
        json rows = json::array();
        for (int offset : order) {
            int reading = threshold + offset * step_dist(rng);
            rows.push_back({{"reading", reading}, {"threshold", threshold}, {"unit", b.at("unit")}});
        }
        panels.push_back(std::move(rows));
        order = {order[1], order[2], order[0]};
    }
    return panels;
}

std::optional<std::string> parse_probe_cpp(const std::string &output, const json &rows) {
    json bits;
    try {
        bits = json::parse(output);
    } catch (...) {
        return std::nullopt;
    }
    if (!bits.is_array() || bits.size() != 3 || !rows.is_array() || rows.size() != 3) {
        return std::nullopt;
    }
    std::array<std::pair<int, int>, 3> pairs{};
    for (size_t i = 0; i < 3; ++i) {
        if (!bits[i].is_number_integer() || bits[i].is_boolean()) return std::nullopt;
        int b = bits[i].get<int>();
        if (b != 0 && b != 1) return std::nullopt;
        pairs[i] = {rows[i].at("reading").get<int>(), b};
    }
    std::sort(pairs.begin(), pairs.end(),
              [](const auto &a, const auto &b) { return a.first < b.first; });
    std::string key;
    for (const auto &[_, bit] : pairs) key.push_back(static_cast<char>('0' + bit));
    if (key == "001") return "GT";
    if (key == "100") return "LT";
    if (key == "011") return "GE";
    if (key == "110") return "LE";
    return std::nullopt;
}

json ask_phrase_probe_cpp(const std::string &prompt, const std::string &system_prompt,
                          anpm_engine_teacher_cb teacher_cb, void *teacher_ctx) {
    if (teacher_cb) {
        json req = {{"kind", "phrase_probe"},
                    {"prompt", prompt},
                    {"system", system_prompt},
                    {"messages", json::array({{{"role", "system"}, {"content", system_prompt}},
                                              {{"role", "user"}, {"content", prompt}}})},
                    {"max_tokens", 1024}};
        char *resp = nullptr;
        char *err = nullptr;
        int rc = teacher_cb(teacher_ctx, req.dump().c_str(), &resp, &err);
        std::string rstr = resp ? std::string(resp) : "";
        std::string estr = err ? std::string(err) : "";
        if (resp) std::free(resp);
        if (err) std::free(err);
        if (rc == 1) return json::parse(rstr);
        if (rc < 0) throw std::runtime_error(estr.empty() ? "Phrase probe teacher error" : estr);
    }
    char *ram_out = nullptr;
    int rrc = anpm_ram_require_headroom(10, 1, &ram_out);
    std::string rmsg = ram_out ? std::string(ram_out) : "";
    if (ram_out) anpm_store_free(ram_out);
    if (rrc == 0) {
        throw std::runtime_error("LowMemoryError: " + rmsg);
    }

    json native_req = {
        {"prompt", prompt},
        {"mode", "control"},
        {"namespace", "anpm-online-phrase"},
        {"save", false},
        {"pieces", false},
        {"messages", json::array({{{"role", "system"}, {"content", system_prompt}},
                                  {{"role", "user"}, {"content", prompt}}})},
        {"chat_kwargs", {{"reasoning_effort", "none"}, {"enable_thinking", false}}},
        {"max_tokens", 1024}};
    char *run_out = nullptr;
    if (anpm_native_ask(native_req.dump().c_str(), nullptr, nullptr, &run_out) != 1 || !run_out) {
        std::string err = anpm_transport_last_error();
        if (run_out) anpm_transport_free(run_out);
        throw std::runtime_error(err.empty() ? "Native phrase probe failed" : err);
    }
    json res = json::parse(run_out);
    anpm_transport_free(run_out);
    return res;
}

json qualify_phrase_observation_cpp(const json &observation, anpm_engine_teacher_cb teacher_cb,
                                    void *teacher_ctx) {
    int64_t start_ns = perf_now_ns();
    const json &ordinary = observation.at("ordinary");
    const json &b = observation.at("binding");
    std::string cue = observation.at("cue").get<std::string>();
    json probes = json::array();

    auto decision = [&](const json &label, const std::string &reason) -> json {
        int64_t pos = 0;
        for (const auto &r : probes) {
            pos += r.value("prompt_rows", int64_t{0}) + r.value("decode_rows", int64_t{0});
        }
        int64_t ord_pos =
            ordinary.value("prompt_rows", int64_t{0}) + ordinary.value("decode_rows", int64_t{0});
        return json{{"label", label},
                    {"reason", reason},
                    {"ordinary", ordinary},
                    {"probes", probes},
                    {"qualification_ms", static_cast<double>(perf_now_ns() - start_ns) / 1e6},
                    {"probe_positions", pos},
                    {"teacher_positions", pos + ord_pos}};
    };

    auto frame = phrase_learning_candidate(observation.at("prompt").get<std::string>());
    if (!frame || std::get<0>(*frame) != b || std::get<1>(*frame) != cue ||
        std::get<2>(*frame) != observation.at("context_key").get<std::string>()) {
        return decision(nullptr, "The recorded frame or complete cue did not rebind");
    }

    const json &proof = ordinary.at("branch_witness");
    auto reading_rat = Rat::parse(proof.at("reading").get<std::string>());
    std::vector<std::string> obs_units;
    if (ordinary.contains("observed_units") && ordinary["observed_units"].is_array()) {
        for (const auto &u : ordinary["observed_units"]) {
            if (u.is_string()) obs_units.push_back(u.get<std::string>());
        }
    }
    if (!reading_rat) {
        return decision(nullptr, "The original visible answer no longer passes the observation check");
    }
    auto rechecked = branch_witness_cpp(ordinary.at("answer").get<std::string>(), b, *reading_rat,
                                        obs_units);
    if (!rechecked || *rechecked != proof) {
        return decision(nullptr, "The original visible answer no longer passes the observation check");
    }

    std::vector<std::string> labels;
    for (const auto &rows : probe_rows_cpp(observation)) {
        std::string prompt;
        for (size_t i = 0; i < rows.size(); ++i) {
            if (i > 0) prompt.push_back('\n');
            std::string u = rows[i].at("unit").get<std::string>();
            prompt += std::to_string(i + 1) + ". The current oven reading is " +
                      std::to_string(rows[i].at("reading").get<int>()) + " \xc2\xb0" + u +
                      ". Evaluate: the reading " + cue + " " +
                      std::to_string(rows[i].at("threshold").get<int>()) + " \xc2\xb0" + u + ".";
        }
        int64_t before_ns = perf_now_ns();
        json native = ask_phrase_probe_cpp(prompt, kProbeSystem, teacher_cb, teacher_ctx);
        double wall_ms = static_cast<double>(perf_now_ns() - before_ns) / 1e6;
        json receipt = {{"id", native.value("id", json(nullptr))},
                        {"finish_reason", native.value("finish_reason", json(nullptr))},
                        {"answer", native.value("answer", json(nullptr))},
                        {"prompt_rows", native.value("prompt_rows", json(nullptr))},
                        {"decode_rows", native.value("decode_rows", json(nullptr))},
                        {"rows", rows},
                        {"prompt", prompt},
                        {"wall_ms", wall_ms}};
        probes.push_back(receipt);

        if (native.value("route", "") != "inkling" ||
            receipt.value("finish_reason", "") != "eos" ||
            !receipt["prompt_rows"].is_number_integer() || receipt["prompt_rows"].is_boolean() ||
            receipt["prompt_rows"].get<int64_t>() <= 0 ||
            !receipt["decode_rows"].is_number_integer() || receipt["decode_rows"].is_boolean() ||
            receipt["decode_rows"].get<int64_t>() <= 0) {
            throw std::runtime_error(
                "Inkling did not return a complete measured boundary trial; retry qualification");
        }
        auto lbl = parse_probe_cpp(receipt.value("answer", ""), rows);
        if (!lbl) {
            return decision(nullptr,
                            "Teacher abstained or failed to return a single supported truth table");
        }
        labels.push_back(*lbl);
    }

    if (labels.size() < 2 || labels[0] != labels[1]) {
        return decision(nullptr, "Teacher disagreed across changed thresholds");
    }
    const std::string &label = labels[0];
    const std::string &op_word = next_concept_comparison_map().at(label);
    auto th_rat = Rat::parse(proof.at("threshold").get<std::string>());
    if (!th_rat || conditional_compare_cpp(op_word, *reading_rat, *th_rat) !=
                       proof.at("branch").get<bool>()) {
        return decision(nullptr,
                        "Boundary trials contradict the branch selected in the original answer");
    }
    return decision(label, "Both independent threshold tables and the original grounded branch agree");
}

} // namespace

/* ============================================================================
 * Cross-Module Helpers (declared in engine_internal.hpp)
 * ============================================================================ */

bool phrase_learning_enabled() {
    const char *v = std::getenv("ANPM_PHRASE_LEARNING");
    if (!v || !*v) return true;
    std::string low = ascii_lower(v);
    return low != "off" && low != "0" && low != "false" && low != "no";
}

std::optional<std::tuple<json, std::string, std::string>> phrase_learning_candidate(
    std::string_view prompt) {
    auto fr = next_concept_comparison_frame(prompt);
    if (fr.error || !fr.binding || !fr.cue) return std::nullopt;
    if (!match_cue_shape(*fr.cue)) return std::nullopt;
    if ((*fr.binding)["yes"] == (*fr.binding)["no"]) return std::nullopt;
    std::string unit = (*fr.binding)["unit"].get<std::string>();
    std::string context = "oven-oats-conditional.v1/current-oven-reading." + unit + "/threshold." +
                          unit + "/USD-per-bag/boolean.v1";
    return std::make_tuple(*fr.binding, *fr.cue, context);
}

std::optional<std::string> phrase_memory_lookup_cpp(const std::filesystem::path &store_path,
                                                    const std::string &context_key,
                                                    const std::string &cue) {
    Digest key = phrase_key_digest(context_key, cue);
    try {
        auto code = phrase_index_code(load_phrase_index_data(phrase_dir(store_path)), key);
        if (!code.has_value() || *code == 0 || *code >= kPhraseLabels.size()) return std::nullopt;
        return std::string(kPhraseLabels[*code]);
    } catch (...) {
        return std::nullopt;
    }
}

json phrase_memory_stats_cpp(const std::filesystem::path &store_path) {
    auto dir = phrase_dir(store_path);
    Bytes data;
    try {
        data = load_phrase_index_data(dir);
    } catch (...) {
        data.clear();
    }
    size_t total_records = data.size() / kRecordWidth;
    size_t rejected = 0;
    for (size_t i = 0; i < total_records; ++i) {
        if (data[i * kRecordWidth + 32] == 0) ++rejected;
    }
    size_t pending_count = 0;
    std::filesystem::path pdir = dir / "pending";
    if (std::filesystem::is_directory(pdir)) {
        for (const auto &ent : std::filesystem::directory_iterator(pdir)) {
            if (ent.path().extension() == ".json") ++pending_count;
        }
    }
    uint64_t receipt_bytes = 0;
    std::filesystem::path rdir = dir / "receipts";
    if (std::filesystem::is_directory(rdir)) {
        for (const auto &ent : std::filesystem::directory_iterator(rdir)) {
            if (ent.path().extension() == ".json") {
                std::error_code ec;
                receipt_bytes += ent.file_size(ec);
            }
        }
    }
    json errors = json::object();
    std::filesystem::path edir = dir / "errors";
    if (std::filesystem::is_directory(edir)) {
        for (const auto &ent : std::filesystem::directory_iterator(edir)) {
            if (ent.path().extension() == ".json") {
                try {
                    auto j = read_json_if_exists(ent.path());
                    errors[ent.path().stem().string()] = j ? *j : json(nullptr);
                } catch (...) {
                }
            }
        }
    }
    return json{{"admitted", total_records - rejected},
                {"rejected", rejected},
                {"pending", pending_count},
                {"packed_binding_bytes", data.size()},
                {"bytes_per_decision", kRecordWidth},
                {"receipt_bytes", receipt_bytes},
                {"errors", errors}};
}

std::optional<std::pair<std::string, json>> phrase_learning_lookup_cpp(
    const std::string &prompt, const std::filesystem::path &store_path, json &run,
    const std::function<void(const std::string &, const std::string &, const std::string &,
                             const json &)> &stage_fn) {
    if (!phrase_learning_enabled()) return std::nullopt;
    auto cand = phrase_learning_candidate(prompt);
    if (!cand) return std::nullopt;
    auto [binding, cue, context] = *cand;
    json trace = {{"context_key", context}, {"cue", cue}, {"status", "unseen"}};
    run["phrase_learning"] = trace;
    std::optional<std::string> label;
    try {
        label = phrase_memory_lookup_cpp(store_path, context, cue);
    } catch (const std::exception &err) {
        trace["status"] = "deferred";
        trace["reason"] = err.what();
        run["phrase_learning"] = trace;
        if (stage_fn) stage_fn("phrase_learning", "Read learned comparison", "deferred", trace);
        return std::nullopt;
    }
    if (label && next_concept_comparison_map().count(*label)) {
        binding["comparison"] = next_concept_comparison_map().at(*label);
        trace["status"] = "hit";
        trace["label"] = *label;
        trace["reason"] = "Same complete predicate and grounded comparison frame";
        run["phrase_learning"] = trace;
        if (stage_fn) stage_fn("phrase_learning", "Use learned comparison", "hit", trace);
        return std::make_pair(std::string("conditional"), std::move(binding));
    }
    return std::nullopt;
}

void phrase_learning_observe_fallback_cpp(
    const std::filesystem::path &store_path, json &run, const json &lines_json,
    const std::function<void(const std::string &, const std::string &, const std::string &,
                             const json &)> &stage_fn,
    anpm_engine_teacher_cb teacher_cb, void *teacher_ctx) {
    if (!run.contains("phrase_learning") || !run["phrase_learning"].is_object() ||
        run["phrase_learning"].value("status", "") != "unseen") {
        return;
    }
    auto cand = phrase_learning_candidate(run.value("prompt", ""));
    if (!cand) return;
    auto [binding, cue, context] = *cand;
    json &trace = run["phrase_learning"];
    json native =
        (run.contains("native") && run["native"].is_object()) ? run["native"] : json::object();
    int64_t start_ns = perf_now_ns();
    try {
        if (native.value("route", "") != "inkling" ||
            native.value("finish_reason", "") != "eos" ||
            !native.contains("id") || !native["id"].is_string() ||
            native["id"].get<std::string>().empty() ||
            !native.contains("prompt_rows") || !native["prompt_rows"].is_number_integer() ||
            native["prompt_rows"].is_boolean() || native["prompt_rows"].get<int64_t>() <= 0 ||
            !native.contains("decode_rows") || !native["decode_rows"].is_number_integer() ||
            native["decode_rows"].is_boolean() || native["decode_rows"].get<int64_t>() <= 0) {
            throw std::invalid_argument("A complete measured Inkling fallback is required");
        }
        if (!lines_json.is_array() || lines_json.empty()) {
            throw std::invalid_argument("No observed oven reading");
        }
        /* Verify oven reading via libanpm_grounded.so anpm_oven_compose with allow_direct */
        json img_arg = {{"ocr", lines_json}, {"allow_direct", true}};
        char *oven_out = nullptr;
        int orc = anpm_oven_compose(store_path.c_str(), binding["unit"].get<std::string>().c_str(),
                                    img_arg.dump().c_str(), &oven_out);
        if (orc != 1 || !oven_out) {
            std::string err = anpm_grounded_last_error();
            if (oven_out) {
                try {
                    json oj = json::parse(oven_out);
                    if (oj.contains("reason") && oj["reason"].is_string()) {
                        err = oj["reason"].get<std::string>();
                    }
                } catch (...) {
                }
                anpm_grounded_free(oven_out);
            }
            throw std::invalid_argument(err.empty() ? "No observed oven reading" : err);
        }
        json oven_res = json::parse(oven_out);
        anpm_grounded_free(oven_out);
        /* Verify retail subtotal port exists */
        StoreHandle sh(store_path.string());
        json dummy_trace = {{"directory_lookups", 0}, {"dendrite_hits", 0}};
        (void)conditional_plan_resolve_port_cpp(sh, dummy_trace);

        std::string measured_str = oven_res["trace"]["result"].get<std::string>();
        auto measured_rat = Rat::parse(measured_str);
        if (!measured_rat) throw std::invalid_argument("Invalid observed oven temperature");

        std::vector<std::string> obs_units;
        if (oven_res.contains("trace") && oven_res["trace"].contains("bindings")) {
            std::string su = oven_res["trace"]["bindings"].value("source_unit", "");
            if (!su.empty()) obs_units.push_back(su);
        }
        auto proof =
            branch_witness_cpp(native.value("answer", ""), binding, *measured_rat, obs_units);
        if (!proof) {
            throw std::invalid_argument(
                "The full visible temperature, selected count and subtotal could not be verified");
        }
        json ordinary = {{"id", native["id"]},
                         {"answer", native["answer"]},
                         {"finish_reason", native["finish_reason"]},
                         {"prompt_rows", native["prompt_rows"]},
                         {"decode_rows", native["decode_rows"]},
                         {"wall_ms", run.value("ordinary_wall_ms", 0.0)},
                         {"branch_witness", *proof},
                         {"observed_units", obs_units}};
        json observation = {{"prompt", run["prompt"]},
                            {"request_id", run["id"]},
                            {"binding", binding},
                            {"cue", cue},
                            {"context_key", context},
                            {"ordinary", ordinary}};

        /* Enqueue durably */
        auto dir = phrase_dir(store_path);
        Digest key = phrase_key_digest(context, cue);
        std::string hex_key = to_hex(key);
        std::string qstatus;
        {
            ensure_dir(dir);
            FileLock lk;
            lk.acquire(dir / "index.lock", true);
            auto code = phrase_index_code(load_phrase_index_data(dir), key);
            if (code.has_value()) {
                qstatus = (*code != 0) ? "known" : "rejected";
                trace["label"] = *code ? json(kPhraseLabels[*code]) : json(nullptr);
            } else {
                auto pend = phrase_journal_file(dir, "pending", key);
                if (std::filesystem::exists(pend)) {
                    qstatus = "pending";
                } else {
                    ensure_dir(pend.parent_path());
                    write_durable_json(pend, {{"schema", "anpm.phrase-lesson.v1"},
                                              {"key", hex_key},
                                              {"status", "pending"},
                                              {"context", context},
                                              {"cue", cue},
                                              {"created_at", format_utc_now_z()},
                                              {"observation", observation}});
                    qstatus = "queued";
                }
            }
        }
        trace["status"] = qstatus;
        trace["key"] = hex_key;
        trace["reason"] =
            "Fallback answer verified against the observed setting, quantity and subtotal";

        /* If a teacher_cb was explicitly provided for synchronous qualification, qualify now */
        if (qstatus == "queued" && teacher_cb != nullptr) {
            json qual = qualify_phrase_observation_cpp(observation, teacher_cb, teacher_ctx);
            int code = label_to_code(qual.at("label"));
            json receipt_row = {{"schema", "anpm.phrase-lesson.v1"},
                                {"key", hex_key},
                                {"status", code ? "admitted" : "rejected"},
                                {"context", context},
                                {"cue", cue},
                                {"observation", observation},
                                {"label", qual.at("label")},
                                {"qualification", qual},
                                {"completed_at", format_utc_now_z()}};
            receipt_row["sha256"] = sha256_hex(canonical_json(receipt_row));
            auto rfile = phrase_journal_file(dir, "receipts", key);
            ensure_dir(rfile.parent_path());
            write_durable_json(rfile, receipt_row);
            FileLock lk;
            lk.acquire(dir / "index.lock", true);
            publish_phrase_code(dir, key, static_cast<uint8_t>(code));
            std::error_code ec;
            std::filesystem::remove(phrase_journal_file(dir, "pending", key), ec);
            fsync_dir(dir / "pending");
            std::filesystem::remove(phrase_journal_file(dir, "errors", key), ec);
        }
    } catch (const std::exception &err) {
        trace["status"] = "deferred";
        trace["reason"] = err.what();
    }
    trace["observation_ms"] = static_cast<double>(perf_now_ns() - start_ns) / 1e6;
    if (stage_fn) {
        stage_fn("phrase_learning", "Learn comparison from this fallback",
                 trace.value("status", "deferred"), trace);
    }
}

} // namespace anpm::eng

/* ============================================================================
 * Exported C ABI: Phrase Memory, Learning & Probing
 * ============================================================================ */

using namespace anpm::eng;

extern "C" {

int anpm_phrase_memory_match(const char *store_path, const char *context_key,
                             const char *cue, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !context_key || !cue || !json_out) {
            set_error("Null argument to anpm_phrase_memory_match");
            return -1;
        }
        Digest key = phrase_key_digest(context_key, cue);
        std::string hex = to_hex(key);
        std::optional<uint8_t> code;
        try {
            code = phrase_index_code(load_phrase_index_data(phrase_dir(store_path)), key);
        } catch (...) {
            code = std::nullopt;
        }
        if (code.has_value() && *code > 0 && *code < kPhraseLabels.size()) {
            std::string lbl(kPhraseLabels[*code]);
            json out = {{"matched", true},
                        {"label", lbl},
                        {"comparison", next_concept_comparison_map().at(lbl)},
                        {"key", hex},
                        {"status", "known"}};
            *json_out = dup_string(out.dump());
            return 1;
        }
        json out = {{"matched", false},
                    {"label", nullptr},
                    {"key", hex},
                    {"status", (code.has_value() && *code == 0) ? "rejected" : "unseen"}};
        *json_out = dup_string(out.dump());
        return 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_phrase_memory_save(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !req_json || !json_out) {
            set_error("Null argument to anpm_phrase_memory_save");
            return -1;
        }
        json req = json::parse(req_json);
        if (!req.is_object()) {
            set_error("req_json must be a JSON object");
            return -1;
        }
        std::string action = req.value("action", "publish");
        if (action == "stats") {
            *json_out = dup_string(phrase_memory_stats_cpp(store_path).dump());
            return 1;
        }
        std::string context = req.at("context").get<std::string>();
        std::string cue = req.at("cue").get<std::string>();
        Digest key = phrase_key_digest(context, cue);
        std::string hex = to_hex(key);

        if (action == "receipt") {
            auto r = phrase_receipt_cpp(store_path, context, cue);
            if (!r) return 0;
            *json_out = dup_string(r->dump());
            return 1;
        }

        auto dir = phrase_dir(store_path);
        ensure_dir(dir);
        FileLock lk;
        lk.acquire(dir / "index.lock", true);

        if (action == "enqueue") {
            auto code = phrase_index_code(load_phrase_index_data(dir), key);
            if (code.has_value()) {
                json out = {{"status", *code ? "known" : "rejected"},
                            {"key", hex},
                            {"label", *code ? json(kPhraseLabels[*code]) : json(nullptr)}};
                *json_out = dup_string(out.dump());
                return 1;
            }
            auto pend = phrase_journal_file(dir, "pending", key);
            std::string status = "pending";
            if (!std::filesystem::exists(pend)) {
                ensure_dir(pend.parent_path());
                write_durable_json(pend, {{"schema", "anpm.phrase-lesson.v1"},
                                          {"key", hex},
                                          {"status", "pending"},
                                          {"context", context},
                                          {"cue", cue},
                                          {"created_at", format_utc_now_z()},
                                          {"observation", req.value("observation", json::object())}});
                status = "queued";
            }
            *json_out = dup_string(json{{"status", status}, {"key", hex}}.dump());
            return 1;
        }

        /* Default: publish durable receipt + index entry */
        json label_val = req.contains("label") ? req["label"] : json(nullptr);
        int code = label_to_code(label_val);
        json qual = req.contains("qualification") && req["qualification"].is_object()
                        ? req["qualification"]
                        : json{{"label", label_val}};
        if (!qual.contains("label")) qual["label"] = label_val;

        json receipt = {{"schema", "anpm.phrase-lesson.v1"},
                        {"key", hex},
                        {"status", code ? "admitted" : "rejected"},
                        {"context", context},
                        {"cue", cue},
                        {"created_at", req.value("created_at", format_utc_now_z())},
                        {"observation", req.value("observation", json::object())},
                        {"label", label_val},
                        {"qualification", qual},
                        {"completed_at", format_utc_now_z()}};
        receipt["sha256"] = sha256_hex(canonical_json(receipt));
        validate_phrase_receipt(receipt, key);

        auto rfile = phrase_journal_file(dir, "receipts", key);
        ensure_dir(rfile.parent_path());
        write_durable_json(rfile, receipt);
        publish_phrase_code(dir, key, static_cast<uint8_t>(code));

        std::error_code ec;
        auto pfile = phrase_journal_file(dir, "pending", key);
        if (std::filesystem::remove(pfile, ec)) fsync_dir(pfile.parent_path());
        std::filesystem::remove(phrase_journal_file(dir, "errors", key), ec);

        *json_out = dup_string(receipt.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_phrase_learn(const char *store_path, const char *req_json,
                      anpm_engine_teacher_cb teacher_cb, void *teacher_ctx, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !json_out) {
            set_error("Null argument to anpm_phrase_learn");
            return -1;
        }
        json req = json::parse(req_json);
        if (!req.is_object()) {
            set_error("req_json must be a JSON object");
            return -1;
        }
        std::string action = req.value("action", "");
        if (action.empty()) {
            action = req.contains("observation") ? "qualify" : "lookup";
        }

        if (action == "candidate") {
            auto cand = phrase_learning_candidate(req.at("prompt").get<std::string>());
            if (!cand) return 0;
            json out = {{"binding", std::get<0>(*cand)},
                        {"cue", std::get<1>(*cand)},
                        {"context", std::get<2>(*cand)}};
            *json_out = dup_string(out.dump());
            return 1;
        }
        if (action == "branch_witness") {
            auto meas = Rat::parse(req.at("measured").is_string()
                                       ? req["measured"].get<std::string>()
                                       : req["measured"].dump());
            if (!meas) return 0;
            std::vector<std::string> obs_units;
            if (req.contains("observed_units") && req["observed_units"].is_array()) {
                for (const auto &u : req["observed_units"]) {
                    if (u.is_string()) obs_units.push_back(u.get<std::string>());
                }
            }
            auto w = branch_witness_cpp(req.at("answer").get<std::string>(), req.at("binding"),
                                        *meas, obs_units);
            if (!w) return 0;
            *json_out = dup_string(w->dump());
            return 1;
        }
        if (action == "probe_rows") {
            auto panels = probe_rows_cpp(req.contains("observation") ? req["observation"] : req);
            *json_out = dup_string(json(panels).dump());
            return 1;
        }
        if (action == "parse_probe") {
            auto lbl = parse_probe_cpp(req.at("output").get<std::string>(), req.at("rows"));
            if (!lbl) return 0;
            *json_out = dup_string(json{{"label", *lbl}}.dump());
            return 1;
        }
        if (action == "lookup") {
            if (!store_path || !*store_path) {
                set_error("store_path required for lookup");
                return -1;
            }
            json run = json::object();
            json stages = json::array();
            auto res = phrase_learning_lookup_cpp(
                req.at("prompt").get<std::string>(), store_path, run,
                [&](const std::string &n, const std::string &l, const std::string &s,
                    const json &d) {
                    stages.push_back({{"name", n}, {"label", l}, {"status", s}, {"details", d}});
                });
            if (!res) {
                *json_out = dup_string(json{{"matched", false},
                                            {"phrase_learning", run.value("phrase_learning", json(nullptr))},
                                            {"stages", stages}}
                                           .dump());
                return 0;
            }
            *json_out = dup_string(json{{"matched", true},
                                        {"kind", res->first},
                                        {"binding", res->second},
                                        {"phrase_learning", run["phrase_learning"]},
                                        {"stages", stages}}
                                       .dump());
            return 1;
        }
        if (action == "qualify") {
            const json &obs = req.contains("observation") ? req["observation"] : req;
            json decision = qualify_phrase_observation_cpp(obs, teacher_cb, teacher_ctx);
            bool publish = req.value("publish", false);
            if (publish && store_path && *store_path) {
                std::string ctx = obs.at("context_key").get<std::string>();
                std::string cue = obs.at("cue").get<std::string>();
                json save_req = {{"action", "publish"},
                                 {"context", ctx},
                                 {"cue", cue},
                                 {"label", decision.at("label")},
                                 {"observation", obs},
                                 {"qualification", decision}};
                char *saved_out = nullptr;
                int src = anpm_phrase_memory_save(store_path, save_req.dump().c_str(), &saved_out);
                if (saved_out) anpm_engine_free(saved_out);
                if (src != 1) return -1;
            }
            *json_out = dup_string(decision.dump());
            return 1;
        }
        if (action == "observe_fallback") {
            if (!store_path || !*store_path) {
                set_error("store_path required for observe_fallback");
                return -1;
            }
            json run = req.at("run");
            json stages = json::array();
            phrase_learning_observe_fallback_cpp(
                store_path, run, req.at("lines"),
                [&](const std::string &n, const std::string &l, const std::string &s,
                    const json &d) {
                    stages.push_back({{"name", n}, {"label", l}, {"status", s}, {"details", d}});
                },
                teacher_cb, teacher_ctx);
            *json_out = dup_string(json{{"run", run}, {"stages", stages}}.dump());
            return 1;
        }

        set_error("Unknown action in anpm_phrase_learn: " + action);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_phrase_probe(const char *prompt, const char *system_prompt,
                      anpm_engine_teacher_cb teacher_cb, void *teacher_ctx, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) {
            set_error("Null argument to anpm_phrase_probe");
            return -1;
        }
        std::string sys = (system_prompt && *system_prompt) ? system_prompt : kProbeSystem;
        json res = ask_phrase_probe_cpp(prompt, sys, teacher_cb, teacher_ctx);
        *json_out = dup_string(res.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
