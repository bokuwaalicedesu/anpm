#include "retail_internal.hpp"

#include <numeric>

namespace anpm::retail {

namespace {

/* ============================================================================
 * Fixed Price (moc_fixed_price.py + moc_two_port_frames.BOTH + moc_two_port_teacher)
 * ============================================================================ */

constexpr const char *kFixedVersion = "fixed-factor.v1";
constexpr const char *kTwoPortVersion = "typed-two-port.v1";

json fixed_both_contract() {
    return json{
        {"domain", "basic_economics"},
        {"operation", "total_of_related_prices"},
        {"policy", kTwoPortVersion},
    };
}

json fixed_money_graph() {
    // pack(("add", ("base",), ("multiply", ("base",), ("rate",))))
    auto B = make_leaf("base");
    auto R = make_leaf("rate");
    auto tree = make_bin("add", B, make_bin("multiply", B, R));
    return pack_sym_tree(*tree, false);
}

struct Span {
    size_t start = 0;
    size_t end = 0;
    std::string text;
};

struct FixedParsed {
    json guard;
    Span price;
    std::vector<Span> words;
};

std::optional<FixedParsed> fixed_price_parse(std::string_view q) {
    if (utf8_length(q) > 380) return std::nullopt;
    size_t dollars = 0, qmarks = 0;
    for (char c : q) {
        if (c == '$') ++dollars;
        if (c == '?') ++qmarks;
        bool ok = is_ascii_alnum(c) || c == ' ' || c == '.' || c == '?' ||
                  c == ',' || c == '\'' || c == '$' || is_ascii_space(c);
        if (!ok) return std::nullopt;
    }
    if (dollars != 1 || qmarks > 1) return std::nullopt;

    // Count contiguous [0-9]+ runs; must be exactly 1
    size_t num_runs = 0;
    for (size_t i = 0; i < q.size();) {
        if (is_ascii_digit(q[i])) {
            ++num_runs;
            while (i < q.size() && is_ascii_digit(q[i])) ++i;
        } else {
            ++i;
        }
    }
    if (num_runs != 1) return std::nullopt;

    // (?<=\$)[1-9][0-9]{0,5}(?![\w])
    size_t dpos = q.find('$');
    size_t pstart = dpos + 1;
    if (pstart >= q.size() || !(q[pstart] >= '1' && q[pstart] <= '9')) return std::nullopt;
    size_t pend = pstart + 1;
    while (pend < q.size() && is_ascii_digit(q[pend]) && (pend - pstart) < 6) ++pend;
    if (pend < q.size() && is_ascii_word(q[pend])) return std::nullopt;
    Span price{pstart, pend, std::string(q.substr(pstart, pend - pstart))};

    static const std::array<std::string_view, 18> kBlocked = {
        "discount", "unless", "only", "except", "less", "more", "than", "extra", "fee",
        "tax", "roughly", "about", "not", "approximately", "explain", "instead", "half", "rounded",
    };
    for (auto w : kBlocked) {
        if (has_word_ci(q, w)) return std::nullopt;
    }

    std::vector<Span> words;
    for (size_t i = 0; i < q.size();) {
        if (is_ascii_alpha(q[i])) {
            size_t st = i;
            while (i < q.size() && is_ascii_alpha(q[i])) ++i;
            words.push_back({st, i, std::string(q.substr(st, i - st))});
        } else {
            ++i;
        }
    }
    std::string shaped = std::string(q.substr(0, price.start)) + "@price" + std::string(q.substr(price.end));
    std::string shape = sha256_hex(collapse_ws(ascii_tolower(shaped)));
    json guard = {
        {"domain", "basic_economics"},
        {"policy", kFixedVersion},
        {"operation", "bind_fixed_factor"},
        {"shape", shape},
    };
    return FixedParsed{std::move(guard), std::move(price), std::move(words)};
}

std::pair<int64_t, json> calculate_both(int64_t a, int64_t b, anpm_store *store) {
    auto proof = store_lookup_execution(store, fixed_both_contract());
    if (!proof) throw ValueError("Missing numerical pathway.");
    if (!proof->contains("graph") || (*proof)["graph"] != fixed_money_graph()) {
        throw ValueError("Incompatible numerical graph.");
    }
    json bindings = {{"base", a}, {"rate", b}, {"unit", "dollars"}};
    auto [_ans, res] = execute_teacher_graph((*proof)["graph"], bindings);
    if (!res.is_integer()) throw ValueError("Non-integer monetary total.");
    return {res.num.to_i64(), proof->at("program")};
}

/* Match money_num = (?:[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{0,8}) at pos. */
bool match_money_int_at(std::string_view s, size_t pos, size_t &end_out, std::string &num_out) {
    if (pos >= s.size() || !(s[pos] >= '1' && s[pos] <= '9')) return false;
    // Try comma-grouped first
    {
        size_t p = pos + 1;
        size_t lead = 1;
        while (p < s.size() && is_ascii_digit(s[p]) && lead < 3) { ++p; ++lead; }
        if (p < s.size() && s[p] == ',') {
            size_t groups = 0;
            while (p + 4 <= s.size() && s[p] == ',' && is_ascii_digit(s[p + 1]) &&
                   is_ascii_digit(s[p + 2]) && is_ascii_digit(s[p + 3])) {
                p += 4;
                ++groups;
            }
            if (groups >= 1) {
                end_out = p;
                num_out.assign(s.substr(pos, p - pos));
                return true;
            }
        }
    }
    // Fallback: [1-9]\d{0,8}
    size_t p = pos + 1;
    while (p < s.size() && is_ascii_digit(s[p]) && (p - pos) < 9) ++p;
    end_out = p;
    num_out.assign(s.substr(pos, p - pos));
    return true;
}

/* Exact port of moc_two_port_teacher.claim(text, money=True). */
std::optional<int64_t> two_port_money_claim(std::string_view text) {
    std::string clean = replace_all(trim_ws(text), "**", "");
    if (clean.empty()) return std::nullopt;

    std::vector<std::string> amounts;
    // 1. \*\*\$({money_num})(?:\.00)?\*\* in original text
    for (size_t i = 0; i + 4 < text.size(); ++i) {
        if (text[i] == '*' && text[i + 1] == '*' && text[i + 2] == '$') {
            size_t end = 0;
            std::string num;
            if (match_money_int_at(text, i + 3, end, num)) {
                size_t q = end;
                if (starts_with(text.substr(q), ".00")) q += 3;
                if (starts_with(text.substr(q), "**")) {
                    amounts.push_back(std::move(num));
                    i = q + 1;
                }
            }
        }
    }
    // 2. (?:^|\s)\$({money_num})(?:\.00)?\.?$ in clean
    if (amounts.empty()) {
        std::string_view sv = clean;
        for (size_t i = 0; i < sv.size(); ++i) {
            if (sv[i] == '$' && (i == 0 || is_ascii_space(sv[i - 1]))) {
                size_t end = 0;
                std::string num;
                if (match_money_int_at(sv, i + 1, end, num)) {
                    size_t q = end;
                    if (starts_with(sv.substr(q), ".00")) q += 3;
                    if (q < sv.size() && sv[q] == '.') ++q;
                    if (q == sv.size()) {
                        amounts.push_back(std::move(num));
                    }
                }
            }
        }
    }
    // 3. Unique amount on final line repeated after '=' on earlier lines
    if (amounts.empty()) {
        auto find_money_vals = [](std::string_view sv, bool after_eq) -> std::vector<std::string> {
            std::vector<std::string> out;
            for (size_t i = 0; i < sv.size(); ++i) {
                size_t dollar_pos = std::string_view::npos;
                if (after_eq) {
                    if (sv[i] == '=') {
                        size_t q = i + 1;
                        while (q < sv.size() && is_ascii_space(sv[q])) ++q;
                        if (q < sv.size() && sv[q] == '$') dollar_pos = q;
                    }
                } else {
                    if (sv[i] == '$') dollar_pos = i;
                }
                if (dollar_pos != std::string_view::npos) {
                    size_t end = 0;
                    std::string num;
                    if (match_money_int_at(sv, dollar_pos + 1, end, num)) {
                        size_t q = end;
                        if (starts_with(sv.substr(q), ".00")) q += 3;
                        bool bad = false;
                        if (q < sv.size()) {
                            if (sv[q] == ',' || is_ascii_digit(sv[q])) bad = true;
                            else if (sv[q] == '.' && q + 1 < sv.size() && is_ascii_digit(sv[q + 1])) bad = true;
                        }
                        if (!bad) {
                            out.push_back(std::move(num));
                            i = q - 1;
                        }
                    }
                }
            }
            return out;
        };
        auto lines = split_lines(clean);
        if (!lines.empty()) {
            auto final_vals = find_money_vals(lines.back(), false);
            std::string earlier;
            for (size_t i = 0; i + 1 < lines.size(); ++i) {
                if (i > 0) earlier.push_back('\n');
                earlier += lines[i];
            }
            auto computed = find_money_vals(earlier, true);
            if (final_vals.size() == 1 &&
                std::find(computed.begin(), computed.end(), final_vals[0]) != computed.end()) {
                amounts = std::move(final_vals);
            }
        }
    }
    std::set<int64_t> values;
    for (const auto &a : amounts) {
        values.insert(std::stoll(replace_all(a, ",", "")));
    }
    if (values.size() == 1) return *values.begin();
    return std::nullopt;
}

json current_teacher_config(const json &req) {
    if (req.contains("teacher_config") && req["teacher_config"].is_object()) {
        return req["teacher_config"];
    }
    TransportStr out;
    if (anpm_teacher_configuration(out.out()) == 1 && out.p) {
        return json::parse(out.sv());
    }
    return json{{"adapter", "native"}, {"model", nullptr}};
}

std::pair<json, json> fixed_call_structured(const fs::path &folder, const std::string &name,
                                            const std::string &instruction, const std::string &q,
                                            const json &schema, const json &teacher_conf,
                                            const json *precomputed) {
    if (precomputed && precomputed->is_object() && precomputed->contains(name)) {
        const auto &entry = (*precomputed)[name];
        if (entry.is_array() && entry.size() == 2) return {entry[0], entry[1]};
        if (entry.is_object() && entry.contains("uid") && entry.contains("value")) {
            return {entry["uid"], entry["value"]};
        }
    }
    fs::path path = folder / (name + ".json");
    std::error_code ec;
    json receipt;
    if (fs::is_regular_file(path, ec)) {
        Bytes raw = read_file_bytes(path);
        receipt = json::parse(raw.begin(), raw.end());
        if (receipt["instruction"] != instruction || receipt["prompt"] != q || receipt["schema"] != schema) {
            throw ValueError("Guard training receipt belongs to a different prompt or schema.");
        }
    } else {
        StoreStr ram_out;
        int rc = anpm_ram_require_headroom(10, 1, ram_out.out());
        if (rc != 1) throw ValueError("Insufficient RAM headroom for teacher call");
        json call_req = {
            {"messages", json::array({{{"role", "system"}, {"content", instruction}},
                                      {{"role", "user"}, {"content", q}}})},
            {"max_tokens", 410},
            {"response_schema", schema},
            {"require_messages", true},
        };
        std::string sreq = call_req.dump();
        TransportStr resp_out, inc_out;
        if (anpm_teacher_complete(sreq.c_str(), nullptr, nullptr, resp_out.out(), inc_out.out()) != 1 || !resp_out.p) {
            const char *err = anpm_transport_last_error();
            throw ValueError(err && *err ? err : "Teacher structured call failed");
        }
        json answer = json::parse(resp_out.sv());
        if (answer.value("finish_reason", "") != "eos" || answer.value("id", "").empty()) {
            throw ValueError(answer.value("finish_reason", "error"));
        }
        receipt = {{"instruction", instruction}, {"prompt", q}, {"schema", schema}, {"native", answer}};
        write_durable_json(path, receipt);
    }
    const json &a = receipt.at("native");
    const json identity = a.value("teacher_identity", json::object());
    for (auto it = teacher_conf.begin(); it != teacher_conf.end(); ++it) {
        if (!it.value().is_null() && identity.value(it.key(), json(nullptr)) != it.value()) {
            throw ValueError("Cached guard statement belongs to a different teacher.");
        }
    }
    return {a.at("id"), json::parse(a.at("answer").get<std::string>())};
}

std::pair<json, int64_t> fixed_worked(const fs::path &folder, const std::string &name,
                                      const std::string &q, const json &teacher_conf,
                                      const json *precomputed) {
    if (precomputed && precomputed->is_object() && precomputed->contains(name)) {
        const auto &entry = (*precomputed)[name];
        if (entry.is_array() && entry.size() == 2) return {entry[0], entry[1].get<int64_t>()};
        if (entry.is_object() && entry.contains("uid") && entry.contains("value")) {
            return {entry["uid"], entry["value"].get<int64_t>()};
        }
    }
    static constexpr const char *kInstr =
        "Solve the following question carefully. Explain your reasoning briefly. "
        "If any detail is unclear, give no answer. If there is one definite answer, "
        "on a separate final line write 'RESULT = n' with a single integer in place of n.";
    fs::path path = folder / (name + ".json");
    std::error_code ec;
    json n;
    if (fs::is_regular_file(path, ec)) {
        Bytes raw = read_file_bytes(path);
        json receipt = json::parse(raw.begin(), raw.end());
        if (receipt["prompt"] != q || receipt["instruction"] != kInstr) {
            throw ValueError("Changed exercise.");
        }
        n = receipt.at("native");
    } else {
        StoreStr ram_out;
        if (anpm_ram_require_headroom(10, 1, ram_out.out()) != 1) {
            throw ValueError("Insufficient RAM headroom");
        }
        json call_req = {
            {"messages", json::array({{{"role", "system"}, {"content", kInstr}},
                                      {{"role", "user"}, {"content", q}}})},
            {"max_tokens", 1400},
            {"require_messages", true},
        };
        std::string sreq = call_req.dump();
        TransportStr resp_out, inc_out;
        if (anpm_teacher_complete(sreq.c_str(), nullptr, nullptr, resp_out.out(), inc_out.out()) != 1 || !resp_out.p) {
            const char *err = anpm_transport_last_error();
            throw ValueError(err && *err ? err : "Teacher worked call failed");
        }
        n = json::parse(resp_out.sv());
        write_durable_json(path, {{"prompt", q}, {"instruction", kInstr}, {"native", n}});
    }
    std::string n_dump = n.dump();
    if (n.value("teacher_identity", json{}) != teacher_conf ||
        n.value("finish_reason", "") != "eos" ||
        anpm_teacher_valid_meter(n_dump.c_str()) != 1) {
        throw ValueError("No complete, metered worked exercise.");
    }
    std::string text = trim_ws(replace_all(n.value("answer", ""), "**", ""));
    auto lines = split_lines(text);
    std::vector<std::string> matches;
    auto match_result_line = [](std::string_view line) -> std::optional<std::string> {
        std::string t = trim_ws(line);
        if (t.size() < 8 || !iequals_ascii(std::string_view(t).substr(0, 6), "result")) return std::nullopt;
        size_t p = 6;
        while (p < t.size() && is_ascii_space(t[p])) ++p;
        if (p >= t.size() || t[p] != '=') return std::nullopt;
        ++p;
        while (p < t.size() && is_ascii_space(t[p])) ++p;
        size_t ns = p;
        while (p < t.size() && is_ascii_digit(t[p])) ++p;
        size_t nlen = p - ns;
        if (nlen < 1 || nlen > 9) return std::nullopt;
        if (p < t.size() && t[p] == '.') ++p;
        if (p != t.size()) return std::nullopt;
        return t.substr(ns, nlen);
    };
    for (const auto &line : lines) {
        if (auto m = match_result_line(line)) matches.push_back(*m);
    }
    bool terminal = !lines.empty() && match_result_line(lines.back()).has_value();
    std::set<std::string> uniq(matches.begin(), matches.end());
    if (matches.empty() || (!terminal && uniq.size() > 1)) {
        throw ValueError("Teacher did not state a unique final integer.");
    }
    int64_t val = std::stoll(matches.back());
    if (uniq.size() > 1 || !terminal) {
        json schema = {
            {"type", "object"},
            {"properties", {{"reason", {{"type", "string"}}}, {"value", {{"type", "integer"}}}}},
            {"required", json::array({"reason", "value"})},
            {"additionalProperties", false},
        };
        auto [uid, check] = fixed_call_structured(
            folder, name + "-resolve",
            "Work out the calculation before giving a single integer. "
            "Take special care with exact equality, decimal positions and the requested quantity.",
            q, schema, teacher_conf, precomputed);
        if (check.at("value").get<int64_t>() != val) {
            throw ValueError("Conflicting teacher results.");
        }
        return {json::array({n.at("id"), uid}), val};
    }
    return {n.at("id"), val};
}

/* ============================================================================
 * Linear Factor (moc_linear_factor.py + moc_scalar_relation helpers)
 * ============================================================================ */

constexpr const char *kGroundedDagSchema = "anpm.grounded-dag.v1";

json lf_contract() {
    return json{
        {"domain", "basic_math"},
        {"operation", "factor_integer_linear_binomial"},
        {"policy", "primitive-integer-v1"},
    };
}

struct Binomial {
    int64_t a = 0;
    char x = 0;
    int64_t b = 0;
    bool operator==(const Binomial &o) const { return a == o.a && x == o.x && b == o.b; }
    bool operator!=(const Binomial &o) const { return !(*this == o); }
};

struct FactorTriple {
    int64_t g = 0;
    int64_t left = 0;
    int64_t right = 0;
    bool operator==(const FactorTriple &o) const { return g == o.g && left == o.left && right == o.right; }
};

std::string lf_clean(std::string_view text) {
    std::string s(text);
    s = replace_all(s, "\\left", "");
    s = replace_all(s, "\\right", "");
    s = replace_all(s, "\\cdot", "*");
    s = replace_all(s, "\\,", " ");
    s = replace_all(s, "\xe2\x88\x92", "-");
    s = replace_all(s, "\xc3\x97", "*");
    s = replace_all(s, "$", "");
    return trim_ws(s);
}

/* Match NUMBER = [1-9][0-9]{0,8} at pos. */
bool match_lf_num(std::string_view s, size_t pos, size_t &end_out, int64_t &val_out) {
    if (pos >= s.size() || !(s[pos] >= '1' && s[pos] <= '9')) return false;
    size_t p = pos + 1;
    while (p < s.size() && is_ascii_digit(s[p]) && (p - pos) < 9) ++p;
    end_out = p;
    val_out = std::stoll(std::string(s.substr(pos, p - pos)));
    return true;
}

struct MonoMatch {
    Binomial bin;
    int degree = 1;
    size_t end = 0;
};

/* Match POLYNOMIAL (or mono with optional ^power / ^{power}) at pos. */
std::optional<MonoMatch> match_lf_poly_at(std::string_view s, size_t pos, bool allow_power = false) {
    size_t p = pos;
    int sign_a = 1;
    bool has_sign_a = false;
    if (p < s.size() && (s[p] == '+' || s[p] == '-')) {
        sign_a = (s[p] == '-') ? -1 : 1;
        has_sign_a = true;
        ++p;
    }
    int64_t a_mag = 1;
    size_t ne = 0;
    if (match_lf_num(s, p, ne, a_mag)) {
        p = ne;
    } else if (has_sign_a) {
        a_mag = 1;
    }
    int64_t a = sign_a * a_mag;
    while (p < s.size() && is_ascii_space(s[p])) ++p;
    if (p < s.size() && s[p] == '*') ++p;
    while (p < s.size() && is_ascii_space(s[p])) ++p;
    if (p >= s.size() || !is_ascii_alpha(s[p])) return std::nullopt;
    char x = s[p++];

    int degree = 1;
    if (allow_power) {
        size_t save = p;
        while (p < s.size() && is_ascii_space(s[p])) ++p;
        if (p < s.size() && s[p] == '^') {
            ++p;
            while (p < s.size() && is_ascii_space(s[p])) ++p;
            bool ok_pow = false;
            if (p < s.size() && s[p] == '{') {
                ++p;
                if (p < s.size() && s[p] >= '1' && s[p] <= '9') {
                    size_t ds = p++;
                    if (p < s.size() && is_ascii_digit(s[p])) ++p;
                    if (p < s.size() && s[p] == '}') {
                        degree = std::stoi(std::string(s.substr(ds, p - ds)));
                        ++p;
                        ok_pow = true;
                    }
                }
            } else if (p < s.size() && s[p] >= '1' && s[p] <= '9') {
                size_t ds = p++;
                if (p < s.size() && is_ascii_digit(s[p])) ++p;
                degree = std::stoi(std::string(s.substr(ds, p - ds)));
                ok_pow = true;
            }
            if (!ok_pow) p = save;
        } else {
            p = save;
        }
    }

    while (p < s.size() && is_ascii_space(s[p])) ++p;
    if (p >= s.size() || (s[p] != '+' && s[p] != '-')) return std::nullopt;
    int sign_b = (s[p] == '+') ? 1 : -1;
    ++p;
    while (p < s.size() && is_ascii_space(s[p])) ++p;
    int64_t b_mag = 0;
    if (!match_lf_num(s, p, ne, b_mag)) return std::nullopt;
    p = ne;
    return MonoMatch{Binomial{a, x, sign_b * b_mag}, degree, p};
}

std::optional<Binomial> lf_bind(std::string_view prompt) {
    if (utf8_length(prompt) > 320) return std::nullopt;
    std::string cleaned = lf_clean(prompt);
    std::string low = ascii_tolower(cleaned);
    std::string_view sv = low;

    // Match PREFIX (case-insensitive) collecting candidate starts of POLYNOMIAL
    std::vector<size_t> poly_starts;
    auto skip_ws_from = [&](size_t p) {
        while (p < sv.size() && is_ascii_space(sv[p])) ++p;
        return p;
    };
    auto finish_prefix = [&](size_t p) {
        p = skip_ws_from(p);
        if (p < sv.size() && sv[p] == ':') {
            ++p;
            p = skip_ws_from(p);
        }
        poly_starts.push_back(p);
    };

    // Branch 1: factor(?:i[sz]e)?(?:\s+completely)?(?:\s+(?:the\s+)?(?:following\s+)?(?:expression|binomial|polynomial))?\s*:?\s*
    if (starts_with(sv, "factor")) {
        size_t p = 6;
        if (starts_with(sv.substr(p), "ize") || starts_with(sv.substr(p), "ise")) p += 3;
        // Require whitespace (or colon) unless immediately followed by optional clauses
        auto try_after_verb = [&](size_t q) {
            if (q < sv.size() && is_ascii_space(sv[q])) {
                finish_prefix(q);
                size_t r = skip_ws_from(q);
                if (starts_with(sv.substr(r), "completely") &&
                    (r + 10 == sv.size() || !is_ascii_word(sv[r + 10]))) {
                    size_t r2 = r + 10;
                    if (r2 < sv.size() && (is_ascii_space(sv[r2]) || sv[r2] == ':')) finish_prefix(r2);
                    r = skip_ws_from(r2);
                }
                if (starts_with(sv.substr(r), "the") && r + 3 < sv.size() && is_ascii_space(sv[r + 3])) {
                    r = skip_ws_from(r + 3);
                }
                if (starts_with(sv.substr(r), "following") && r + 9 < sv.size() && is_ascii_space(sv[r + 9])) {
                    r = skip_ws_from(r + 9);
                }
                for (std::string_view noun : {"expression", "binomial", "polynomial"}) {
                    if (starts_with(sv.substr(r), noun) &&
                        (r + noun.size() == sv.size() || !is_ascii_word(sv[r + noun.size()]))) {
                        size_t r2 = r + noun.size();
                        finish_prefix(r2);
                    }
                }
            } else if (q < sv.size() && sv[q] == ':') {
                finish_prefix(q);
            }
        };
        try_after_verb(p);
    }
    // Branch 2: (?:take|factor)\s+out\s+the\s+greatest\s+common\s+factor\s+(?:of|from)\s*:?\s*
    for (std::string_view head : {"take", "factor"}) {
        if (starts_with(sv, head) && head.size() < sv.size() && is_ascii_space(sv[head.size()])) {
            size_t p = skip_ws_from(head.size());
            static const std::array<std::string_view, 5> kChain = {
                "out", "the", "greatest", "common", "factor"
            };
            bool ok = true;
            for (auto w : kChain) {
                if (starts_with(sv.substr(p), w) && p + w.size() < sv.size() && is_ascii_space(sv[p + w.size()])) {
                    p = skip_ws_from(p + w.size());
                } else {
                    ok = false;
                    break;
                }
            }
            if (ok) {
                for (std::string_view prep : {"of", "from"}) {
                    if (starts_with(sv.substr(p), prep) &&
                        (p + prep.size() == sv.size() || !is_ascii_word(sv[p + prep.size()]))) {
                        finish_prefix(p + prep.size());
                    }
                }
            }
        }
    }

    for (size_t st : poly_starts) {
        if (auto m = match_lf_poly_at(cleaned, st, false)) {
            size_t p = m->end;
            while (p < cleaned.size() && is_ascii_space(cleaned[p])) ++p;
            if (p < cleaned.size() && (cleaned[p] == '.' || cleaned[p] == '?')) ++p;
            if (p == cleaned.size()) return m->bin;
        }
    }
    return std::nullopt;
}

bool lf_valid_factors(const Binomial &frame, const FactorTriple &f) {
    if (f.g <= 0) return false;
    __int128 la = static_cast<__int128>(f.left) * f.g;
    __int128 rb = static_cast<__int128>(f.right) * f.g;
    if (la != frame.a || rb != frame.b) return false;
    return std::gcd(std::llabs(f.left), std::llabs(f.right)) == 1;
}

std::string lf_canonical_sum_order(std::string_view text) {
    // \(\s*(?P<b>[+-]?{NUMBER})\s*(?P<s>[+-])\s*(?P<a>(?:{NUMBER})?)\s*\*?\s*(?P<x>[a-zA-Z])\s*\)
    std::string out;
    out.reserve(text.size());
    size_t i = 0;
    while (i < text.size()) {
        if (text[i] == '(') {
            size_t p = i + 1;
            while (p < text.size() && is_ascii_space(text[p])) ++p;
            int sb = 1;
            if (p < text.size() && (text[p] == '+' || text[p] == '-')) {
                sb = (text[p] == '-') ? -1 : 1;
                ++p;
            }
            int64_t b_mag = 0;
            size_t ne = 0;
            if (match_lf_num(text, p, ne, b_mag)) {
                p = ne;
                while (p < text.size() && is_ascii_space(text[p])) ++p;
                if (p < text.size() && (text[p] == '+' || text[p] == '-')) {
                    char s_char = text[p++];
                    while (p < text.size() && is_ascii_space(text[p])) ++p;
                    std::string a_str = "1";
                    int64_t a_mag = 0;
                    if (match_lf_num(text, p, ne, a_mag)) {
                        a_str = std::string(text.substr(p, ne - p));
                        p = ne;
                    }
                    while (p < text.size() && is_ascii_space(text[p])) ++p;
                    if (p < text.size() && text[p] == '*') ++p;
                    while (p < text.size() && is_ascii_space(text[p])) ++p;
                    if (p < text.size() && is_ascii_alpha(text[p])) {
                        char x = text[p++];
                        while (p < text.size() && is_ascii_space(text[p])) ++p;
                        if (p < text.size() && text[p] == ')') {
                            int64_t bval = sb * b_mag;
                            out += "(";
                            out.push_back(s_char);
                            out += a_str;
                            out.push_back(x);
                            out += (bval >= 0 ? "+" : "") + std::to_string(bval);
                            out += ")";
                            i = p + 1;
                            continue;
                        }
                    }
                }
            }
        }
        out.push_back(text[i++]);
    }
    return out;
}

struct FormMatch {
    size_t start = 0;
    size_t end = 0;
    int64_t g = 0;
    MonoMatch inner;
};

std::optional<FormMatch> match_lf_form_at(std::string_view s, size_t pos, bool allow_power = false) {
    size_t p = pos;
    int sg = 1;
    if (p < s.size() && (s[p] == '+' || s[p] == '-')) {
        sg = (s[p] == '-') ? -1 : 1;
        ++p;
    }
    int64_t g_mag = 0;
    size_t ne = 0;
    if (!match_lf_num(s, p, ne, g_mag)) return std::nullopt;
    p = ne;
    while (p < s.size() && is_ascii_space(s[p])) ++p;
    if (p < s.size() && s[p] == '*') ++p;
    while (p < s.size() && is_ascii_space(s[p])) ++p;
    if (p >= s.size() || s[p] != '(') return std::nullopt;
    ++p;
    while (p < s.size() && is_ascii_space(s[p])) ++p;
    auto inner = match_lf_poly_at(s, p, allow_power);
    if (!inner) return std::nullopt;
    p = inner->end;
    while (p < s.size() && is_ascii_space(s[p])) ++p;
    if (p >= s.size() || s[p] != ')') return std::nullopt;
    ++p;
    return FormMatch{pos, p, sg * g_mag, *inner};
}

std::optional<FactorTriple> lf_read_factors(std::string_view answer, const Binomial &frame) {
    if (utf8_length(answer) > 10000) return std::nullopt;
    for (std::string_view hedge : {"might", "maybe", "approximately", "either", "or possibly"}) {
        if (has_word_ci(answer, hedge)) return std::nullopt;
    }
    std::string text = replace_all(replace_all(lf_canonical_sum_order(lf_clean(answer)), "**", ""),
                                   "\\boxed{", "{");
    std::vector<FormMatch> matches;
    for (size_t i = 0; i < text.size();) {
        if (auto m = match_lf_form_at(text, i, false)) {
            matches.push_back(*m);
            i = m->end;
        } else {
            ++i;
        }
    }
    if (matches.empty()) return std::nullopt;
    for (size_t k = matches.back().end; k < text.size(); ++k) {
        char c = text[k];
        if (!(is_ascii_space(c) || c == '.' || c == '!' || c == '}' || c == ']' || c == ')' || c == '\\')) {
            return std::nullopt;
        }
    }
    FactorTriple last{};
    for (const auto &m : matches) {
        int64_t sign = (m.g < 0) ? -1 : 1;
        FactorTriple ft{std::llabs(m.g), sign * m.inner.bin.a, sign * m.inner.bin.b};
        std::string before = rtrim_ws(std::string_view(text).substr(0, m.start));
        std::string after = ltrim_ws(std::string_view(text).substr(m.end));
        size_t last_nl = std::string_view(text).substr(0, m.start).rfind('\n');
        std::string prev_line = rtrim_ws(last_nl == std::string_view::npos
                                             ? std::string_view(text).substr(0, m.start)
                                             : std::string_view(text).substr(last_nl + 1, m.start - (last_nl + 1)));
        bool bad_before = !before.empty() &&
                          std::string_view("*/^-+").find(before.back()) != std::string_view::npos;
        bool bad_after = !after.empty() &&
                         std::string_view("*/^-+(").find(after.front()) != std::string_view::npos;
        if (m.inner.bin.x != frame.x || !lf_valid_factors(frame, ft) ||
            (m.start > 0 && is_ascii_alnum(text[m.start - 1])) ||
            bad_before || (!prev_line.empty() && prev_line.back() == ')') || bad_after) {
            return std::nullopt;
        }
        last = ft;
    }
    return last;
}

std::optional<FactorTriple> lf_explicit_final(std::string_view answer, const Binomial &frame) {
    // Split on \bfinal(?:\s+(?:factored\s+expression|factorization|answer|result))?\s*(?:[:=]|is\b)\s*
    std::string low = ascii_tolower(answer);
    std::vector<size_t> seg_starts;
    std::vector<size_t> seg_ends;
    size_t prev = 0;
    size_t i = 0;
    while (i + 5 <= low.size()) {
        if ((i == 0 || !is_ascii_word(low[i - 1])) && low.substr(i, 5) == "final" &&
            (i + 5 == low.size() || !is_ascii_word(low[i + 5]))) {
            size_t p = i + 5;
            size_t ws = p;
            while (p < low.size() && is_ascii_space(low[p])) ++p;
            if (p > ws) {
                for (std::string_view kw : {"factored expression", "factorization", "answer", "result"}) {
                    if (kw == "factored expression") {
                        if (starts_with(std::string_view(low).substr(p), "factored")) {
                            size_t q = p + 8;
                            size_t w2 = q;
                            while (q < low.size() && is_ascii_space(low[q])) ++q;
                            if (q > w2 && starts_with(std::string_view(low).substr(q), "expression") &&
                                (q + 10 == low.size() || !is_ascii_word(low[q + 10]))) {
                                p = q + 10;
                                break;
                            }
                        }
                    } else if (starts_with(std::string_view(low).substr(p), kw) &&
                               (p + kw.size() == low.size() || !is_ascii_word(low[p + kw.size()]))) {
                        p += kw.size();
                        break;
                    }
                }
            }
            while (p < low.size() && is_ascii_space(low[p])) ++p;
            bool sep = false;
            if (p < low.size() && (low[p] == ':' || low[p] == '=')) {
                ++p;
                sep = true;
            } else if (p + 2 <= low.size() && low.substr(p, 2) == "is" &&
                       (p + 2 == low.size() || !is_ascii_word(low[p + 2]))) {
                p += 2;
                sep = true;
            }
            if (sep) {
                while (p < low.size() && is_ascii_space(low[p])) ++p;
                seg_starts.push_back(prev);
                seg_ends.push_back(i);
                prev = p;
                i = p;
                continue;
            }
        }
        ++i;
    }
    if (seg_starts.empty()) return std::nullopt;
    seg_starts.push_back(prev);
    seg_ends.push_back(answer.size());

    std::optional<FactorTriple> first;
    for (size_t k = 1; k < seg_starts.size(); ++k) {
        auto f = lf_read_factors(answer.substr(seg_starts[k], seg_ends[k] - seg_starts[k]), frame);
        if (!f) return std::nullopt;
        if (!first) first = f;
        else if (!(*f == *first)) return std::nullopt;
    }
    return first;
}

std::optional<FactorTriple> lf_scoped_equality(std::string_view answer, const Binomial &frame) {
    std::string text = lf_clean(answer);
    for (std::string_view m : {"\\(", "\\)", "\\[", "\\]"}) text = replace_all(text, m, "");

    auto is_if_you_meant = [&](size_t pos) -> bool {
        std::string_view rem = std::string_view(text).substr(pos);
        if (rem.size() < 12 || !iequals_ascii(rem.substr(0, 2), "if") || !is_ascii_space(rem[2])) return false;
        size_t p = 2;
        while (p < rem.size() && is_ascii_space(rem[p])) ++p;
        if (rem.size() >= p + 8 && iequals_ascii(rem.substr(p, 7), "instead") && is_ascii_space(rem[p + 7])) {
            p += 7;
            while (p < rem.size() && is_ascii_space(rem[p])) ++p;
        }
        if (rem.size() < p + 4 || !iequals_ascii(rem.substr(p, 3), "you") || !is_ascii_space(rem[p + 3])) return false;
        p += 3;
        while (p < rem.size() && is_ascii_space(rem[p])) ++p;
        return rem.size() >= p + 5 && iequals_ascii(rem.substr(p, 5), "meant") &&
               (rem.size() == p + 5 || !is_ascii_word(rem[p + 5]));
    };

    // Split on (?:\.\s+|\n+)(?=if\s+(?:instead\s+)?you\s+meant\b)
    std::vector<std::string> sections;
    size_t seg = 0;
    for (size_t i = 0; i < text.size();) {
        size_t next = std::string_view::npos;
        if (text[i] == '.' && i + 1 < text.size() && is_ascii_space(text[i + 1])) {
            size_t q = i + 1;
            while (q < text.size() && is_ascii_space(text[q])) ++q;
            if (is_if_you_meant(q)) next = q;
        } else if (text[i] == '\n') {
            size_t q = i + 1;
            while (q < text.size() && text[q] == '\n') ++q;
            if (is_if_you_meant(q)) next = q;
        }
        if (next != std::string_view::npos) {
            sections.push_back(text.substr(seg, i - seg));
            seg = next;
            i = next;
        } else {
            ++i;
        }
    }
    sections.push_back(text.substr(seg));
    if (sections.size() < 2 || sections.size() > 4) return std::nullopt;

    std::string s0 = trim_ws(sections[0]);
    size_t eq = s0.find('=');
    if (eq == std::string::npos) return std::nullopt;
    std::string lhs = trim_ws(std::string_view(s0).substr(0, eq));
    std::string rhs = trim_ws(std::string_view(s0).substr(eq + 1));
    auto orig = match_lf_poly_at(lhs, 0, false);
    if (!orig || orig->end != lhs.size() || orig->bin != frame) return std::nullopt;
    auto observed = lf_read_factors(rhs, frame);
    if (!observed) return std::nullopt;

    for (size_t si = 1; si < sections.size(); ++si) {
        std::string sec = trim_ws(sections[si]);
        if (!sec.empty() && sec.back() == '.') sec = trim_ws(std::string_view(sec).substr(0, sec.size() - 1));
        std::string low = ascii_tolower(sec);
        // Strip leading "if (instead )?you meant "
        size_t p = 2;
        while (p < low.size() && is_ascii_space(low[p])) ++p;
        if (starts_with(std::string_view(low).substr(p), "instead") &&
            p + 7 < low.size() && is_ascii_space(low[p + 7])) {
            p += 7;
            while (p < low.size() && is_ascii_space(low[p])) ++p;
        }
        p += 3; // "you"
        while (p < low.size() && is_ascii_space(low[p])) ++p;
        p += 5; // "meant"
        while (p < low.size() && is_ascii_space(low[p])) ++p;

        // Match mono at p
        auto other = match_lf_poly_at(sec, p, true);
        if (!other) return std::nullopt;
        size_t q = other->end;
        while (q < low.size() && is_ascii_space(low[q])) ++q;
        if (q >= low.size() || low[q] != ',') return std::nullopt;
        ++q;
        while (q < low.size() && is_ascii_space(low[q])) ++q;
        if (starts_with(std::string_view(low).substr(q), "then") &&
            q + 4 < low.size() && is_ascii_space(low[q + 4])) {
            q += 4;
            while (q < low.size() && is_ascii_space(low[q])) ++q;
        }
        bool subj_ok = false;
        for (std::string_view subj : {"that", "it", "this"}) {
            if (starts_with(std::string_view(low).substr(q), subj) &&
                q + subj.size() < low.size() && is_ascii_space(low[q + subj.size()])) {
                q += subj.size();
                while (q < low.size() && is_ascii_space(low[q])) ++q;
                subj_ok = true;
                break;
            }
        }
        if (!subj_ok) return std::nullopt;
        bool verb_ok = false;
        if (starts_with(std::string_view(low).substr(q), "would")) {
            size_t r = q + 5;
            while (r < low.size() && is_ascii_space(low[r])) ++r;
            if (starts_with(std::string_view(low).substr(r), "be") &&
                r + 2 < low.size() && is_ascii_space(low[r + 2])) {
                q = r + 2;
                verb_ok = true;
            }
        } else if (starts_with(std::string_view(low).substr(q), "factors") ||
                   starts_with(std::string_view(low).substr(q), "factor")) {
            size_t r = q + (starts_with(std::string_view(low).substr(q), "factors") ? 7 : 6);
            while (r < low.size() && is_ascii_space(low[r])) ++r;
            if (starts_with(std::string_view(low).substr(r), "as") &&
                r + 2 < low.size() && is_ascii_space(low[r + 2])) {
                q = r + 2;
                verb_ok = true;
            }
        } else if (starts_with(std::string_view(low).substr(q), "is") &&
                   q + 2 < low.size() && is_ascii_space(low[q + 2])) {
            q += 2;
            verb_ok = true;
        }
        if (!verb_ok) return std::nullopt;
        while (q < low.size() && is_ascii_space(low[q])) ++q;

        auto factored = match_lf_form_at(sec, q, true);
        if (!factored) return std::nullopt;
        std::string_view tail = std::string_view(low).substr(factored->end);
        // Optional descriptive tail: ,\s*(?:not\s+)?(?:an?\s+)?(?:(?:common|factor|only|integer|complete|linear|quadratic)[-\s]+)*(?:simplification|factori[sz]ation)
        if (!tail.empty()) {
            size_t t = 0;
            if (tail[t] != ',') return std::nullopt;
            ++t;
            while (t < tail.size() && is_ascii_space(tail[t])) ++t;
            if (starts_with(tail.substr(t), "not") && t + 3 < tail.size() && is_ascii_space(tail[t + 3])) {
                t += 3;
                while (t < tail.size() && is_ascii_space(tail[t])) ++t;
            }
            if (starts_with(tail.substr(t), "an") && t + 2 < tail.size() && is_ascii_space(tail[t + 2])) {
                t += 2;
                while (t < tail.size() && is_ascii_space(tail[t])) ++t;
            } else if (starts_with(tail.substr(t), "a") && t + 1 < tail.size() && is_ascii_space(tail[t + 1])) {
                t += 1;
                while (t < tail.size() && is_ascii_space(tail[t])) ++t;
            }
            while (true) {
                bool adv = false;
                for (std::string_view adj : {"common", "factor", "only", "integer", "complete", "linear", "quadratic"}) {
                    if (starts_with(tail.substr(t), adj) && t + adj.size() < tail.size() &&
                        (tail[t + adj.size()] == '-' || is_ascii_space(tail[t + adj.size()]))) {
                        t += adj.size();
                        while (t < tail.size() && (tail[t] == '-' || is_ascii_space(tail[t]))) ++t;
                        adv = true;
                        break;
                    }
                }
                if (!adv) break;
            }
            std::string_view rem = tail.substr(t);
            if (rem != "simplification" && rem != "factorization" && rem != "factorisation") {
                return std::nullopt;
            }
        }
        if (other->bin.a == frame.a && other->bin.x == frame.x &&
            other->degree == 1 && other->bin.b == frame.b) {
            return std::nullopt;
        }
        __int128 oa = static_cast<__int128>(factored->g) * factored->inner.bin.a;
        __int128 ob = static_cast<__int128>(factored->g) * factored->inner.bin.b;
        if (oa != other->bin.a || factored->inner.bin.x != other->bin.x ||
            factored->inner.degree != other->degree || ob != other->bin.b) {
            return std::nullopt;
        }
    }
    return observed;
}

std::optional<FactorTriple> lf_certified_factors(std::string_view answer, const Binomial &frame) {
    for (std::string_view kw : {"if", "assuming", "unless", "instead", "perhaps"}) {
        if (has_word_ci(answer, kw)) return lf_scoped_equality(answer, frame);
    }
    std::string cleaned = lf_clean(answer);
    // Check every non-overlapping POLYNOMIAL\s*=\s*(?=[+-]?\d+\s*\()
    for (size_t i = 0; i < cleaned.size();) {
        bool matched_eq = false;
        if (auto m = match_lf_poly_at(cleaned, i, false)) {
            size_t p = m->end;
            while (p < cleaned.size() && is_ascii_space(cleaned[p])) ++p;
            if (p < cleaned.size() && cleaned[p] == '=') {
                ++p;
                while (p < cleaned.size() && is_ascii_space(cleaned[p])) ++p;
                size_t eq_end = p;
                if (p < cleaned.size() && (cleaned[p] == '+' || cleaned[p] == '-')) ++p;
                size_t ds = p;
                while (p < cleaned.size() && is_ascii_digit(cleaned[p])) ++p;
                if (p > ds) {
                    while (p < cleaned.size() && is_ascii_space(cleaned[p])) ++p;
                    if (p < cleaned.size() && cleaned[p] == '(') {
                        if (m->bin != frame) return std::nullopt;
                        i = eq_end;
                        matched_eq = true;
                    }
                }
            }
        }
        if (!matched_eq) ++i;
    }
    return lf_read_factors(answer, frame);
}

json lf_program(std::string_view divisor, std::string_view ordering) {
    if (divisor != "gcd(a,b)" || ordering != "(g,a/g,b/g)") {
        throw ValueError("The divisor or quotient ordering cannot produce a primitive equivalent binomial.");
    }
    return json{
        {"schema", kGroundedDagSchema},
        {"nodes", json::array({
            {{"op", "linear_coefficient"}, {"inputs", json::array()}},
            {{"op", "constant_term"}, {"inputs", json::array()}},
            {{"op", "integer_gcd"}, {"inputs", json::array({0, 1})}},
            {{"op", "exact_quotient"}, {"inputs", json::array({0, 2})}},
            {{"op", "exact_quotient"}, {"inputs", json::array({1, 2})}},
            {{"op", "factor_form"}, {"inputs", json::array({2, 3, 4})}},
        })},
        {"output", 5},
    };
}

std::string lf_render_form(const Binomial &frame, const FactorTriple &f) {
    std::string term = (f.left == -1 ? "-" : f.left == 1 ? "" : std::to_string(f.left));
    term.push_back(frame.x);
    std::string inner = term + (f.right > 0 ? " + " : " - ") + std::to_string(std::llabs(f.right));
    if (f.g == 1) return inner;
    return std::to_string(f.g) + "(" + inner + ")";
}

std::string lf_execute(const json &graph, const Binomial &frame, json *trace_out = nullptr) {
    if (graph != lf_program("gcd(a,b)", "(g,a/g,b/g)")) {
        throw ValueError("Unqualified integer factor graph");
    }
    std::vector<int64_t> scalars(5, 0);
    FactorTriple out_triple{};
    const auto &nodes = graph["nodes"];
    for (size_t idx = 0; idx < nodes.size(); ++idx) {
        std::string op = nodes[idx]["op"].get<std::string>();
        const auto &in_idx = nodes[idx]["inputs"];
        json iv = json::array();
        json ov;
        if (op == "linear_coefficient") {
            scalars[idx] = frame.a;
            ov = scalars[idx];
        } else if (op == "constant_term") {
            scalars[idx] = frame.b;
            ov = scalars[idx];
        } else if (op == "integer_gcd") {
            int64_t x = scalars[in_idx[0].get<size_t>()];
            int64_t y = scalars[in_idx[1].get<size_t>()];
            iv = json::array({x, y});
            scalars[idx] = std::gcd(std::llabs(x), std::llabs(y));
            ov = scalars[idx];
        } else if (op == "exact_quotient") {
            int64_t x = scalars[in_idx[0].get<size_t>()];
            int64_t y = scalars[in_idx[1].get<size_t>()];
            iv = json::array({x, y});
            if (y == 0 || x % y != 0) throw ValueError("Factor leaves a remainder");
            scalars[idx] = x / y;
            ov = scalars[idx];
        } else {
            int64_t g = scalars[in_idx[0].get<size_t>()];
            int64_t l = scalars[in_idx[1].get<size_t>()];
            int64_t r = scalars[in_idx[2].get<size_t>()];
            iv = json::array({g, l, r});
            out_triple = {g, l, r};
            ov = iv;
        }
        if (trace_out) {
            trace_out->push_back({
                {"stage", "node_" + std::to_string(idx)},
                {"label", op},
                {"status", "ok"},
                {"details", {
                    {"node", idx},
                    {"operation", op},
                    {"operand_nodes", in_idx},
                    {"input_value", iv},
                    {"output_value", ov},
                }},
            });
        }
    }
    if (!lf_valid_factors(frame, out_triple)) {
        throw ValueError("Expansion disagrees with the source or has nonprimitive cofactors.");
    }
    return lf_render_form(frame, out_triple);
}

/* Candidate evaluation over BigRat triples for DIVISORS x ORDERINGS */
constexpr std::array<const char *, 4> kLfDivisors = {"abs(a)", "abs(b)", "gcd(a,b)", "lcm(a,b)"};
constexpr std::array<const char *, 4> kLfOrderings = {"(g,b/g,a/g)", "(g,a/g,b/g)", "(g,a*g,b*g)", "(g,a/g,b)"};

std::vector<std::pair<std::string, std::string>> lf_consistent(
    const std::vector<std::pair<std::string, std::string>> &cands,
    const Binomial &frame, const FactorTriple &obs) {
    BigInt A(frame.a), B(frame.b);
    BigRat og(obs.g), ol(obs.left), orr(obs.right);
    std::vector<std::pair<std::string, std::string>> out;
    for (const auto &[div, ord] : cands) {
        BigInt g;
        if (div == "abs(a)") g = A.abs();
        else if (div == "abs(b)") g = B.abs();
        else if (div == "gcd(a,b)") g = BigInt::gcd(A, B);
        else g = BigInt::lcm(A, B);
        if (g.is_zero()) continue;
        BigRat rg(g, BigInt(1)), ra(A, BigInt(1)), rb(B, BigInt(1));
        BigRat c0 = rg, c1, c2;
        if (ord == "(g,b/g,a/g)") { c1 = rb / rg; c2 = ra / rg; }
        else if (ord == "(g,a/g,b/g)") { c1 = ra / rg; c2 = rb / rg; }
        else if (ord == "(g,a*g,b*g)") { c1 = ra * rg; c2 = rb * rg; }
        else { c1 = ra / rg; c2 = rb; }
        if (c0 == og && c1 == ol && c2 == orr) out.emplace_back(div, ord);
    }
    return out;
}

/* Exact port of moc_scalar_relation.source_claim(text, expected) for component checks */
bool scalar_source_claim(std::string_view text, int64_t expected_int) {
    if (utf8_length(text) > 8000) return false;
    for (std::string_view h : {"maybe", "approximately", "not enough", "could be", "instead", "either"}) {
        if (has_word_ci(text, h)) return false;
    }
    std::string cleaned(text);
    cleaned = replace_all(cleaned, "\\|", "\xe2\x80\x96");
    cleaned = replace_all(cleaned, "||", "\xe2\x80\x96");
    cleaned = replace_all(cleaned, "\\cdot", "\xc2\xb7");
    cleaned = replace_all(cleaned, "$", "");
    cleaned = replace_all(cleaned, "**", "");
    for (std::string_view m : {"\\[", "\\]", "\\(", "\\)"}) cleaned = replace_all(cleaned, m, "");
    // Unwrap \boxed{num}
    {
        size_t pos = 0;
        while ((pos = cleaned.find("\\boxed{", pos)) != std::string::npos) {
            size_t close = cleaned.find('}', pos + 7);
            if (close == std::string::npos) break;
            std::string inner = cleaned.substr(pos + 7, close - (pos + 7));
            cleaned.replace(pos, close - pos + 1, inner);
            pos += inner.size();
        }
    }
    cleaned = trim_ws(cleaned);
    BigRat exp(expected_int);

    auto read_signed_num = [](std::string_view s, size_t pos, size_t &end_out, std::string &num_out) -> bool {
        size_t p = pos;
        if (p < s.size() && (s[p] == '+' || s[p] == '-')) ++p;
        size_t ds = p;
        while (p < s.size() && is_ascii_digit(s[p]) && (p - ds) < 18) ++p;
        if (p == ds) return false;
        if (p + 1 < s.size() && s[p] == '.' && is_ascii_digit(s[p + 1])) {
            ++p;
            size_t fs = p;
            while (p < s.size() && is_ascii_digit(s[p]) && (p - fs) < 12) ++p;
        }
        end_out = p;
        num_out.assign(s.substr(pos, p - pos));
        return true;
    };

    // Check ending number: (?:=|:\s*|\bis\s+|^)\s*([-+]?\d+(?:\.\d+)?)\s*[.!]?\s*$
    std::string_view sv = cleaned;
    while (!sv.empty() && is_ascii_space(sv.back())) sv.remove_suffix(1);
    if (!sv.empty() && (sv.back() == '.' || sv.back() == '!')) sv.remove_suffix(1);
    while (!sv.empty() && is_ascii_space(sv.back())) sv.remove_suffix(1);
    size_t nend = sv.size();
    size_t nstart = nend;
    while (nstart > 0 && (is_ascii_digit(sv[nstart - 1]) || sv[nstart - 1] == '.')) --nstart;
    if (nstart > 0 && (sv[nstart - 1] == '+' || sv[nstart - 1] == '-')) --nstart;
    size_t check_end = 0;
    std::string end_num;
    if (!read_signed_num(sv, nstart, check_end, end_num) || check_end != nend) return false;
    std::string_view before_end = rtrim_ws(sv.substr(0, nstart));
    bool lead_ok = before_end.empty() || before_end.back() == '=' || before_end.back() == ':' ||
                   (before_end.size() >= 2 && iequals_ascii(before_end.substr(before_end.size() - 2), "is") &&
                    (before_end.size() == 2 || !is_ascii_word(before_end[before_end.size() - 3])));
    if (!lead_ok || BigRat::parse(end_num) != exp) return false;

    // Check all inline claims: (?:=|\b(?:answer|result|value)(?:\s+is)?)\s*NUM
    for (size_t i = 0; i < cleaned.size(); ++i) {
        size_t after = std::string_view::npos;
        if (cleaned[i] == '=') {
            after = i + 1;
        } else if (i == 0 || !is_ascii_word(cleaned[i - 1])) {
            for (std::string_view kw : {"answer", "result", "value"}) {
                if (i + kw.size() <= cleaned.size() &&
                    iequals_ascii(std::string_view(cleaned).substr(i, kw.size()), kw) &&
                    (i + kw.size() == cleaned.size() || !is_ascii_word(cleaned[i + kw.size()]))) {
                    size_t q = i + kw.size();
                    size_t ws = q;
                    while (q < cleaned.size() && is_ascii_space(cleaned[q])) ++q;
                    if (q > ws && q + 2 <= cleaned.size() &&
                        iequals_ascii(std::string_view(cleaned).substr(q, 2), "is") &&
                        (q + 2 == cleaned.size() || !is_ascii_word(cleaned[q + 2]))) {
                        after = q + 2;
                    } else {
                        after = i + kw.size();
                    }
                    break;
                }
            }
        }
        if (after != std::string_view::npos) {
            size_t q = after;
            while (q < cleaned.size() && is_ascii_space(cleaned[q])) ++q;
            size_t e = 0;
            std::string num;
            if (read_signed_num(cleaned, q, e, num)) {
                size_t a2 = e;
                while (a2 < cleaned.size() && is_ascii_space(cleaned[a2])) ++a2;
                bool trail_op = (a2 < cleaned.size() &&
                                 (is_ascii_digit(cleaned[a2]) ||
                                  std::string_view("+*^=/-").find(cleaned[a2]) != std::string_view::npos ||
                                  starts_with(std::string_view(cleaned).substr(a2), "\xe2\x88\x92")));
                bool term_ok = (e == cleaned.size() || is_ascii_space(cleaned[e]) ||
                                (std::string_view(".,!;").find(cleaned[e]) != std::string_view::npos &&
                                 (e + 1 == cleaned.size() || is_ascii_space(cleaned[e + 1]))));
                if (!trail_op && term_ok) {
                    if (BigRat::parse(num) != exp) return false;
                }
            }
        }
    }
    return true;
}

bool lf_independent_receipt(const json &receipt, const json &source, const json &previous) {
    if (!receipt.is_object()) return false;
    std::string rid = receipt.value("id", "");
    if (rid.empty() || rid == source.value("teacher_id", "")) return false;
    for (const auto &w : previous) {
        if (w.value("id", "") == rid) return false;
    }
    if (receipt.value("finish_reason", "") != "eos") return false;
    std::string rdump = receipt.dump();
    if (anpm_teacher_valid_meter(rdump.c_str()) != 1) return false;
    if (receipt.value("teacher_adapter", "") != source.value("teacher_adapter", "native")) return false;
    if (source.contains("teacher_identity") && !source["teacher_identity"].is_null() &&
        source["teacher_identity"] != receipt.value("teacher_identity", json(nullptr))) {
        return false;
    }
    return true;
}

std::optional<json> lf_prior_ordinary_probe(const fs::path &store_dir, const json &item,
                                            const std::string &prompt) {
    std::string origin = item.value("review_of", "");
    if (origin.empty()) return std::nullopt;
    for (std::string_view ver : {"integer-linear-factor-review-v5", "integer-linear-factor-review-v4"}) {
        std::string key = std::string(ver) + "/" + origin;
        std::string msg = std::string("request") + std::string(1, '\0') + key;
        std::string digest = sha256_hex(msg);
        fs::path path = store_dir / "router-teaching-v1" / "done" / (digest + ".json");
        std::error_code ec;
        if (!fs::is_regular_file(path, ec)) continue;
        Bytes raw = read_file_bytes(path);
        json row = json::parse(raw.begin(), raw.end());
        if (row.value("review_of", "") != origin || row.value("review_key", "") != key ||
            row.value("teacher_id", "") != item.value("teacher_id", "") ||
            row.value("prompt", "") != item.value("prompt", "")) {
            continue;
        }
        std::vector<json> matches;
        if (row.contains("quantity_probes") && row["quantity_probes"].is_array()) {
            for (const auto &p : row["quantity_probes"]) {
                if (p.value("prompt", "") == prompt) matches.push_back(p);
            }
        }
        if (matches.size() == 1) {
            json out = matches[0];
            if (!out.contains("reused_from_review")) out["reused_from_review"] = row.at("id");
            return out;
        }
    }
    return std::nullopt;
}

/* ============================================================================
 * Goods Apps (moc_goods_apps.py)
 * ============================================================================ */

json goods_context(std::string_view kind) {
    if (kind == "math") {
        return {{"domain", "basic_math"}, {"operation", "extend_units"}, {"policy", "typed-component-v1"}};
    }
    if (kind == "economics") {
        return {{"domain", "basic_economics"}, {"operation", "exclusive_transaction_levy"}, {"policy", "typed-component-v1"}};
    }
    if (kind == "python") {
        return {{"domain", "python_coding"}, {"operation", "positional_integer_cli"}, {"policy", "typed-component-v1"}};
    }
    throw ValueError("Unknown goods component kind: " + std::string(kind));
}

std::string goods_identifier(std::string_view kind) {
    return contract_id_hex(goods_context(kind));
}

std::optional<std::string> goods_subject_cpp(std::string_view prompt) {
    std::string low = trim_ws(ascii_tolower(prompt));
    bool starts_verb = false;
    for (std::string_view v : {"teach", "explain", "learn", "show"}) {
        if (starts_with(low, v) && (low.size() == v.size() || !is_ascii_word(low[v.size()]))) {
            starts_verb = true;
            break;
        }
    }
    if (!starts_verb) return std::nullopt;
    if (low.find("def extend(") != std::string::npos &&
        (has_word_ci(low, "unit") || has_word_ci(low, "quantity"))) {
        return "math";
    }
    if (low.find("def levy(") != std::string::npos &&
        low.find("basis points") != std::string::npos &&
        low.find("tax-exclusive") != std::string::npos) {
        return "economics";
    }
    if (low.find("python") != std::string::npos &&
        low.find("positional") != std::string::npos &&
        low.find("command-line") != std::string::npos &&
        low.find("nonnegative") != std::string::npos &&
        (has_word_ci(low, "procedure") || has_word_ci(low, "skill") || has_word_ci(low, "method"))) {
        return "python";
    }
    return std::nullopt;
}

bool valid_good_label(std::string_view s) {
    // [a-z]+(?: [a-z]+){0,2}
    if (s.empty()) return false;
    int words = 0;
    size_t i = 0;
    while (i < s.size()) {
        if (!(s[i] >= 'a' && s[i] <= 'z')) return false;
        while (i < s.size() && s[i] >= 'a' && s[i] <= 'z') ++i;
        ++words;
        if (words > 3) return false;
        if (i < s.size()) {
            if (s[i] != ' ') return false;
            ++i;
            if (i == s.size()) return false;
        }
    }
    return words >= 1 && words <= 3;
}

struct GoodsSpec {
    std::string good;
    std::optional<int64_t> rate;
    std::vector<std::string> outputs;
};

void validate_goods_spec(const GoodsSpec &sp) {
    if (!valid_good_label(sp.good)) throw ValueError("Invalid product label");
    if (sp.rate && (*sp.rate < 0 || *sp.rate > 10000)) throw ValueError("Rate outside the verified interval");
    if (sp.outputs.empty()) throw ValueError("Invalid or duplicated output port");
    std::set<std::string> seen;
    for (const auto &o : sp.outputs) {
        if (o != "subtotal" && o != "tax" && o != "total") {
            throw ValueError("Invalid or duplicated output port");
        }
        if (!seen.insert(o).second) throw ValueError("Invalid or duplicated output port");
    }
}

/* Match regex with a single '.' wildcard between two fixed parts (e.g. command.line, per.item) */
bool has_word_dot_ci(std::string_view text, std::string_view left, std::string_view right) {
    size_t total = left.size() + 1 + right.size();
    if (text.size() < total) return false;
    for (size_t i = 0; i + total <= text.size(); ++i) {
        if (iequals_ascii(text.substr(i, left.size()), left) &&
            text[i + left.size()] != '\n' &&
            iequals_ascii(text.substr(i + left.size() + 1, right.size()), right)) {
            bool lb = (i == 0) || !is_ascii_word(text[i - 1]);
            bool rb = (i + total == text.size()) || !is_ascii_word(text[i + total]);
            if (lb && rb) return true;
        }
    }
    return false;
}

std::pair<std::optional<GoodsSpec>, std::optional<std::string>> goods_bind_cpp(std::string_view prompt) {
    std::string low = strip_chars(collapse_ws(ascii_tolower(prompt)), " .?");
    bool starts_build = false;
    for (std::string_view v : {"build", "make", "create", "write", "generate", "produce", "design"}) {
        if (starts_with(low, v) && (low.size() == v.size() || !is_ascii_word(low[v.size()]))) {
            starts_build = true;
            break;
        }
    }
    if (!starts_build || !has_word_ci(low, "python") ||
        !(has_word_ci(low, "cli") || has_word_dot_ci(low, "command", "line")) ||
        !(has_word_ci(low, "tax") || has_word_ci(low, "levy"))) {
        return {std::nullopt, std::nullopt};
    }
    auto fail = [](const char *r) -> std::pair<std::optional<GoodsSpec>, std::optional<std::string>> {
        return {std::nullopt, std::string(r)};
    };
    static const std::array<std::string_view, 16> kBlockedWords = {
        "included", "inclusive", "voucher", "discount", "multiple", "separate",
        "each individual", "jurisdiction", "actual", "today", "current",
        "threshold", "band", "refund", "gui", "web",
    };
    for (auto w : kBlockedWords) {
        if (has_word_ci(low, w)) {
            return fail("This request specifies a tax, application, or rounding policy outside the learned contract.");
        }
    }
    if (has_word_prefix_ci(low, "exempt") || has_word_prefix_ci(low, "banker") ||
        has_word_dot_ci(low, "per", "item") || has_word_dot_ci(low, "per", "piece")) {
        return fail("This request specifies a tax, application, or rounding policy outside the learned contract.");
    }

    // Split on (?<=[a-z])\.\s+
    std::vector<std::string> pieces;
    size_t seg = 0;
    for (size_t i = 0; i < low.size(); ++i) {
        if (low[i] == '.' && i > 0 && (low[i - 1] >= 'a' && low[i - 1] <= 'z') &&
            i + 1 < low.size() && is_ascii_space(low[i + 1])) {
            pieces.push_back(trim_ws(std::string_view(low).substr(seg, i - seg)));
            size_t q = i + 1;
            while (q < low.size() && is_ascii_space(low[q])) ++q;
            seg = q;
            i = q - 1;
        }
    }
    pieces.push_back(trim_ws(std::string_view(low).substr(seg)));

    // Opening: (?:build|make|create|write|generate|produce|design) (?:a |an )?python (?:cli(?: app)?|command.line (?:app|tool|program)) for ([a-z]+(?: [a-z]+){0,2}) sales(?: with (.+))?
    std::string good;
    std::optional<std::string> policy;
    {
        std::string_view s = pieces[0];
        size_t p = 0;
        for (std::string_view v : {"build ", "make ", "create ", "write ", "generate ", "produce ", "design "}) {
            if (starts_with(s, v)) { p = v.size(); break; }
        }
        if (p == 0) return fail("Could not bind the goods application and price convention.");
        if (starts_with(s.substr(p), "a ")) p += 2;
        else if (starts_with(s.substr(p), "an ")) p += 3;
        if (!starts_with(s.substr(p), "python ")) {
            return fail("Could not bind the goods application and price convention.");
        }
        p += 7;
        bool kind_ok = false;
        if (starts_with(s.substr(p), "cli app for ")) { p += 12; kind_ok = true; }
        else if (starts_with(s.substr(p), "cli for ")) { p += 8; kind_ok = true; }
        else if (starts_with(s.substr(p), "command") && p + 12 < s.size() &&
                 starts_with(s.substr(p + 8), "line ")) {
            size_t q = p + 13;
            for (std::string_view t : {"app for ", "tool for ", "program for "}) {
                if (starts_with(s.substr(q), t)) { p = q + t.size(); kind_ok = true; break; }
            }
        }
        if (!kind_ok) return fail("Could not bind the goods application and price convention.");
        size_t sales_pos = s.find(" sales", p);
        if (sales_pos == std::string_view::npos) {
            return fail("Could not bind the goods application and price convention.");
        }
        good = std::string(s.substr(p, sales_pos - p));
        if (!valid_good_label(good)) {
            return fail("Could not bind the goods application and price convention.");
        }
        size_t after_sales = sales_pos + 6;
        if (after_sales < s.size()) {
            if (!starts_with(s.substr(after_sales), " with ") || after_sales + 6 >= s.size()) {
                return fail("Could not bind the goods application and price convention.");
            }
            policy = std::string(s.substr(after_sales + 6));
        }
    }

    std::optional<int64_t> rate;
    if (policy) {
        // (?:a |an )?(?:fictional |made.up |hypothetical )?(\d{1,3}(?:\.\d{1,2})?)% (?:add.on (?:sales )?tax|tax on the (?:pre.tax|tax.exclusive) price)
        std::string_view s = *policy;
        size_t p = 0;
        if (starts_with(s, "a ")) p = 2;
        else if (starts_with(s, "an ")) p = 3;
        if (starts_with(s.substr(p), "fictional ")) p += 10;
        else if (starts_with(s.substr(p), "hypothetical ")) p += 13;
        else if (starts_with(s.substr(p), "made") && p + 8 <= s.size() && starts_with(s.substr(p + 5), "up ")) p += 8;

        size_t ns = p;
        size_t ic = 0;
        while (p < s.size() && is_ascii_digit(s[p]) && ic < 3) { ++p; ++ic; }
        if (ic == 0) return fail("Provide a fictional tax-exclusive rate or request a rate input.");
        if (p < s.size() && s[p] == '.') {
            size_t fp = p + 1;
            size_t fc = 0;
            while (fp < s.size() && is_ascii_digit(s[fp]) && fc < 2) { ++fp; ++fc; }
            if (fc == 0) return fail("Provide a fictional tax-exclusive rate or request a rate input.");
            p = fp;
        }
        std::string num(s.substr(ns, p - ns));
        if (!starts_with(s.substr(p), "% ")) {
            return fail("Provide a fictional tax-exclusive rate or request a rate input.");
        }
        std::string_view tail = s.substr(p + 2);
        bool tail_ok = false;
        if (starts_with(tail, "add") && tail.size() >= 7 && starts_with(tail.substr(4), "on ")) {
            std::string_view t2 = tail.substr(7);
            if (t2 == "tax" || t2 == "sales tax") tail_ok = true;
        } else if (starts_with(tail, "tax on the ") && ends_with(tail, " price")) {
            std::string_view mid = tail.substr(11, tail.size() - 11 - 6);
            if ((mid.size() == 7 && starts_with(mid, "pre") && ends_with(mid, "tax")) ||
                (mid.size() == 13 && starts_with(mid, "tax") && ends_with(mid, "exclusive"))) {
                tail_ok = true;
            }
        }
        if (!tail_ok) return fail("Provide a fictional tax-exclusive rate or request a rate input.");
        BigRat bps = BigRat::parse(num) * BigRat(100);
        int64_t r = bps.num.to_i64();
        if (r > 10000) return fail("This rate exceeds the verified component range of 10,000 basis points.");
        rate = r;
    }

    std::vector<std::string> out;
    bool has_inputs = false;
    bool has_rounding = false;
    bool exclusive = policy.has_value();

    for (size_t ci = 1; ci < pieces.size(); ++ci) {
        std::string_view cl = pieces[ci];
        // 1. (?:prices|unit prices) (?:exclude tax|are tax.exclusive)
        bool is_excl = false;
        for (std::string_view subj : {"prices ", "unit prices "}) {
            if (starts_with(cl, subj)) {
                std::string_view r = cl.substr(subj.size());
                if (r == "exclude tax" || (r.size() == 17 && starts_with(r, "are tax") && ends_with(r, "exclusive"))) {
                    is_excl = true;
                }
            }
        }
        if (is_excl) { exclusive = true; continue; }

        // 2. rounding
        bool is_round = false;
        if (starts_with(cl, "use half") && cl.size() == 37 && ends_with(cl, "up cent rounding on the line")) {
            is_round = true;
        } else if (starts_with(cl, "round ")) {
            size_t p = 6;
            if (starts_with(cl.substr(p), "the ")) p += 4;
            if (starts_with(cl.substr(p), "line ")) p += 5;
            if (starts_with(cl.substr(p), "tax ")) {
                p += 4;
                if (starts_with(cl.substr(p), "once ")) p += 5;
                if (starts_with(cl.substr(p), "on the line ")) p += 12;
                std::string_view r = cl.substr(p);
                if (r == "to the nearest cent half up" || r == "to the nearest cent, half up" ||
                    (r.size() == 16 && starts_with(r, "half") && ends_with(r, "up to cents"))) {
                    is_round = true;
                }
            }
        }
        if (is_round) { has_rounding = true; continue; }

        // 3 & 4. inputs
        size_t in_after = std::string_view::npos;
        for (std::string_view lead : {"the user enters ", "take ", "accept ", "read "}) {
            if (starts_with(cl, lead)) { in_after = lead.size(); break; }
        }
        if (in_after != std::string_view::npos) {
            size_t p = in_after;
            if (starts_with(cl.substr(p), "a ")) p += 2;
            if (starts_with(cl.substr(p), "unit price in cents")) {
                std::string_view r = cl.substr(p + 19);
                if (r == " and quantity" || r == " and a quantity") {
                    if (has_inputs || !rate) return fail("Conflicting or missing rate input declaration.");
                    has_inputs = true;
                    continue;
                }
                if (starts_with(r, ", ")) {
                    size_t q = 2;
                    if (starts_with(r.substr(q), "a ")) q += 2;
                    if (starts_with(r.substr(q), "quantity")) {
                        q += 8;
                        if (q < r.size() && r[q] == ',') ++q;
                        if (starts_with(r.substr(q), " and ")) {
                            q += 5;
                            if (starts_with(r.substr(q), "a ")) q += 2;
                            if (starts_with(r.substr(q), "user") && q + 14 <= r.size() &&
                                starts_with(r.substr(q + 5), "supplied ")) {
                                q += 14;
                            }
                            if (starts_with(r.substr(q), "tax ")) q += 4;
                            if (r.substr(q) == "rate in basis points") {
                                if (has_inputs || rate) {
                                    return fail("The requested rate is both fixed and user-supplied.");
                                }
                                has_inputs = true;
                                continue;
                            }
                        }
                    }
                }
            }
        }

        // 5. outputs: (?:show|output|print|display) ((?:subtotal|tax|total)(?:(?:,? (?:then |and )?|,)(?:subtotal|tax|total)){0,2})(?:,? in that order)?
        size_t out_after = std::string_view::npos;
        for (std::string_view v : {"show ", "output ", "print ", "display "}) {
            if (starts_with(cl, v)) { out_after = v.size(); break; }
        }
        if (out_after != std::string_view::npos && out.empty()) {
            std::string_view rest = cl.substr(out_after);
            if (ends_with(rest, ", in that order")) rest.remove_suffix(15);
            else if (ends_with(rest, " in that order")) rest.remove_suffix(14);
            std::vector<std::string> roles;
            size_t p = 0;
            bool ok_list = false;
            auto match_role = [&](size_t &pos, std::string &r_out) -> bool {
                for (std::string_view nm : {"subtotal", "total", "tax"}) {
                    if (starts_with(rest.substr(pos), nm)) {
                        r_out = std::string(nm);
                        pos += nm.size();
                        return true;
                    }
                }
                return false;
            };
            std::string first_r;
            if (match_role(p, first_r)) {
                roles.push_back(first_r);
                ok_list = true;
                for (int k = 0; k < 2 && p < rest.size(); ++k) {
                    if (rest[p] == ',') {
                        ++p;
                        if (p < rest.size() && rest[p] == ' ') {
                            ++p;
                            if (starts_with(rest.substr(p), "then ")) p += 5;
                            else if (starts_with(rest.substr(p), "and ")) p += 4;
                        }
                    } else if (rest[p] == ' ') {
                        ++p;
                        if (starts_with(rest.substr(p), "then ")) p += 5;
                        else if (starts_with(rest.substr(p), "and ")) p += 4;
                    } else {
                        ok_list = false;
                        break;
                    }
                    std::string next_r;
                    if (!match_role(p, next_r)) { ok_list = false; break; }
                    roles.push_back(next_r);
                }
                if (p != rest.size()) ok_list = false;
            }
            if (ok_list) {
                std::set<std::string> u(roles.begin(), roles.end());
                if (u.size() != roles.size()) return fail("Repeated output role.");
                out = std::move(roles);
                continue;
            }
        }
        return fail("An instruction in the application specification could not be bound.");
    }

    bool has_tax_or_total = std::find(out.begin(), out.end(), "tax") != out.end() ||
                            std::find(out.begin(), out.end(), "total") != out.end();
    if (!(has_inputs && has_rounding && exclusive && !out.empty() && has_tax_or_total)) {
        return fail("Specify inputs, a tax-exclusive rate, half-up line rounding, and the requested outputs.");
    }
    GoodsSpec sp{good, rate, out};
    validate_goods_spec(sp);
    return {sp, std::nullopt};
}

std::string py_string_tuple_repr(const std::vector<std::string> &items) {
    std::string out = "(";
    for (size_t i = 0; i < items.size(); ++i) {
        if (i > 0) out += ", ";
        out.push_back('\'');
        out += items[i];
        out.push_back('\'');
    }
    if (items.size() == 1) out.push_back(',');
    out.push_back(')');
    return out;
}

} // namespace

} // namespace anpm::retail

/* ============================================================================
 * C ABI Exports (src/fixed_linear_goods.cpp)
 * ============================================================================ */

using namespace anpm::retail;

extern "C" {

int anpm_fixed_price_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !prompt || !json_out) {
        set_error("Invalid arguments to anpm_fixed_price_serve");
        return -1;
    }
    try {
        auto parsed = fixed_price_parse(prompt);
        if (!parsed) return 0;
        StoreHandle store(store_path);
        auto rec = store_lookup_execution(store.handle, parsed->guard);
        if (!rec) return 0;
        int64_t p = 0, value = 0;
        uint8_t idx = 0, k = 0;
        json program;
        try {
            const auto &prog = rec->at("program");
            if (!prog.is_array() || prog.size() != 2 || !prog[0].is_string() || !prog[1].is_string()) {
                return 0;
            }
            std::string tag = prog[0].get<std::string>();
            std::string code = prog[1].get<std::string>();
            Bytes cb;
            if (tag != kFixedVersion || code.size() != 4 || !from_hex(code, cb) || cb.size() != 2) {
                return 0;
            }
            idx = cb[0];
            k = cb[1];
            if (idx >= parsed->words.size() || !(k > 1 && k < 100)) return 0;
            p = std::stoll(parsed->price.text);
            auto [v, gprog] = calculate_both(p, k, store.handle);
            value = v;
            program = std::move(gprog);
        } catch (const std::exception &) {
            return 0;
        }
        std::string source = contract_id_hex(parsed->guard);
        json roles = {{"known_price", p}, {"multiplier", static_cast<int>(k)}};
        json out = {
            {"route", "moc"},
            {"accepted", true},
            {"variant", "learned_fixed_factor"},
            {"answer", "$" + std::to_string(value) + ".00"},
            {"prompt_rows", 0},
            {"decode_rows", 0},
            {"bindings", roles},
            {"program", program},
            {"contract", parsed->guard},
            {"contract_id", source},
            {"stage", {
                {"roles", roles},
                {"locations", json::array({
                    json::array({parsed->price.start, parsed->price.end}),
                    json::array({parsed->words[idx].start, parsed->words[idx].end}),
                })},
                {"output", value},
                {"second_price", p * static_cast<int64_t>(k)},
                {"graph_contract_id", contract_id_hex(fixed_both_contract())},
                {"reader_contract_id", source},
                {"result_cents", 100 * value},
            }},
        };
        *json_out = dup_string(out.dump());
        if (!*json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_fixed_price_teach(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !req_json || !json_out) {
        set_error("Invalid arguments to anpm_fixed_price_teach");
        return -1;
    }
    try {
        json req = json::parse(req_json);
        if (!req.is_object()) { set_error("req_json must be a JSON object"); return -1; }
        const json &item = req.contains("item") ? req["item"] : req;
        std::string guess = req.value("guess", "basic_economics");
        if (item.value("image_present", false) ||
            item.value("teacher_finish", "") != "eos" ||
            item.value("teacher_id", "").empty() ||
            (guess != "basic_math" && guess != "basic_economics" &&
             guess != "integer_expression" && guess != "retail")) {
            return 0;
        }
        std::string q = item.value("prompt", "");
        auto parsed = fixed_price_parse(q);
        if (!parsed) return 0;
        StoreHandle store(store_path);
        if (!store_lookup_execution(store.handle, fixed_both_contract())) return 0;
        if (store_lookup_execution(store.handle, parsed->guard)) return 0;

        json conf = current_teacher_config(req);
        if (item.value("teacher_adapter", conf.value("adapter", "")) != conf.value("adapter", "")) {
            return 0;
        }
        if (item.contains("teacher_identity") && !item["teacher_identity"].is_null() &&
            item["teacher_identity"] != conf) {
            return 0;
        }
        std::string tans = item.value("teacher_answer", "");
        auto source = two_port_money_claim(tans);
        int64_t p = std::stoll(parsed->price.text);
        if (!source || (*source % p) != 0) return 0;
        int64_t k = (*source / p) - 1;
        if (!(k > 1 && k < 100)) return 0;

        fs::path store_dir(store_path);
        fs::path folder = store_dir / kTwoPortVersion / contract_id_hex(conf) / sha256_hex(q);
        ensure_dir_synced(folder);
        FileLock lock(folder.parent_path() / "qualify.lock");

        const json *pre = (req.contains("precomputed") && req["precomputed"].is_object())
                              ? &req["precomputed"]
                              : nullptr;
        try {
            json id_schema = {
                {"type", "object"},
                {"properties", {
                    {"task", {{"type", "string"}, {"enum", json::array({"BOTH", "OTHER"})}}},
                    {"first", {{"type", "string"}}},
                    {"second", {{"type", "string"}}},
                }},
                {"required", json::array({"task", "first", "second"})},
                {"additionalProperties", false},
            };
            auto [uid, plan] = fixed_call_structured(
                folder, "identify",
                "Identify the problem. BOTH means there are just two distinct objects. One exact price is given. "
                "The other costs exactly a given multiplier times that price. The question asks "
                "for the sum for one of each. Quantity of identical copies, a comparison asking for the difference, "
                "additional conditions or any uncertainty require OTHER. Give the exact known price in dollars then the "
                "multiplier as bare numerical strings.",
                q, id_schema, conf, pre);
            json expected_plan = {{"task", "BOTH"}, {"first", std::to_string(p)}, {"second", std::to_string(k)}};
            if (plan != expected_plan) return 0;

            json q_schema = {
                {"type", "object"},
                {"properties", {{"word", {{"type", "string"}}}, {"value", {{"type", "string"}}}}},
                {"required", json::array({"word", "value"})},
                {"additionalProperties", false},
            };
            auto [wid, word] = fixed_call_structured(
                folder, "quote",
                "What SINGLE literal word in the problem states the integer MULTIPLIER for the second item's price "
                "relative to the first known price? Quote that exact word from the input. Then give the number as a digit. "
                "Supply neither answer if the ratio is missing or the question asks something other than the combined price of one of each.",
                q, q_schema, conf, pre);
            if (word.value("value", "") != std::to_string(k)) {
                throw ValueError("Factor did not agree with the source.");
            }
            std::string phrase = word.at("word").get<std::string>();
            std::vector<size_t> matches;
            for (size_t wi = 0; wi < parsed->words.size(); ++wi) {
                if (iequals_ascii(parsed->words[wi].text, phrase)) matches.push_back(wi);
            }
            if (matches.size() != 1) throw ValueError("Multiplier has no unique literal evidence.");
            size_t wi = matches[0];
            if (!(k > 1 && k < 100) || wi >= 256) throw ValueError("Invalid fixed coefficient.");

            json tests = json::array();
            static constexpr std::array<int64_t, 2> kPrices = {23, 31};
            for (size_t j = 0; j < kPrices.size(); ++j) {
                int64_t x = kPrices[j];
                std::string changed = q.substr(0, parsed->price.start) + std::to_string(x) +
                                      q.substr(parsed->price.end);
                auto [tuid, y] = fixed_worked(folder, "price-" + std::to_string(j), changed, conf, pre);
                if (y != x * (1 + k)) throw ValueError("Repricing failed.");
                tests.push_back({{"uid", tuid}, {"price", x}, {"observed", y}});
            }
            int64_t altered = (k != 3) ? 3 : 4;
            std::string after = q.substr(parsed->words[wi].end);
            bool after_times = false;
            {
                size_t ap = 0;
                while (ap < after.size() && is_ascii_space(after[ap])) ++ap;
                if (ap > 0 && after.size() >= ap + 5 &&
                    iequals_ascii(std::string_view(after).substr(ap, 5), "times") &&
                    (after.size() == ap + 5 || !is_ascii_word(after[ap + 5]))) {
                    after_times = true;
                }
            }
            std::string modifier = std::to_string(altered) + (after_times ? "" : " times");
            std::string changed_f = q.substr(0, parsed->words[wi].start) + modifier + after;
            auto [fuid, fy] = fixed_worked(folder, "changed-factor", changed_f, conf, pre);
            if (fy != p * (altered + 1)) throw ValueError("Quoted word did not control the multiplier.");
            tests.push_back({{"uid", fuid}, {"changed_factor", altered}, {"observed", fy}});

            fs::path opp_dir = folder.parent_path() / "opposite-BOTH";
            ensure_dir_synced(opp_dir);
            auto [cuid, cy] = fixed_worked(
                opp_dir, "counterexample",
                "One item costs $11. A second costs 5 times as much. How much will the second alone cost?",
                conf, pre);
            if (cy != 55) throw ValueError("Single-price contrast failed.");

            if (calculate_both(p, k, store.handle).first != *source) {
                throw ValueError("Incompatible graph.");
            }
            json proof = {
                {"tests", tests},
                {"opposite", cuid},
                {"source", q},
                {"plan", uid},
                {"quote", wid},
                {"teacher", conf},
                {"teacher_id", item.at("teacher_id")},
            };
            write_durable_json(folder / "qualification.json", proof);
            std::string gid = contract_id_hex(fixed_both_contract());
            std::string rel_path = fs::relative(folder, store_dir).string();
            json evidence = {
                {"teacher_request_id", item.at("teacher_id")},
                {"source", kFixedVersion},
                {"proof", contract_id_hex(proof)},
                {"teacher_answer_sha256", sha256_hex(tans)},
                {"source_path", rel_path},
                {"graph_contract_id", gid},
            };
            link_remember(store_dir.string(), parsed->guard, "evaluate", fixed_both_contract(),
                          "price,factor", "dollars");
            uint8_t code_bytes[2] = {static_cast<uint8_t>(wi), static_cast<uint8_t>(k)};
            store_admit(store.handle, parsed->guard,
                        json::array({kFixedVersion, to_hex(code_bytes, 2)}), evidence, nullptr);
            json out = {
                {"decision", "admitted"},
                {"rules", json::array()},
                {"proposed_domain", guess},
                {"contract_id", contract_id_hex(parsed->guard)},
                {"component", gid},
                {"reason", "Repriced both items and independently changed the quoted factor."},
            };
            *json_out = dup_string(out.dump());
            if (!*json_out) { set_error("Out of memory"); return -1; }
            return 1;
        } catch (const std::exception &exc) {
            json out = {
                {"decision", "withheld"},
                {"rules", json::array()},
                {"reason", exc.what()},
                {"proposed_domain", guess},
            };
            *json_out = dup_string(out.dump());
            if (!*json_out) { set_error("Out of memory"); return -1; }
            return 1;
        }
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_linear_factor_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !prompt || !json_out) {
        set_error("Invalid arguments to anpm_linear_factor_serve");
        return -1;
    }
    try {
        auto frame = lf_bind(prompt);
        if (!frame) return 0;
        StoreHandle store(store_path);
        json contract = lf_contract();
        auto rec = store_lookup_execution(store.handle, contract);
        if (!rec || !rec->value("numeric_qualified", false) || !rec->contains("graph")) return 0;
        const json &graph = (*rec)["graph"];
        if (graph != lf_program("gcd(a,b)", "(g,a/g,b/g)")) return 0;

        json bindings = {
            {"linear_coefficient", frame->a},
            {"constant_term", frame->b},
            {"symbol", std::string(1, frame->x)},
        };
        json trace = json::array();
        std::string answer = lf_execute(graph, *frame, &trace);
        std::string cid = contract_id_hex(contract);
        json out = {
            {"route", "moc"},
            {"accepted", true},
            {"answer", answer},
            {"bindings", bindings},
            {"contract", contract},
            {"contract_id", cid},
            {"program", rec->at("program")},
            {"compiled_graph", graph},
            {"variant", "linear_integer_factor"},
            {"trace", trace},
        };
        *json_out = dup_string(out.dump());
        if (!*json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_linear_factor_teach(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !req_json || !json_out) {
        set_error("Invalid arguments to anpm_linear_factor_teach");
        return -1;
    }
    try {
        json req = json::parse(req_json);
        if (!req.is_object()) { set_error("req_json must be a JSON object"); return -1; }
        const json &item = req.contains("item") ? req["item"] : req;
        std::string guess = req.value("guess", "basic_math");
        std::string prompt = item.value("prompt", "");
        auto frame = lf_bind(prompt);
        if (!frame || item.value("image_present", false)) return 0;

        json decision = {{"rules", json::array()}, {"proposed_domain", guess}};
        std::string tans = item.value("teacher_answer", "");
        auto source = lf_certified_factors(tans, *frame);
        if (!source) {
            decision["decision"] = "withheld";
            decision["reason"] = "No consistent complete primitive factorization of the source.";
            *json_out = dup_string(decision.dump());
            return *json_out ? 1 : -1;
        }

        // Nominations: either provided in req["nominations"] or fetched via anpm_teacher_complete
        size_t nom_idx = 0;
        auto do_nominate = [&](const std::string &question, const std::vector<std::string> &choices) -> std::string {
            if (req.contains("nominations") && req["nominations"].is_array() &&
                nom_idx < req["nominations"].size()) {
                return req["nominations"][nom_idx++].get<std::string>();
            }
            json call_req = {
                {"messages", json::array({{{"role", "user"}, {"content", question}}})},
                {"max_tokens", 64},
                {"choices", choices},
                {"require_messages", true},
            };
            std::string sreq = call_req.dump();
            TransportStr resp_out, inc_out;
            if (anpm_teacher_complete(sreq.c_str(), nullptr, nullptr, resp_out.out(), inc_out.out()) != 1 || !resp_out.p) {
                return "unknown";
            }
            json resp = json::parse(resp_out.sv());
            return trim_ws(resp.value("answer", "unknown"));
        };

        std::string q1 =
            "The source is a*x+b over the integers. Which reusable operation selects the positive outside "
            "coefficient g for complete factorization? Choose from the options.\nOriginal: " +
            prompt + "\nYour answer: " + tans;
        std::string divisor = do_nominate(q1, {"abs(a)", "abs(b)", "gcd(a,b)", "lcm(a,b)", "unknown"});
        std::string rule = do_nominate(
            "For the expression a*x+b and a positive common divisor g, which ordered tuple "
            "(outside factor, inner coefficient of x, inner constant) reconstructs the source?",
            {"(g,b/g,a/g)", "(g,a/g,b/g)", "(g,a*g,b*g)", "(g,a/g,b)", "unknown"});

        std::vector<std::pair<std::string, std::string>> candidates;
        for (const char *d : kLfDivisors) {
            for (const char *o : kLfOrderings) candidates.emplace_back(d, o);
        }
        auto survivors = lf_consistent(candidates, *frame, *source);
        json selection = {
            {"symbolic_nomination", json::array({divisor, rule})},
            {"vocabulary", {{"divisor", kLfDivisors}, {"order", kLfOrderings}}},
            {"candidates", candidates.size()},
            {"source_survivors", survivors.size()},
            {"selection_survivors", json::array()},
        };
        json checks = json::array();

        auto withhold = [&](const std::string &reason) -> int {
            json out = decision;
            out["decision"] = "withheld";
            out["reason"] = reason;
            out["factor_selection"] = selection;
            out["quantity_probes"] = checks;
            *json_out = dup_string(out.dump());
            return *json_out ? 1 : -1;
        };

        size_t probe_idx = 0;
        auto do_worked_probe = [&](const std::string &p_text) -> json {
            if (req.contains("worked_probes") && req["worked_probes"].is_array() &&
                probe_idx < req["worked_probes"].size()) {
                json r = req["worked_probes"][probe_idx++];
                if (!r.contains("prompt")) r["prompt"] = p_text;
                return r;
            }
            StoreStr ram_out;
            if (anpm_ram_require_headroom(10, 1, ram_out.out()) != 1) {
                throw ValueError("Insufficient RAM headroom");
            }
            json ask_req = {{"prompt", p_text}, {"save", false}};
            std::string sreq = ask_req.dump();
            TransportStr resp_out;
            if (anpm_native_ask(sreq.c_str(), nullptr, nullptr, resp_out.out()) != 1 || !resp_out.p) {
                const char *err = anpm_transport_last_error();
                throw ValueError(err && *err ? err : "Worked probe failed");
            }
            return json::parse(resp_out.sv());
        };

        fs::path store_dir(store_path);
        static constexpr std::array<std::pair<int64_t, int64_t>, 4> kExamples = {{
            {28, -42}, {18, 48}, {-14, 21}, {20, -25},
        }};
        std::vector<std::pair<int64_t, int64_t>> changed;
        for (const auto &pair : kExamples) {
            if (pair.first != frame->a || pair.second != frame->b) changed.push_back(pair);
            if (changed.size() == 3) break;
        }

        std::pair<std::string, std::string> winner;
        json graph;
        for (size_t i = 0; i < changed.size(); ++i) {
            int64_t a = changed[i].first, b = changed[i].second;
            Binomial probe{a, 'j', b};
            std::string p_str = "Factor " + std::to_string(a) + "j" + (b >= 0 ? "+" : "") + std::to_string(b) + ".";
            if (lf_bind(p_str) != probe) throw ValueError("Changed coefficients did not bind.");
            if (i == 2) {
                if (survivors.size() != 1) {
                    return withhold("The worked examples left multiple or inconsistent factor programs.");
                }
                winner = survivors[0];
                try {
                    graph = lf_program(winner.first, winner.second);
                } catch (const ValueError &exc) {
                    return withhold(exc.what());
                }
                selection["chosen_before_confirmation"] = json::array({winner.first, winner.second});
            }
            json response;
            if (auto prior = lf_prior_ordinary_probe(store_dir, item, p_str)) {
                response = std::move(*prior);
            } else {
                response = do_worked_probe(p_str);
            }
            bool indep = lf_independent_receipt(response, item, checks);
            checks.push_back(response);
            auto observed = lf_certified_factors(response.value("answer", ""), probe);
            if (indep && !observed) {
                if (auto fin = lf_explicit_final(response.value("answer", ""), probe)) {
                    std::array<std::pair<std::string, int64_t>, 3> roles = {{
                        {"What is the greatest positive common divisor of " + std::to_string(a) +
                             " and " + std::to_string(b) + "?", fin->g},
                        {"What is " + std::to_string(a) + " divided by " + std::to_string(fin->g) + "?", fin->left},
                        {"What is " + std::to_string(b) + " divided by " + std::to_string(fin->g) + "?", fin->right},
                    }};
                    json comp_ids = json::array();
                    bool all_ok = true;
                    for (const auto &[q_text, expected_val] : roles) {
                        json comp = do_worked_probe(q_text + " Reply with the signed integer alone.");
                        bool c_ind = lf_independent_receipt(comp, item, checks);
                        checks.push_back(comp);
                        comp_ids.push_back(comp.value("id", json(nullptr)));
                        if (!c_ind || !scalar_source_claim(comp.value("answer", ""), expected_val)) {
                            all_ok = false;
                            break;
                        }
                    }
                    if (all_ok) observed = fin;
                    if (!selection.contains("corrected_work")) selection["corrected_work"] = json::array();
                    selection["corrected_work"].push_back({
                        {"worked_id", response.at("id")},
                        {"component_ids", comp_ids},
                        {"verified", observed.has_value()},
                    });
                }
            }
            if (!indep || !observed) {
                return withhold("The changed-coefficient example did not establish an independent equivalent primitive result.");
            }
            if (i < 2) {
                survivors = lf_consistent(survivors, probe, *observed);
                selection["selection_survivors"].push_back(survivors.size());
            } else if (lf_execute(graph, probe) != lf_render_form(probe, *observed)) {
                return withhold("Post-selection teacher verification contradicted the chosen program.");
            }
        }

        json evidence = {
            {"teacher_request_id", item.at("teacher_id")},
            {"teacher_adapter", item.value("teacher_adapter", json(nullptr))},
            {"teacher_answer_sha256", sha256_hex(tans)},
            {"proof", "Expanded integer coefficients match; the two cofactors are coprime."},
            {"teacher_equation", winner.first + "; " + winner.second},
            {"review_id", item.at("id")},
            {"induction", selection},
            {"changed_inputs", checks},
        };
        StoreHandle store(store_path);
        json contract = lf_contract();
        bool previous = store_lookup_execution(store.handle, contract).has_value();
        json ops = json::array();
        for (const auto &n : graph.at("nodes")) ops.push_back(n.at("op"));
        store_admit(store.handle, contract, ops, evidence, &graph);

        json out = decision;
        out["decision"] = previous ? "verified" : "admitted";
        out["contract_id"] = contract_id_hex(contract);
        out["factor_selection"] = selection;
        out["quantity_probes"] = checks;
        out["reason"] = "The examples identified one coefficient program; a further teacher answer confirmed it.";
        *json_out = dup_string(out.dump());
        if (!*json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_goods_subject(const char *prompt, char **kind_out) {
    clear_error();
    if (kind_out) *kind_out = nullptr;
    if (!prompt || !kind_out) {
        set_error("Invalid arguments to anpm_goods_subject");
        return -1;
    }
    try {
        auto kind = goods_subject_cpp(prompt);
        if (!kind) return 0;
        *kind_out = dup_string(*kind);
        if (!*kind_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_goods_bind(const char *prompt, char **spec_json_out, char **reason_out) {
    clear_error();
    if (spec_json_out) *spec_json_out = nullptr;
    if (reason_out) *reason_out = nullptr;
    if (!prompt || !spec_json_out) {
        set_error("Invalid arguments to anpm_goods_bind");
        return -1;
    }
    try {
        auto [spec, reason] = goods_bind_cpp(prompt);
        if (!spec) {
            if (reason && reason_out) {
                *reason_out = dup_string(*reason);
                if (!*reason_out) { set_error("Out of memory"); return -1; }
            }
            return 0;
        }
        json j = {
            {"good", spec->good},
            {"rate", spec->rate ? json(*spec->rate) : json(nullptr)},
            {"outputs", spec->outputs},
        };
        *spec_json_out = dup_string(j.dump());
        if (!*spec_json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_goods_link(const char *spec_json, const char *available_json, char **result_json_out) {
    clear_error();
    if (result_json_out) *result_json_out = nullptr;
    if (!spec_json || !available_json || !result_json_out) {
        set_error("Invalid arguments to anpm_goods_link");
        return -1;
    }
    try {
        json sj = json::parse(spec_json);
        json aj = json::parse(available_json);
        if (!sj.is_object() || !aj.is_object()) {
            set_error("spec_json and available_json must be JSON objects");
            return -1;
        }
        if (!sj.contains("good") || !sj["good"].is_string()) {
            throw ValueError("Invalid product label");
        }
        GoodsSpec spec;
        spec.good = sj["good"].get<std::string>();
        if (sj.contains("rate") && !sj["rate"].is_null()) {
            if (sj["rate"].is_boolean() || !sj["rate"].is_number_integer()) {
                throw ValueError("Rate outside the verified interval");
            }
            spec.rate = sj["rate"].get<int64_t>();
        }
        if (!sj.contains("outputs") || !sj["outputs"].is_array()) {
            throw ValueError("Invalid or duplicated output port");
        }
        for (const auto &o : sj["outputs"]) {
            if (!o.is_string()) throw ValueError("Invalid or duplicated output port");
            spec.outputs.push_back(o.get<std::string>());
        }
        validate_goods_spec(spec);

        // Parse available components: map kind -> {code_bytes, receipt_json}
        struct AvailEntry {
            Bytes code;
            json receipt;
        };
        std::map<std::string, AvailEntry> avail;
        for (auto it = aj.begin(); it != aj.end(); ++it) {
            const std::string &kind = it.key();
            const json &v = it.value();
            std::string hex;
            json rcpt = json::object();
            if (v.is_array() && v.size() == 2 && v[0].is_string()) {
                hex = v[0].get<std::string>();
                rcpt = v[1];
            } else if (v.is_object()) {
                if (v.contains("code_hex") && v["code_hex"].is_string()) hex = v["code_hex"].get<std::string>();
                else if (v.contains("code") && v["code"].is_string()) hex = v["code"].get<std::string>();
                else throw ValueError("Missing component bytecode hex for " + kind);
                if (v.contains("receipt")) rcpt = v["receipt"];
            } else {
                throw ValueError("Invalid available component entry for " + kind);
            }
            Bytes raw;
            if (!from_hex(hex, raw)) throw ValueError("Invalid hex bytecode for " + kind);
            avail[kind] = {std::move(raw), std::move(rcpt)};
        }

        // Interfaces matching moc_goods_ir.PORTS
        const json interfaces = {
            {"math", json::array({json::array({"price", "quantity"}), json::array({"subtotal"})})},
            {"economics", json::array({json::array({"subtotal", "rate"}), json::array({"tax", "total"})})},
        };
        std::string req_ports_s = json(spec.outputs).dump();
        std::string bound_s = json::array({"price", "quantity", "rate"}).dump();
        std::string iface_s = interfaces.dump();
        StoreStr order_out;
        if (anpm_goods_order_for_ports(req_ports_s.c_str(), bound_s.c_str(),
                                       iface_s.c_str(), order_out.out()) != 1 || !order_out.p) {
            const char *err = anpm_store_last_error();
            throw ValueError(err && *err ? err : "anpm_goods_order_for_ports failed");
        }
        json ordered_j = json::parse(order_out.sv());
        std::vector<std::string> ordered;
        for (const auto &k : ordered_j) ordered.push_back(k.get<std::string>());

        for (const auto &kind : ordered) {
            if (!avail.count(kind)) throw ValueError("Missing verified component: " + kind);
        }
        if (!avail.count("python")) throw ValueError("Missing verified component: python");

        std::vector<std::string> fields = {"unit_price_cents", "quantity"};
        if (!spec.rate) fields.push_back("rate_bps");

        std::vector<std::string> src;
        src.push_back("#!/usr/bin/env python3");
        src.push_back("\"\"\"Receipt for " + spec.good +
                      " sales. Amounts are integer cents. Verified rates span 0 to 10,000 basis points.\"\"\"");
        src.push_back("import sys");
        src.push_back("");
        src.push_back("fields = " + py_string_tuple_repr(fields));
        src.push_back("labels = " + py_string_tuple_repr(spec.outputs));
        src.push_back("");
        std::string sig = "def calculate(";
        for (size_t i = 0; i < fields.size(); ++i) {
            if (i > 0) sig += ", ";
            sig += fields[i];
        }
        sig += "):";
        src.push_back(std::move(sig));
        src.push_back("    price = unit_price_cents");
        src.push_back("    rate = " + (spec.rate ? std::to_string(*spec.rate) : std::string("rate_bps")));
        if (!spec.rate) {
            src.push_back("    if rate > 10000:");
            src.push_back("        sys.exit('rate exceeds verified range of 10000 basis points')");
        }

        std::map<std::string, std::string> producers = {
            {"price", "input:unit_price_cents"},
            {"quantity", "input:quantity"},
            {"rate", spec.rate ? "spec:fixed_rate" : "input:rate_bps"},
        };
        json links = json::array();
        for (const auto &kind : ordered) {
            const auto &ports_j = interfaces.at(kind)[0];
            const auto &outputs_j = interfaces.at(kind)[1];
            std::string target_id = goods_identifier(kind);
            for (const auto &p : ports_j) {
                std::string pname = p.get<std::string>();
                links.push_back({{"source", producers.at(pname)}, {"port", pname}, {"target", target_id}});
            }
            const Bytes &code = avail.at(kind).code;
            std::string arg0 = ports_j[0].get<std::string>();
            std::string arg1 = ports_j[1].get<std::string>();
            std::string outs_s = outputs_j.dump();
            StoreStr assign_out;
            if (anpm_goods_source_assignments(code.data(), code.size(), arg0.c_str(), arg1.c_str(),
                                              outs_s.c_str(), assign_out.out()) != 1 || !assign_out.p) {
                const char *err = anpm_store_last_error();
                throw ValueError(err && *err ? err : "anpm_goods_source_assignments failed");
            }
            json assigns = json::parse(assign_out.sv());
            for (const auto &row : assigns) {
                src.push_back("    " + row[0].get<std::string>() + " = " + row[1].get<std::string>());
            }
            for (const auto &o : outputs_j) {
                producers[o.get<std::string>()] = target_id;
            }
        }
        std::string ret_line = "    return (";
        for (size_t i = 0; i < spec.outputs.size(); ++i) {
            if (i > 0) ret_line += ", ";
            ret_line += spec.outputs[i];
        }
        ret_line += ",)";
        src.push_back(std::move(ret_line));
        src.push_back("");
        src.push_back("if __name__ == '__main__':");

        const Bytes &py_code = avail.at("python").code;
        StoreStr cli_out;
        if (anpm_goods_cli_lines(py_code.data(), py_code.size(), cli_out.out()) != 1 || !cli_out.p) {
            const char *err = anpm_store_last_error();
            throw ValueError(err && *err ? err : "anpm_goods_cli_lines failed");
        }
        json cli = json::parse(cli_out.sv());
        for (const auto &line : cli) {
            src.push_back("    " + line.get<std::string>());
        }
        std::string py_id = goods_identifier("python");
        for (const auto &nm : spec.outputs) {
            links.push_back({{"source", producers.at(nm)}, {"port", nm}, {"target", py_id}});
        }

        std::string code_str;
        for (const auto &l : src) {
            code_str += l;
            code_str.push_back('\n');
        }
        json roots = json::array();
        for (const auto &kind : ordered) roots.push_back(avail.at(kind).receipt);
        roots.push_back(avail.at("python").receipt);

        json out = {
            {"code", code_str},
            {"roots", std::move(roots)},
            {"links", std::move(links)},
            {"filename", replace_all(spec.good, " ", "-") + "-receipt.py"},
            {"ordered", ordered},
        };
        *result_json_out = dup_string(out.dump());
        if (!*result_json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

} // extern "C"
