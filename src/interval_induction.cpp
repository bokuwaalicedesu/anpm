#include "engine_internal.hpp"

#include <sys/stat.h>

#include <algorithm>
#include <array>
#include <cstring>
#include <regex>

namespace anpm::eng {

/* ============================================================================
 * moc_interval_induction.py & moc_interval_binding.py
 * ============================================================================ */

namespace {

constexpr const char *kIntervalVersion = "duration-remainder.v1";

const json &interval_graph_contract() {
    static const json kGraph = {{"domain", "basic_math"},
                                {"operation", "two_period_remainder"},
                                {"policy", kIntervalVersion}};
    return kGraph;
}

const json &interval_frame_base() {
    static const json kFrame = {{"domain", "basic_math"},
                                {"operation", "duration_roles"},
                                {"policy", kIntervalVersion}};
    return kFrame;
}

bool is_word_char(char c) { return is_ascii_alnum(c) || c == '_'; }

bool valid_alphabet(std::string_view q) {
    if (q.size() < 30 || q.size() > 650) return false;
    for (char c : q) {
        if (is_ascii_alnum(c) || c == ' ' || c == '.' || c == ',' || c == '?' || c == '\'' ||
            c == '!' || c == '-' || is_ascii_space(c)) {
            continue;
        }
        return false;
    }
    return true;
}

size_t count_digit_runs(std::string_view q) {
    size_t count = 0;
    size_t i = 0, n = q.size();
    while (i < n) {
        if (is_ascii_digit(q[i])) {
            ++count;
            while (i < n && is_ascii_digit(q[i])) ++i;
        } else {
            ++i;
        }
    }
    return count;
}

struct TermMatch {
    size_t match_start = 0;
    size_t match_end = 0;
    size_t num_start = 0;
    size_t num_end = 0;
    int64_t value = 0;
    std::string unit_raw;
    bool has_hyphen = false;
    std::string full_text;
};

/* Exact scanner for (?<![\w.\-+])(0|[1-9][0-9]{0,5})(?:-| +)([a-z]{2,20})\b */
std::vector<TermMatch> find_duration_terms(std::string_view q) {
    std::vector<TermMatch> out;
    size_t i = 0, n = q.size();
    while (i < n) {
        if (!is_ascii_digit(q[i])) {
            ++i;
            continue;
        }
        if (i > 0) {
            char prev = q[i - 1];
            if (is_word_char(prev) || prev == '.' || prev == '-' || prev == '+') {
                ++i;
                continue;
            }
        }
        size_t num_start = i;
        size_t num_end = i;
        if (q[i] == '0') {
            num_end = i + 1;
        } else {
            while (num_end < n && is_ascii_digit(q[num_end]) && num_end - num_start < 6) {
                ++num_end;
            }
        }
        /* Ensure we didn't split a longer digit sequence (e.g. 020 or >6 digits) */
        if (num_end < n && is_ascii_digit(q[num_end])) {
            i = num_end;
            while (i < n && is_ascii_digit(q[i])) ++i;
            continue;
        }
        size_t sep_pos = num_end;
        bool has_hyphen = false;
        if (sep_pos < n && q[sep_pos] == '-') {
            has_hyphen = true;
            ++sep_pos;
        } else if (sep_pos < n && q[sep_pos] == ' ') {
            while (sep_pos < n && q[sep_pos] == ' ') ++sep_pos;
        } else {
            i = num_end;
            continue;
        }
        size_t w_start = sep_pos;
        size_t w_end = w_start;
        while (w_end < n && is_ascii_alpha(q[w_end]) && w_end - w_start < 20) ++w_end;
        if (w_end - w_start < 2 || (w_end < n && is_word_char(q[w_end]))) {
            i = num_end;
            continue;
        }
        TermMatch tm;
        tm.match_start = num_start;
        tm.match_end = w_end;
        tm.num_start = num_start;
        tm.num_end = num_end;
        tm.value = std::stoll(std::string(q.substr(num_start, num_end - num_start)));
        tm.unit_raw = std::string(q.substr(w_start, w_end - w_start));
        tm.has_hyphen = has_hyphen;
        tm.full_text = std::string(q.substr(num_start, w_end - num_start));
        out.push_back(std::move(tm));
        i = w_end;
    }
    return out;
}

bool preceded_by_hyphen(std::string_view q, size_t pos) {
    while (pos > 0 && is_ascii_space(q[pos - 1])) --pos;
    return pos > 0 && q[pos - 1] == '-';
}

/* Postfix evaluator matching moc_receipt_algebra.run */
Rat eval_postfix(const Bytes &code, const std::vector<Rat> &values) {
    std::vector<Rat> stk;
    for (uint8_t n : code) {
        if (n < values.size()) {
            stk.push_back(values[n]);
        } else if (n == 16 || n == 17) {
            stk.push_back(Rat(n - 16));
        } else if (n >= 32 && n < 36 && stk.size() >= 2) {
            Rat b = stk.back();
            stk.pop_back();
            Rat a = stk.back();
            stk.pop_back();
            if (n == 32) stk.push_back(a + b);
            else if (n == 33) stk.push_back(a - b);
            else if (n == 34) stk.push_back(a * b);
            else {
                if (b.num == 0) throw std::invalid_argument("Division by zero");
                stk.push_back(a / b);
            }
        } else {
            throw std::invalid_argument("Invalid or unbound packed operand");
        }
    }
    if (stk.size() != 1) throw std::invalid_argument("Invalid packed result");
    return stk[0];
}

bool supported_code_cpp(const Bytes &code) {
    if (code.size() != 5) return false;
    std::vector<uint8_t> vars;
    for (uint8_t k : code) {
        if (k != 0 && k != 1 && k != 2 && k != 32 && k != 33) return false;
        if (k < 32) vars.push_back(k);
    }
    std::sort(vars.begin(), vars.end());
    if (vars != std::vector<uint8_t>{0, 1, 2}) return false;
    try {
        Rat e0 = eval_postfix(code, {Rat(1), Rat(0), Rat(0)});
        Rat e1 = eval_postfix(code, {Rat(0), Rat(1), Rat(0)});
        Rat e2 = eval_postfix(code, {Rat(0), Rat(0), Rat(1)});
        return e0 == Rat(1) && e1 == Rat(-1) && e2 == Rat(-1);
    } catch (...) {
        return false;
    }
}

std::string substitute_cpp(const std::string &prompt, const std::array<int64_t, 3> &values) {
    auto sh = interval_shape_cpp(prompt);
    if (!sh || sh->slots.size() != 3) {
        throw std::invalid_argument("Prompt does not match a 3-duration interval shape");
    }
    std::string out = prompt;
    for (int i = 2; i >= 0; --i) {
        const auto &slot = sh->slots[static_cast<size_t>(i)];
        out.replace(slot.start, slot.end - slot.start,
                    std::to_string(values[static_cast<size_t>(i)]));
    }
    return out;
}

std::optional<int64_t> apply_cpp(const Bytes &code, const std::vector<uint8_t> &perm,
                                 const std::vector<IntervalSlot> &slots) {
    if (perm.size() != 3 || slots.size() != 3 || !supported_code_cpp(code)) return std::nullopt;
    std::vector<uint8_t> sorted_p = perm;
    std::sort(sorted_p.begin(), sorted_p.end());
    if (sorted_p != std::vector<uint8_t>{0, 1, 2}) return std::nullopt;
    std::vector<int64_t> vals = {slots[perm[0]].value, slots[perm[1]].value, slots[perm[2]].value};
    if (vals[0] <= 0 || vals[1] <= 0 || vals[2] <= 0 || vals[0] < vals[1] + vals[2]) {
        return std::nullopt;
    }
    Rat r = eval_postfix(code, {Rat(vals[0]), Rat(vals[1]), Rat(vals[2])});
    if (!r.is_integer()) return std::nullopt;
    return static_cast<int64_t>(r.num);
}

struct LiteralResult {
    Bytes code;
    std::array<uint8_t, 3> perm;
    int64_t value = 0;
};

struct EqMatch {
    size_t start = 0;
    size_t end = 0;
    int kind = 0; /* 0 = a - b - c = y, 1 = a - (b + c) = y */
    int64_t a = 0, b = 0, c = 0, y = 0;
};

bool valid_eq_boundary(std::string_view s, size_t start, size_t end) {
    if (start > 0) {
        char p = s[start - 1];
        if (is_word_char(p) || p == '.' || p == '-' || p == '+' || p == '*' || p == '/') {
            return false;
        }
    }
    if (end < s.size()) {
        char n = s[end];
        if (is_word_char(n)) return false;
        if (n == '.' && end + 1 < s.size() && is_ascii_digit(s[end + 1])) return false;
    }
    return true;
}

std::optional<LiteralResult> literal_cpp(const std::string &source, const std::string &prompt) {
    auto parsed = interval_frame_cpp(prompt);
    if (!parsed || source.size() > 4000) return std::nullopt;
    const auto &slots = parsed->slots;
    const auto &forms = parsed->forms;
    std::array<int64_t, 3> values = {slots[0].value, slots[1].value, slots[2].value};

    std::string written = replace_all(replace_all(source, "\xe2\x88\x92", "-"), "**", "");

    static const std::regex kEq0(R"((\d+)\s*-\s*(\d+)\s*-\s*(\d+)\s*=\s*(\d+))",
                                 std::regex::ECMAScript);
    static const std::regex kEq1(R"((\d+)\s*-\s*\(\s*(\d+)\s*\+\s*(\d+)\s*\)\s*=\s*(\d+))",
                                 std::regex::ECMAScript);

    std::vector<EqMatch> matches;
    auto collect = [&](const std::regex &re, int kind) {
        for (std::sregex_iterator it(written.begin(), written.end(), re), end; it != end; ++it) {
            size_t st = static_cast<size_t>(it->position(0));
            size_t en = st + static_cast<size_t>(it->length(0));
            if (!valid_eq_boundary(written, st, en)) continue;
            matches.push_back({st, en, kind, std::stoll((*it)[1].str()),
                               std::stoll((*it)[2].str()), std::stoll((*it)[3].str()),
                               std::stoll((*it)[4].str())});
        }
    };
    collect(kEq0, 0);
    collect(kEq1, 1);
    if (matches.size() != 1) return std::nullopt;

    const auto &m = matches[0];
    std::string before = rstrip_chars(written.substr(0, m.start), " \t\r\n");
    std::string after = trim_ws(written.substr(m.end));
    auto is_op_char = [](char c) {
        return c == '-' || c == '+' || c == '/' || c == '*' || c == '=' || c == '^';
    };
    if ((!before.empty() && is_op_char(before.back())) ||
        (!after.empty() && is_op_char(after.front()))) {
        return std::nullopt;
    }

    if (std::min({m.a, m.b, m.c}) <= 0 || m.y < 0 || (m.a - m.b - m.c) != m.y) {
        return std::nullopt;
    }
    std::array<int64_t, 3> sorted_eq = {m.a, m.b, m.c};
    std::array<int64_t, 3> sorted_vals = values;
    std::sort(sorted_eq.begin(), sorted_eq.end());
    std::sort(sorted_vals.begin(), sorted_vals.end());
    if (sorted_eq != sorted_vals) return std::nullopt;

    std::vector<int64_t> conclusions;
    for (const auto &tm : find_duration_terms(written)) {
        std::string u = ascii_lower(tm.unit_raw);
        if (u == forms.first || u == forms.second) conclusions.push_back(tm.value);
    }
    if (conclusions.empty() || conclusions.back() != m.y) return std::nullopt;

    std::array<uint8_t, 3> perm = {0, 1, 2};
    std::vector<std::array<uint8_t, 3>> possible;
    do {
        if (values[perm[0]] == m.a && values[perm[1]] == m.b && values[perm[2]] == m.c) {
            possible.push_back(perm);
        }
    } while (std::next_permutation(perm.begin(), perm.end()));

    if (possible.empty()) return std::nullopt;
    uint8_t whole_idx = possible[0][0];
    for (const auto &p : possible) {
        if (p[0] != whole_idx) return std::nullopt;
    }

    /* kind == 1: ("subtract", v0, ("add", v1, v2)) -> [0, 1, 2, 32, 33]
       kind == 0: ("subtract", ("subtract", v0, v1), v2) -> [0, 1, 33, 2, 33] */
    Bytes code = (m.kind == 1) ? Bytes{0, 1, 2, 32, 33} : Bytes{0, 1, 33, 2, 33};
    if (!supported_code_cpp(code)) return std::nullopt;
    return LiteralResult{std::move(code), possible[0], m.y};
}

json slot_to_json(const IntervalSlot &s) {
    json j = {{"start", s.start}, {"end", s.end}, {"value", s.value}, {"unit", s.unit}};
    if (s.implied) {
        j["implied"] = true;
        j["tail"] = s.tail;
        j["phrase"] = s.phrase;
        j["tail_end"] = s.tail_end;
    }
    return j;
}

std::filesystem::path interval_teacher_directory(const json &item,
                                                 const std::filesystem::path &store_path,
                                                 const json &teacher_cfg) {
    std::string id_hex = sha256_hex(teacher_cfg.dump());
    std::string p_hex = sha256_hex(item.at("prompt").get<std::string>());
    return expand_resolve_path(store_path.string()) / "duration-teaching-v1" / id_hex / p_hex;
}

json make_schema_obj(const json &props) {
    json req = json::array();
    for (auto it = props.begin(); it != props.end(); ++it) req.push_back(it.key());
    return json{{"type", "object"},
                {"properties", props},
                {"required", req},
                {"additionalProperties", false}};
}

std::pair<std::string, json> structured_call_cpp(const std::filesystem::path &folder,
                                                 const std::string &name,
                                                 const std::string &instruction,
                                                 const std::string &prompt, const json &schema,
                                                 const json &teacher_cfg,
                                                 anpm_engine_teacher_cb teacher_cb,
                                                 void *teacher_ctx) {
    auto path = folder / (name + ".json");
    json receipt;
    struct stat st {};
    if (::stat(path.c_str(), &st) == 0) {
        Bytes b = read_file_bytes(path);
        receipt = json::parse(b.begin(), b.end());
        if (receipt.at("instruction") != instruction || receipt.at("prompt") != prompt ||
            receipt.at("schema") != schema) {
            throw std::invalid_argument(
                "Guard training receipt belongs to a different prompt or schema.");
        }
    } else {
        json req = {{"kind", "structured"},
                    {"folder", folder.string()},
                    {"name", name},
                    {"instruction", instruction},
                    {"prompt", prompt},
                    {"messages", json::array({{{"role", "system"}, {"content", instruction}},
                                              {{"role", "user"}, {"content", prompt}}})},
                    {"max_tokens", 410},
                    {"response_schema", schema}};
        json answer = engine_teacher_request_cpp(req, teacher_cb, teacher_ctx);
        if (answer.value("finish_reason", "") != "eos" ||
            !answer.contains("id") || !answer["id"].is_string() ||
            answer["id"].get<std::string>().empty()) {
            throw std::invalid_argument(answer.value("finish_reason", "incomplete"));
        }
        receipt = {{"instruction", instruction},
                   {"prompt", prompt},
                   {"schema", schema},
                   {"native", answer}};
        ensure_dir(folder);
        write_durable_json(path, receipt);
    }
    const json &a = receipt.at("native");
    json identity = a.value("teacher_identity", json::object());
    if (teacher_cfg.is_object()) {
        for (auto it = teacher_cfg.begin(); it != teacher_cfg.end(); ++it) {
            if (!it.value().is_null() && identity.value(it.key(), json(nullptr)) != it.value()) {
                throw std::invalid_argument("Cached guard statement belongs to a different teacher.");
            }
        }
    }
    json parsed = a.at("answer").is_string() ? json::parse(a.at("answer").get<std::string>())
                                             : a.at("answer");
    return {a.at("id").get<std::string>(), std::move(parsed)};
}

std::pair<int64_t, std::string> worked_probe_cpp(const std::filesystem::path &folder,
                                                 const std::string &label, const std::string &q,
                                                 const json &teacher_cfg,
                                                 anpm_engine_teacher_cb teacher_cb,
                                                 void *teacher_ctx) {
    static const std::string kInstruction =
        "Solve this problem carefully. Show the calculation. If there is insufficient information, "
        "say so. If there is one answer, end on the separate line RESULT = <integer>.";
    auto path = folder / (label + ".json");
    json out;
    struct stat st {};
    if (::stat(path.c_str(), &st) == 0) {
        Bytes b = read_file_bytes(path);
        json saved = json::parse(b.begin(), b.end());
        if (saved.at("instruction") != kInstruction || saved.at("prompt") != q) {
            throw std::invalid_argument("Probe changed.");
        }
        out = saved.at("native");
    } else {
        json req = {{"kind", "worked"},
                    {"folder", folder.string()},
                    {"name", label},
                    {"instruction", kInstruction},
                    {"prompt", q},
                    {"messages", json::array({{{"role", "system"}, {"content", kInstruction}},
                                              {{"role", "user"}, {"content", q}}})},
                    {"max_tokens", 1300}};
        out = engine_teacher_request_cpp(req, teacher_cb, teacher_ctx);
        ensure_dir(folder);
        write_durable_json(path, {{"instruction", kInstruction}, {"prompt", q}, {"native", out}});
    }

    if (out.value("teacher_identity", json(nullptr)) != teacher_cfg ||
        anpm_teacher_valid_meter(out.dump().c_str()) != 1 ||
        out.value("finish_reason", "") != "eos" ||
        !out.contains("id") || !out["id"].is_string() || out["id"].get<std::string>().empty()) {
        throw std::invalid_argument("No complete metered teacher proof for " + label);
    }

    std::string answer = replace_all(out.at("answer").get<std::string>(), "**", "");
    /* Split concatenated RESULT= markers: (?<=\d)(?=RESULT\s*=) */
    {
        static const std::regex kConcat(R"((\d)(RESULT\s*=))",
                                        std::regex::icase | std::regex::ECMAScript);
        answer = std::regex_replace(answer, kConcat, "$1\n$2");
    }

    /* Check terminal RESULT = <1..6 digits> and collect all full-line RESULT = <digits> */
    static const std::regex kTerminal(
        R"((?:^|\n)[ \t]*RESULT[ \t]*=[ \t]*([0-9]{1,6})[ \t]*\.?[ \t\r\n]*$)",
        std::regex::icase | std::regex::ECMAScript);
    std::smatch tm;
    if (!std::regex_search(answer, tm, kTerminal)) {
        throw std::invalid_argument("No unambiguous final integer for " + label);
    }
    std::string final_val = tm[1].str();

    /* Verify every line matching ^\s*RESULT\s*=\s*([0-9]+)\s*\.?$ agrees with final_val */
    static const std::regex kLineRes(R"(^[ \t]*RESULT[ \t]*=[ \t]*([0-9]+)[ \t]*\.?[ \t]*$)",
                                     std::regex::icase | std::regex::ECMAScript);
    size_t pos = 0;
    while (pos <= answer.size()) {
        size_t nl = answer.find('\n', pos);
        std::string line = (nl == std::string::npos) ? answer.substr(pos)
                                                     : answer.substr(pos, nl - pos);
        if (!line.empty() && line.back() == '\r') line.pop_back();
        std::smatch lm;
        if (std::regex_match(line, lm, kLineRes)) {
            if (lm[1].str() != final_val) {
                throw std::invalid_argument("No unambiguous final integer for " + label);
            }
        }
        if (nl == std::string::npos) break;
        pos = nl + 1;
    }

    return {std::stoll(final_val), out.at("id").get<std::string>()};
}

json verify_interval_cpp(const std::filesystem::path &folder, const std::string &prefix,
                         const std::string &q, const Bytes &code,
                         const std::vector<uint8_t> &perm, bool original, const json &teacher_cfg,
                         anpm_engine_teacher_cb teacher_cb, void *teacher_ctx) {
    json goal_enum = json::array({"time outside both periods", "combined duration of both periods",
                                  "whole duration", "individual period", "not a duration",
                                  "unclear"});
    json rel_enum = json::array({"successive, disjoint durations", "overlapping durations",
                                 "unknown", "other"});
    json schema = make_schema_obj({{"goal", {{"type", "string"}, {"enum", goal_enum}}},
                                   {"periods", {{"type", "string"}, {"enum", rel_enum}}}});
    auto [audit_id, a] = structured_call_cpp(
        folder, prefix + "-roles",
        "Read the whole question. Identify only the quantity being ASKED and the relationship "
        "between the two smaller time periods. For an ambiguous or incomplete problem use unclear.",
        q, schema, teacher_cfg, teacher_cb, teacher_ctx);
    json expected_a = {{"goal", "time outside both periods"},
                       {"periods", "successive, disjoint durations"}};
    if (a != expected_a) {
        throw std::invalid_argument("The source question or relationship is unsupported: " +
                                    a.dump());
    }

    std::vector<std::array<int64_t, 3>> witnesses;
    if (original) {
        witnesses = {{84, 18, 27}, {95, 18, 27}, {84, 26, 27}, {84, 18, 21}, {52, 26, 26}};
    } else {
        witnesses = {{61, 13, 25}, {76, 24, 17}};
    }
    bool positive = (prefix == "link");
    if (positive && !witnesses.empty()) {
        witnesses.back() = {71, 26, 26};
    }

    json checks = json::array();
    for (size_t i = 0; i < witnesses.size(); ++i) {
        auto [whole, left, right] = witnesses[i];
        std::array<int64_t, 3> vals{};
        vals[perm[0]] = whole;
        vals[perm[1]] = left;
        vals[perm[2]] = right;
        std::string prompt = substitute_cpp(q, vals);
        /* Finite reference by cardinality of uncovered indices */
        int64_t expected = 0;
        for (int64_t x = 0; x < whole; ++x) {
            if (!(x >= 0 && x < left) && !(x >= left && x < left + right)) ++expected;
        }
        auto sh = interval_shape_cpp(prompt);
        auto app = sh ? apply_cpp(code, perm, sh->slots) : std::nullopt;
        if (!app || *app != expected) {
            throw std::invalid_argument("The program disagrees with the duration partition.");
        }
        std::string suffix = (positive && i == 4) ? "-positive" : "";
        auto [actual, uid] = worked_probe_cpp(folder, prefix + "-worked" + std::to_string(i) + suffix,
                                              prompt, teacher_cfg, teacher_cb, teacher_ctx);
        if (actual != expected) {
            throw std::invalid_argument("Teacher disagreed on changed operands at " +
                                        std::to_string(i));
        }
        checks.push_back({{"id", uid}, {"prompt", prompt}, {"result", actual}});
    }

    std::string opposite =
        checks[0].at("prompt").get<std::string>() +
        " Instead, what is the combined duration of the two specified periods?";
    auto [opp_res, opp_uid] = worked_probe_cpp(folder, prefix + "-opposite", opposite, teacher_cfg,
                                               teacher_cb, teacher_ctx);
    if (opp_res != witnesses[0][1] + witnesses[0][2] ||
        opp_res == checks[0].at("result").get<int64_t>() || interval_frame_cpp(opposite).has_value()) {
        throw std::invalid_argument("Opposite goal did not separate.");
    }
    return json{{"audit_id", audit_id},
                {"checks", checks},
                {"opposite", {{"id", opp_uid}, {"prompt", opposite}, {"result", opp_res}}}};
}

json same_unit_proof_cpp(const std::filesystem::path &folder, const std::string &q,
                         const std::vector<IntervalSlot> &terms,
                         const std::pair<std::string, std::string> &forms,
                         const json &teacher_cfg, anpm_engine_teacher_cb teacher_cb,
                         void *teacher_ctx) {
    std::vector<IntervalSlot> odd;
    for (const auto &s : terms) {
        if (s.implied) odd.push_back(s);
    }
    if (odd.empty()) return json::object();
    if (odd.size() != 1) throw std::invalid_argument("Unit antecedent not unique.");
    const auto &port = odd[0];

    /* Count occurrences of port.phrase in q */
    size_t occ = 0, pos = 0;
    while ((pos = q.find(port.phrase, pos)) != std::string::npos) {
        ++occ;
        pos += port.phrase.size();
    }
    if (occ != 1) throw std::invalid_argument("Unit antecedent not unique.");

    static const std::string kSys =
        "Look at the occurrence OF THE QUOTED FRAGMENT in context. Does it state "
        "a physical unit explicitly, implicitly inherit the same stated unit as the "
        "other two durations, or leave its unit unclear? Return just that unit and reading.";
    json schema = make_schema_obj(
        {{"unit", {{"type", "string"}}},
         {"reading", {{"type", "string"}, {"enum", json::array({"explicit", "inherited", "unclear"})}}}});

    std::string contrary =
        (forms.first != "seconds" && forms.second != "seconds") ? "seconds" : "minutes";
    std::string fragment = std::to_string(port.value) + " " + contrary;
    std::string reverse_q = q.substr(0, port.start) + fragment + q.substr(port.tail_end);
    auto contrary_forms = unit_forms(contrary);

    struct PairCase {
        std::string tag;
        std::string text;
        std::string quote;
        std::pair<std::string, std::string> names;
    };
    std::array<PairCase, 2> cases = {
        PairCase{"inherited", q, port.phrase, forms},
        PairCase{"explicit", reverse_q, fragment, contrary_forms},
    };
    json evidence = json::object();
    for (const auto &c : cases) {
        std::string question = c.text + "\nFragment: \"" + c.quote + "\"";
        auto [uid, read] = structured_call_cpp(folder, "unit-" + c.tag, kSys, question, schema,
                                               teacher_cfg, teacher_cb, teacher_ctx);
        auto toks = split_ws(c.quote);
        std::string last_tok = toks.empty() ? "" : ascii_lower(toks.back());
        bool present = (last_tok == c.names.first || last_tok == c.names.second);
        std::string r_unit = ascii_lower(trim_ws(read.value("unit", "")));
        bool unit_match = (r_unit == c.names.first || r_unit == c.names.second);
        if (present != (c.tag == "explicit") || read.value("reading", "") == "unclear" ||
            !unit_match) {
            throw std::invalid_argument(
                "Could not distinguish the inherited unit from a different, explicitly stated unit.");
        }
        evidence[c.tag] = {{"id", uid}, {"read", read}, {"literal", present}};
    }

    std::string isolated = q.substr(0, port.start) + std::to_string(port.value) + " " +
                           forms.second + q.substr(port.tail_end);
    if (!interval_frame_cpp(isolated).has_value()) {
        throw std::invalid_argument("Cannot explicitly bind the inherited unit.");
    }
    std::array<int64_t, 3> vals = {terms[0].value, terms[1].value, terms[2].value};
    size_t max_i = 0;
    if (vals[1] > vals[max_i]) max_i = 1;
    if (vals[2] > vals[max_i]) max_i = 2;
    vals[max_i] += 7;
    std::string prompt = substitute_cpp(isolated, vals);
    auto [actual, uid] = worked_probe_cpp(folder, "unit-expanded", prompt, teacher_cfg, teacher_cb,
                                          teacher_ctx);
    int64_t expected = 2 * vals[max_i] - (vals[0] + vals[1] + vals[2]);
    if (actual != expected) {
        throw std::invalid_argument("Unit expansion changed the requested duration.");
    }
    evidence["expanded"] = {{"id", uid}, {"prompt", prompt}, {"value", actual}};
    return evidence;
}

std::pair<std::string, std::map<std::string, std::string>> generate_variants_cpp(
    const std::filesystem::path &folder, const std::string &q, const json &teacher_cfg,
    anpm_engine_teacher_cb teacher_cb, void *teacher_ctx) {
    json schema = make_schema_obj({{"short", {{"type", "string"}}},
                                   {"plain", {{"type", "string"}}},
                                   {"reordered", {{"type", "string"}}}});
    auto [uid, data_j] = structured_call_cpp(
        folder, "variants",
        "Rewrite the problem three ways. Use natural and different phrasing. Preserve exactly "
        "the three durations as digits followed immediately by their unit in EACH question. "
        "Keep the same goal and subject. Do not give any answer or additional numbers.",
        q, schema, teacher_cfg, teacher_cb, teacher_ctx);
    std::map<std::string, std::string> drafts;
    for (auto it = data_j.begin(); it != data_j.end(); ++it) {
        if (it.value().is_string()) drafts[it.key()] = it.value().get<std::string>();
    }

    auto orig_frame = interval_frame_cpp(q);
    bool all_copies_or_invalid = true;
    for (const auto &[_, text] : drafts) {
        auto fr = interval_frame_cpp(text);
        if (fr && (!orig_frame || fr->key != orig_frame->key)) {
            all_copies_or_invalid = false;
            break;
        }
    }
    if (all_copies_or_invalid) {
        static const std::string kAltSys =
            "Create two NEW, SHORT story problems inspired by this one. "
            "Use different sentence structures. Change the activity and the person. "
            "Use exactly the same three numbers written as digits, explicitly naming the unit "
            "after every number. Keep the same calculation and ask ONE question per problem. "
            "Do not solve them. Give two lines labeled Q1: and Q2:.";
        auto f = folder / "alternate-author.json";
        json n;
        struct stat st {};
        if (::stat(f.c_str(), &st) == 0) {
            Bytes b = read_file_bytes(f);
            json raw = json::parse(b.begin(), b.end());
            if (raw.at("prompt") != q || raw.at("instruction") != kAltSys) {
                throw std::invalid_argument("Changed alternate author.");
            }
            n = raw.at("native");
        } else {
            json req = {{"kind", "alternate_author"},
                        {"folder", folder.string()},
                        {"name", "alternate-author"},
                        {"instruction", kAltSys},
                        {"prompt", q},
                        {"messages", json::array({{{"role", "system"}, {"content", kAltSys}},
                                                  {{"role", "user"}, {"content", q}}})},
                        {"max_tokens", 1400}};
            n = engine_teacher_request_cpp(req, teacher_cb, teacher_ctx);
            ensure_dir(folder);
            write_durable_json(f, {{"prompt", q}, {"instruction", kAltSys}, {"native", n}});
        }
        if (n.value("teacher_identity", json(nullptr)) != teacher_cfg ||
            anpm_teacher_valid_meter(n.dump().c_str()) != 1 ||
            n.value("finish_reason", "") != "eos") {
            throw std::invalid_argument("No complete authoring response.");
        }
        uid = n.at("id").get<std::string>();
        std::string ans = replace_all(n.at("answer").get<std::string>(), "**", "");
        static const std::regex kQLine(R"(^[ \t]*Q([12]):[ \t]*(.+)$)", std::regex::ECMAScript);
        size_t pos = 0;
        while (pos <= ans.size()) {
            size_t nl = ans.find('\n', pos);
            std::string line = (nl == std::string::npos) ? ans.substr(pos)
                                                         : ans.substr(pos, nl - pos);
            if (!line.empty() && line.back() == '\r') line.pop_back();
            std::smatch lm;
            if (std::regex_match(line, lm, kQLine)) {
                drafts["neutral" + lm[1].str()] = lm[2].str();
            }
            if (nl == std::string::npos) break;
            pos = nl + 1;
        }
    }
    return {uid, std::move(drafts)};
}

std::optional<json> interval_bind_reuse_cpp(const std::string &store_path, const json &item,
                                            const std::string &guess,
                                            anpm_engine_teacher_cb teacher_cb, void *teacher_ctx) {
    if (!item.contains("prompt") || !item["prompt"].is_string()) return std::nullopt;
    std::string q = item["prompt"].get<std::string>();
    auto parsed = interval_shape_cpp(q);
    if (!parsed) return std::nullopt;

    StoreHandle store(store_path);
    auto num_rec = store.lookup_execution(interval_graph_contract());
    if (!num_rec || store.lookup_execution(parsed->key).has_value()) return std::nullopt;
    json numeric = num_rec->value("program", json::array());
    if (!numeric.is_array() || numeric.size() != 2 || numeric[0] != kIntervalVersion ||
        !numeric[1].is_string()) {
        return std::nullopt;
    }
    Bytes code;
    if (!from_hex(numeric[1].get<std::string>(), code) || !supported_code_cpp(code)) {
        return std::nullopt;
    }

    uint8_t total = 0;
    if (parsed->slots[1].value > parsed->slots[total].value) total = 1;
    if (parsed->slots[2].value > parsed->slots[total].value) total = 2;
    std::vector<uint8_t> order = {total};
    for (uint8_t i = 0; i < 3; ++i) {
        if (i != total) order.push_back(i);
    }

    auto y = apply_cpp(code, order, parsed->slots);
    if (!y || *y == 0) return std::nullopt;

    std::string answer = replace_all(item.value("teacher_answer", ""), "**", "");
    std::vector<int64_t> reported;
    for (const auto &tm : find_duration_terms(answer)) {
        std::string u = ascii_lower(tm.unit_raw);
        if (u == parsed->forms.first || u == parsed->forms.second) reported.push_back(tm.value);
    }
    if ((!reported.empty() && reported.back() != *y) ||
        (reported.empty() && rstrip_chars(trim_ws(answer), ".") != std::to_string(*y))) {
        return std::nullopt;
    }

    json teacher_cfg = engine_teacher_config_cpp(teacher_cb, teacher_ctx);
    auto folder = interval_teacher_directory(item, store.path, teacher_cfg);
    ensure_dir(folder);
    FileLock lk;
    lk.acquire(folder / "learner.lock", true);

    json unit_ev, proof;
    try {
        unit_ev = same_unit_proof_cpp(folder, q, parsed->slots, parsed->forms, teacher_cfg,
                                      teacher_cb, teacher_ctx);
        proof = verify_interval_cpp(folder, "link", q, code, order, true, teacher_cfg, teacher_cb,
                                    teacher_ctx);
    } catch (const std::invalid_argument &e) {
        return json{{"decision", "withheld"},
                    {"rules", json::array()},
                    {"reason", e.what()},
                    {"proposed_domain", guess}};
    }

    std::string tid = item.at("teacher_id").get<std::string>();
    json receipt = {{"teacher_request_id", tid},
                    {"evidence", folder.filename().string()},
                    {"validation",
                     "single-unit agreement, independent substitutions and opposite goal"}};
    write_durable_json(folder / "binding.json",
                       {{"prompt", q},
                        {"teacher", tid},
                        {"proof", proof},
                        {"unit", unit_ev},
                        {"contract", parsed->key},
                        {"graph", contract_id_cpp(interval_graph_contract())},
                        {"ports", order}});
    char *l_out = nullptr;
    (void)anpm_link_remember(store.path.c_str(), parsed->key.dump().c_str(), "evaluate",
                             interval_graph_contract().dump().c_str(), "whole,used_a,used_b",
                             "duration", nullptr, nullptr, nullptr, &l_out);
    if (l_out) anpm_store_free(l_out);

    Bytes prog_bytes = {order[0], order[1], order[2], 1};
    store.admit(parsed->key, json::array({kIntervalVersion, to_hex(prog_bytes.data(), prog_bytes.size())}),
                receipt);
    return json{{"decision", "admitted"},
                {"rules", json::array()},
                {"proposed_domain", guess},
                {"contract_id", contract_id_cpp(parsed->key)},
                {"component", contract_id_cpp(interval_graph_contract())},
                {"frames", 1},
                {"reason",
                 "Verified a new complete duration binding to the existing numerical graph."}};
}

} // namespace

/* ============================================================================
 * Cross-Module Interval Functions
 * ============================================================================ */

std::optional<IntervalShape> interval_frame_cpp(std::string_view q) {
    std::string trimmed = trim_ws(q);
    if (trimmed.empty() || trimmed.back() != '?') return std::nullopt;
    if (std::count(q.begin(), q.end(), '?') != 1) return std::nullopt;
    if (!valid_alphabet(q) || count_digit_runs(q) != 3) return std::nullopt;

    auto mentions = find_duration_terms(q);
    if (mentions.size() != 3) return std::nullopt;
    for (const auto &m : mentions) {
        if (preceded_by_hyphen(q, m.match_start)) return std::nullopt;
    }

    std::set<std::pair<std::string, std::string>> names;
    for (const auto &m : mentions) names.insert(unit_forms(ascii_lower(m.unit_raw)));
    if (names.size() != 1) return std::nullopt;
    auto forms = *names.begin();

    /* Build surface string replacing each TERM match */
    std::string surface(q);
    for (int i = 2; i >= 0; --i) {
        const auto &m = mentions[static_cast<size_t>(i)];
        std::string repl = std::string("#") + (m.has_hyphen ? "-" : " ") + forms.first;
        surface.replace(m.match_start, m.match_end - m.match_start, repl);
    }
    std::string slug = collapse_ws(ascii_lower(surface));
    json key = interval_frame_base();
    key["form"] = sha256_hex(slug);
    key["unit"] = forms.first;

    std::vector<IntervalSlot> slots;
    slots.reserve(3);
    for (const auto &m : mentions) {
        IntervalSlot s;
        s.start = m.num_start;
        s.end = m.num_end;
        s.value = m.value;
        s.unit = ascii_lower(m.unit_raw);
        slots.push_back(std::move(s));
    }
    return IntervalShape{std::move(key), std::move(slots), std::move(forms)};
}

std::optional<IntervalShape> interval_shape_cpp(std::string_view q) {
    if (auto f = interval_frame_cpp(q)) return f;
    std::string trimmed = trim_ws(q);
    if (trimmed.empty() || trimmed.back() != '?') return std::nullopt;
    if (std::count(q.begin(), q.end(), '?') != 1) return std::nullopt;
    if (!valid_alphabet(q) || count_digit_runs(q) != 3) return std::nullopt;

    auto mentions = find_duration_terms(q);
    if (mentions.size() != 3) return std::nullopt;
    for (const auto &m : mentions) {
        if (preceded_by_hyphen(q, m.match_start)) return std::nullopt;
    }

    std::vector<std::pair<std::string, std::string>> units;
    std::map<std::pair<std::string, std::string>, int> counts;
    for (const auto &m : mentions) {
        auto uf = unit_forms(ascii_lower(m.unit_raw));
        units.push_back(uf);
        counts[uf]++;
    }
    if (counts.size() != 2) return std::nullopt;
    std::pair<std::string, std::string> forms;
    for (const auto &[uf, cnt] : counts) {
        if (cnt == 2) {
            forms = uf;
            break;
        }
    }

    std::vector<IntervalSlot> slots(3);
    std::string key_text(q);
    for (int i = 2; i >= 0; --i) {
        size_t idx = static_cast<size_t>(i);
        const auto &m = mentions[idx];
        IntervalSlot s;
        s.start = m.num_start;
        s.end = m.num_end;
        s.value = m.value;
        s.unit = ascii_lower(m.unit_raw);
        if (units[idx] != forms) {
            if (m.has_hyphen) return std::nullopt;
            s.unit = forms.second;
            s.implied = true;
            s.tail = m.unit_raw;
            s.phrase = m.full_text;
            s.tail_end = m.match_end;
        }
        slots[idx] = std::move(s);
        key_text.replace(m.num_start, m.num_end - m.num_start, "#");
    }

    json key = interval_frame_base();
    key["scope"] = "elliptical-unit.v1";
    key["unit"] = forms.first;
    key["form"] = sha256_hex(collapse_ws(ascii_lower(key_text)));
    return IntervalShape{std::move(key), std::move(slots), std::move(forms)};
}

std::optional<json> interval_serve_cpp(const std::string &store_path, const std::string &prompt) {
    auto parsed = interval_shape_cpp(prompt);
    if (!parsed) return std::nullopt;
    try {
        StoreHandle store(store_path);
        auto bind_rec = store.lookup_execution(parsed->key);
        if (!bind_rec) return std::nullopt;
        json binding = bind_rec->value("program", json::array());
        if (!binding.is_array() || binding.size() != 2 || binding[0] != kIntervalVersion ||
            !binding[1].is_string()) {
            return std::nullopt;
        }
        auto num_rec = store.lookup_execution(interval_graph_contract());
        if (!num_rec) return std::nullopt;
        json numeric = num_rec->value("program", json::array());
        if (!numeric.is_array() || numeric.size() != 2 || numeric[0] != kIntervalVersion ||
            !numeric[1].is_string()) {
            return std::nullopt;
        }
        Bytes perm;
        Bytes code;
        if (!from_hex(binding[1].get<std::string>(), perm) ||
            !from_hex(numeric[1].get<std::string>(), code)) {
            return std::nullopt;
        }
        bool positive = (perm.size() == 4 && perm[3] == 1);
        if (positive) perm.resize(3);
        auto number = apply_cpp(code, perm, parsed->slots);
        if (!number || (positive && *number == 0)) return std::nullopt;

        json roles = {{"whole", slot_to_json(parsed->slots[perm[0]])},
                      {"used_a", slot_to_json(parsed->slots[perm[1]])},
                      {"used_b", slot_to_json(parsed->slots[perm[2]])}};
        std::string unit = (*number == 1) ? parsed->forms.first : parsed->forms.second;
        std::string cid = contract_id_cpp(parsed->key);
        std::string gcid = contract_id_cpp(interval_graph_contract());

        json adm = {{"decision", "hit"},
                    {"contract", parsed->key},
                    {"receipt_contract_id", cid}};
        json st_adm = {{"name", "admission"},
                       {"label", "Bind a whole duration and two disjoint intervals"},
                       {"status", "ok"},
                       {"details", adm}};
        json st_eq = {{"name", "duration_equation"},
                      {"label", "Use the shared numerical graph on the three bound durations"},
                      {"status", "ok"},
                      {"details",
                       {{"roles", roles},
                        {"postfix", to_hex(code.data(), code.size())},
                        {"output", *number},
                        {"unit", unit},
                        {"graph_contract_id", gcid}}}};
        return json{{"route", "moc"},
                    {"accepted", true},
                    {"variant", "learned_interval"},
                    {"answer", std::to_string(*number) + " " + unit},
                    {"prompt_rows", 0},
                    {"decode_rows", 0},
                    {"program", numeric},
                    {"bindings", roles},
                    {"contract_id", cid},
                    {"admission", adm},
                    {"stages", json::array({st_adm, st_eq})}};
    } catch (...) {
        return std::nullopt;
    }
}

} // namespace anpm::eng

/* ============================================================================
 * Exported C ABI: Interval Binding & Induction
 * ============================================================================ */

using namespace anpm::eng;

extern "C" {

int anpm_interval_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt || !json_out) {
            set_error("Null argument to anpm_interval_serve");
            return -1;
        }
        auto res = interval_serve_cpp(store_path, prompt);
        if (!res) return 0;
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_interval_bind_qualify(const char *store_path, const char *req_json,
                               anpm_engine_teacher_cb teacher_cb, void *teacher_ctx,
                               char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !req_json || !json_out) {
            set_error("Null argument to anpm_interval_bind_qualify");
            return -1;
        }
        json req = json::parse(req_json);
        if (!req.is_object()) {
            set_error("req_json must be a JSON object");
            return -1;
        }
        if (req.value("action", "") == "same_unit_proof") {
            std::string q = req.at("prompt").get<std::string>();
            auto sh = interval_shape_cpp(q);
            if (!sh) return 0;
            json cfg = engine_teacher_config_cpp(teacher_cb, teacher_ctx);
            std::filesystem::path folder(req.at("folder").get<std::string>());
            json ev = same_unit_proof_cpp(folder, q, sh->slots, sh->forms, cfg, teacher_cb,
                                          teacher_ctx);
            *json_out = dup_string(ev.dump());
            return 1;
        }

        const json &item = req.contains("item") ? req["item"] : req;
        std::string guess = req.value("guess", "basic_math");
        auto res = interval_bind_reuse_cpp(store_path, item, guess, teacher_cb, teacher_ctx);
        if (!res) return 0;
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_interval_induction_qualify(const char *store_path, const char *req_json,
                                    anpm_engine_teacher_cb teacher_cb, void *teacher_ctx,
                                    char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !json_out) {
            set_error("Null argument to anpm_interval_induction_qualify");
            return -1;
        }
        json req = json::parse(req_json);
        if (!req.is_object()) {
            set_error("req_json must be a JSON object");
            return -1;
        }
        std::string action = req.value("action", "");
        if (action == "frame" || action == "shape") {
            std::string q = req.at("prompt").get<std::string>();
            auto sh = (action == "frame") ? interval_frame_cpp(q) : interval_shape_cpp(q);
            if (!sh) return 0;
            json slots_j = json::array();
            for (const auto &s : sh->slots) slots_j.push_back(slot_to_json(s));
            *json_out = dup_string(
                json{{"key", sh->key},
                     {"slots", slots_j},
                     {"forms", json::array({sh->forms.first, sh->forms.second})}}
                    .dump());
            return 1;
        }
        if (action == "literal") {
            auto lit = literal_cpp(req.at("source").get<std::string>(),
                                   req.at("prompt").get<std::string>());
            if (!lit) return 0;
            *json_out = dup_string(
                json{{"code_hex", to_hex(lit->code.data(), lit->code.size())},
                     {"perm", json::array({lit->perm[0], lit->perm[1], lit->perm[2]})},
                     {"value", lit->value}}
                    .dump());
            return 1;
        }
        if (action == "substitute") {
            const auto &v = req.at("values");
            std::array<int64_t, 3> vals = {v.at(0).get<int64_t>(), v.at(1).get<int64_t>(),
                                           v.at(2).get<int64_t>()};
            *json_out = dup_string(
                json{{"prompt", substitute_cpp(req.at("prompt").get<std::string>(), vals)}}.dump());
            return 1;
        }
        if (action == "supported_code") {
            Bytes code;
            if (req.contains("code_hex") && req["code_hex"].is_string()) {
                if (!from_hex(req["code_hex"].get<std::string>(), code)) return 0;
            } else if (req.contains("code") && req["code"].is_array()) {
                for (const auto &b : req["code"]) code.push_back(static_cast<uint8_t>(b.get<int>()));
            }
            bool ok = supported_code_cpp(code);
            *json_out = dup_string(json{{"supported", ok}}.dump());
            return ok ? 1 : 0;
        }
        if (action == "worked") {
            json cfg = engine_teacher_config_cpp(teacher_cb, teacher_ctx);
            auto [val, uid] = worked_probe_cpp(
                std::filesystem::path(req.at("folder").get<std::string>()),
                req.at("label").get<std::string>(), req.at("prompt").get<std::string>(), cfg,
                teacher_cb, teacher_ctx);
            *json_out = dup_string(json{{"value", val}, {"id", uid}}.dump());
            return 1;
        }

        /* Full moc_interval_induction.qualify(item, store, guess) */
        if (!store_path || !*store_path) {
            set_error("store_path required for interval induction qualify");
            return -1;
        }
        const json &item = req.contains("item") ? req["item"] : req;
        std::string guess = req.value("guess", "basic_math");

        if (item.value("image_present", false) ||
            !item.contains("teacher_id") || !item["teacher_id"].is_string() ||
            item["teacher_id"].get<std::string>().empty()) {
            return 0;
        }
        std::string fin = item.value("teacher_finish", "");
        if (fin != "eos" && fin != "stop") return 0;
        if (!item.contains("prompt") || !item["prompt"].is_string()) return 0;
        std::string q = item["prompt"].get<std::string>();
        if (!interval_shape_cpp(q).has_value()) return 0;

        json config = engine_teacher_config_cpp(teacher_cb, teacher_ctx);
        if (item.value("teacher_adapter", config.value("adapter", "")) !=
            config.value("adapter", "")) {
            return 0;
        }
        if (item.contains("teacher_identity") && !item["teacher_identity"].is_null() &&
            item["teacher_identity"] != config) {
            return 0;
        }

        if (auto linked = interval_bind_reuse_cpp(store_path, item, guess, teacher_cb, teacher_ctx)) {
            *json_out = dup_string(linked->dump());
            return 1;
        }

        auto lit = literal_cpp(item.value("teacher_answer", ""), q);
        if (!lit) return 0;
        auto parsed = interval_frame_cpp(q);
        if (!parsed) return 0;

        StoreHandle store(store_path);
        if (store.lookup_execution(parsed->key).has_value()) return 0;

        auto folder = interval_teacher_directory(item, store.path, config);
        ensure_dir(folder);
        FileLock lk;
        lk.acquire(folder / "learner.lock", true);

        std::vector<uint8_t> perm_vec = {lit->perm[0], lit->perm[1], lit->perm[2]};
        json initial;
        try {
            initial = verify_interval_cpp(folder, "source", q, lit->code, perm_vec, true, config,
                                          teacher_cb, teacher_ctx);
        } catch (const std::invalid_argument &e) {
            *json_out = dup_string(json{{"decision", "withheld"},
                                        {"rules", json::array()},
                                        {"reason", e.what()},
                                        {"proposed_domain", guess}}
                                       .dump());
            return 1;
        }

        struct FrameEntry {
            std::string prompt;
            json contract;
            std::vector<uint8_t> perm;
            json proof;
        };
        std::vector<FrameEntry> frames = {{q, parsed->key, perm_vec, initial}};
        json declines = json::object();
        json author_id = nullptr;
        std::map<std::string, std::string> drafts;

        if (!req.value("skip_variants", false)) {
            try {
                auto [aid, ds] = generate_variants_cpp(folder, q, config, teacher_cb, teacher_ctx);
                author_id = aid;
                drafts = std::move(ds);
            } catch (const std::invalid_argument &e) {
                declines["author"] = e.what();
            }
        }

        std::array<int64_t, 3> orig_vals = {parsed->slots[0].value, parsed->slots[1].value,
                                            parsed->slots[2].value};
        for (const auto &[name, text] : drafts) {
            auto other = interval_frame_cpp(text);
            bool dup_contract = false;
            if (other) {
                for (const auto &fr : frames) {
                    if (fr.contract == other->key) {
                        dup_contract = true;
                        break;
                    }
                }
            }
            if (!other || other->forms != parsed->forms || dup_contract) {
                declines[name] = "Duplicate frame or no complete set of same-unit durations.";
                continue;
            }
            std::array<int64_t, 3> assigned = {other->slots[0].value, other->slots[1].value,
                                               other->slots[2].value};
            std::vector<uint8_t> cand_perm;
            std::array<uint8_t, 3> p = {0, 1, 2};
            do {
                if (assigned[p[0]] == orig_vals[perm_vec[0]] &&
                    assigned[p[1]] == orig_vals[perm_vec[1]] &&
                    assigned[p[2]] == orig_vals[perm_vec[2]]) {
                    cand_perm = {p[0], p[1], p[2]};
                    break;
                }
            } while (std::next_permutation(p.begin(), p.end()));

            auto app = cand_perm.empty() ? std::nullopt : apply_cpp(lit->code, cand_perm, other->slots);
            if (cand_perm.empty() || !app || *app != lit->value) {
                declines[name] = "The quantities changed.";
                continue;
            }
            try {
                json proof = verify_interval_cpp(folder, name, text, lit->code, cand_perm, false,
                                                 config, teacher_cb, teacher_ctx);
                frames.push_back({text, other->key, cand_perm, std::move(proof)});
            } catch (const std::invalid_argument &e) {
                declines[name] = e.what();
            }
        }

        json frames_j = json::array();
        for (const auto &f : frames) {
            frames_j.push_back(
                {{"prompt", f.prompt}, {"contract", f.contract}, {"perm", f.perm}, {"proof", f.proof}});
        }
        std::string tid = item.at("teacher_id").get<std::string>();
        std::string code_hex = to_hex(lit->code.data(), lit->code.size());
        write_durable_json(folder / "proof.json",
                           {{"teacher_id", tid},
                            {"teacher_identity", config},
                            {"source_equation", item.value("teacher_answer", "")},
                            {"postfix", code_hex},
                            {"rewrite_author", author_id},
                            {"frames", frames_j},
                            {"withheld", declines}});

        json receipt = {{"teacher_request_id", tid},
                        {"evidence", folder.filename().string()},
                        {"validation",
                         "visible equation, signed roles, substitutions and opposite goal"}};
        auto old_g = store.lookup_execution(interval_graph_contract());
        if (old_g) {
            json prev = old_g->value("program", json::array());
            Bytes prev_code;
            if (!prev.is_array() || prev.size() != 2 || prev[0] != kIntervalVersion ||
                !prev[1].is_string() || !from_hex(prev[1].get<std::string>(), prev_code) ||
                !supported_code_cpp(prev_code)) {
                throw std::invalid_argument("Incompatible numerical graph.");
            }
        } else {
            store.admit(interval_graph_contract(), json::array({kIntervalVersion, code_hex}), receipt);
        }

        /* Publish original last for crash recovery */
        for (size_t idx = frames.size(); idx-- > 0;) {
            const auto &f = frames[idx];
            json prog = json::array({kIntervalVersion, to_hex(f.perm.data(), f.perm.size())});
            auto old_f = store.lookup_execution(f.contract);
            if (old_f && old_f->value("program", json()) != prog) {
                throw std::invalid_argument(
                    "A teacher proposal conflicts with an earlier duration binding.");
            }
            char *l_out = nullptr;
            (void)anpm_link_remember(store.path.c_str(), f.contract.dump().c_str(), "evaluate",
                                     interval_graph_contract().dump().c_str(), "whole,used_a,used_b",
                                     "duration", nullptr, nullptr, nullptr, &l_out);
            if (l_out) anpm_store_free(l_out);
            if (!old_f) store.admit(f.contract, prog, receipt);
        }

        *json_out = dup_string(
            json{{"decision", "admitted"},
                 {"rules", json::array()},
                 {"proposed_domain", guess},
                 {"contract_id", contract_id_cpp(parsed->key)},
                 {"component", contract_id_cpp(interval_graph_contract())},
                 {"frames", static_cast<int>(frames.size())},
                 {"withheld", declines},
                 {"reason",
                  "Verified a duration remainder with ordered operands and the opposite goal."}}
                .dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
