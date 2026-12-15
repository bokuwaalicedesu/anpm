#include "induced_internal.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <chrono>
#include <cstdlib>
#include <cstring>
#include <map>
#include <regex>
#include <set>
#include <unordered_map>
#include <unordered_set>

namespace anpm::induced_detail {

/* ============================================================================
 * 1. Shared ChoiceDimensions & router-cycle enqueue helper
 * ============================================================================ */

ChoiceDimensions::ChoiceDimensions(int c, int s) : choices(c), slots(s) {
    if (c < 1 || c > 32 || s < 1 || s > 16)
        throw std::invalid_argument("Counting requires 1–32 choices and 1–16 positions.");
}

namespace {

constexpr const char *kRouterFolder = "router-teaching-v1";
constexpr const char *kClauseVersion = "choice-clause-equivalence-v1";
constexpr const char *kClauseFormat = "verified-choice-clauses.v1";
constexpr uint8_t kTagChoice = 128;
constexpr uint8_t kTagSlot = 129;

constexpr const char *kFormFormat = "choice-role-operands.v1";
constexpr const char *kFormPolicy = "complete-source-spans-v1";
constexpr const char *kPinFormat = "choice-role-pin.v1";
constexpr const char *kRecheckFormat = "choice-role-recheck.v1";
constexpr const char *kVariableFormat = "choice-role-variable.v1";
constexpr size_t kMaxFormText = 1200;
constexpr size_t kMaxFormTokens = 240;
constexpr size_t kMaxFormNumerals = 12;

std::string router_teaching_mode(const fs::path &store_dir) {
    const char *env = std::getenv("ANPM_ROUTER_TEACHING");
    std::string mode = (env && *env) ? std::string(env) : std::string("auto");
    if (mode != "auto" && mode != "on" && mode != "off" && mode != "manual")
        throw std::invalid_argument("Unknown router teaching mode");
    if (mode == "auto") {
        const char *ckpt = std::getenv("ANPM_CHECKPOINT_DIR");
        fs::path personal;
        if (ckpt && *ckpt) {
            personal = expand_and_resolve(ckpt);
        } else {
            const char *xdg = std::getenv("XDG_STATE_HOME");
            if (xdg && *xdg) {
                personal = expand_and_resolve(std::string(xdg) + "/anpm/pathways");
            } else {
                personal = expand_and_resolve("~/.local/state/anpm/pathways");
            }
        }
        mode = (store_dir == personal) ? "on" : "off";
    }
    return mode;
}

json router_enqueue_no_kick(const fs::path &store_dir, const json &item) {
    if (router_teaching_mode(store_dir) == "off")
        return json{{"decision", "disabled"}};
    if (!item.is_object() || !item.contains("prompt") || !item["prompt"].is_string() ||
        !has_non_space(item["prompt"].get_ref<const std::string &>())) {
        throw std::invalid_argument("Missing original request");
    }
    std::string kind = item.at("kind").get<std::string>();
    std::string identity;
    if (kind == "facet" || kind == "inquiry" || kind == "boundary" || kind == "component") {
        identity = item.at("agenda_key").get<std::string>();
    } else if (item.contains("review_key") && item["review_key"].is_string()) {
        identity = item["review_key"].get<std::string>();
    } else {
        identity = item.at("teacher_id").get<std::string>();
    }
    std::string key_src = kind;
    key_src.push_back('\0');
    key_src += identity;
    std::string key = to_hex(sha256_sv(key_src));

    fs::path root = store_dir / kRouterFolder;
    FileLock mlock(root / "mail.lock");
    fs::path pending = root / "pending" / (key + ".json");
    fs::path done = root / "done" / (key + ".json");

    std::error_code ec;
    std::optional<json> existing;
    if (fs::is_regular_file(pending, ec)) existing = read_json_file(pending);
    else if (fs::is_regular_file(done, ec)) existing = read_json_file(done);

    bool duplicate = existing.has_value();
    if (duplicate && kind != "facet" && kind != "inquiry" && kind != "boundary" && kind != "component") {
        for (const char *k : {"kind", "prompt", "teacher_id", "teacher_answer", "teacher_module_sha256"}) {
            json a = existing->contains(k) ? (*existing)[k] : json(nullptr);
            json b = item.contains(k) ? item[k] : json(nullptr);
            if (!json_same(a, b))
                throw std::invalid_argument("Conflicting fallback observations claim the same teacher request ID");
        }
    }
    if (!duplicate) {
        ensure_dir_synced(pending.parent_path());
        json copy = item;
        copy["id"] = key;
        double now_s = std::chrono::duration<double>(
                           std::chrono::system_clock::now().time_since_epoch())
                           .count();
        copy["created_at"] = now_s;
        copy["attempts"] = 0;
        save_json_atomic(pending, copy);
    }
    return json{
        {"decision", duplicate ? "duplicate" : "queued"},
        {"id", key},
        {"work_id", key},
    };
}

bool independent_receipt(const json &receipt, const json &source, const json &previous_arr) {
    if (!receipt.is_object() || !receipt.contains("id") || !receipt["id"].is_string()) return false;
    const std::string &rid = receipt["id"].get_ref<const std::string &>();
    if (rid.empty()) return false;
    if (source.contains("teacher_id") && source["teacher_id"].is_string() &&
        rid == source["teacher_id"].get_ref<const std::string &>()) {
        return false;
    }
    if (previous_arr.is_array()) {
        for (const auto &w : previous_arr) {
            if (w.is_object() && w.contains("id") && w["id"].is_string() &&
                w["id"].get_ref<const std::string &>() == rid) {
                return false;
            }
        }
    }
    if (receipt.value("finish_reason", "") != "eos") return false;
    if (!teacher_valid_meter_cpp(receipt)) return false;
    std::string expected_adapter = source.value("teacher_adapter", "native");
    if (receipt.value("teacher_adapter", "") != expected_adapter) return false;
    if (source.contains("teacher_identity") && !source["teacher_identity"].is_null() &&
        (!source["teacher_identity"].is_object() || !source["teacher_identity"].empty())) {
        if (!receipt.contains("teacher_identity") ||
            !json_same(source["teacher_identity"], receipt["teacher_identity"])) {
            return false;
        }
    }
    return true;
}

json make_json_schema_ordered(const std::vector<std::pair<std::string, json>> &props) {
    json p = json::object();
    json req = json::array();
    for (const auto &[k, v] : props) {
        p[k] = v;
        req.push_back(k);
    }
    return json{
        {"type", "object"},
        {"properties", std::move(p)},
        {"required", std::move(req)},
        {"additionalProperties", false},
    };
}

u128 u128_perm(uint64_t n, uint64_t k) {
    if (n < k) return 0;
    u128 r = 1;
    for (uint64_t i = 0; i < k; ++i) r *= (n - i);
    return r;
}

u128 u128_comb(uint64_t n, uint64_t k) {
    if (k > n) return 0;
    if (k > n - k) k = n - k;
    u128 r = 1;
    for (uint64_t i = 1; i <= k; ++i) {
        r = (r * (n - k + i)) / i;
    }
    return r;
}

std::string replace_cp_span(std::string_view text, size_t cp_start, size_t cp_end,
                            std::string_view repl) {
    Utf8View v(text);
    if (cp_start > v.len()) cp_start = v.len();
    if (cp_end > v.len()) cp_end = v.len();
    if (cp_end < cp_start) cp_end = cp_start;
    return v.raw.substr(0, v.byte_pos[cp_start]) + std::string(repl) +
           v.raw.substr(v.byte_pos[cp_end]);
}

bool is_hex_32_to_64(std::string_view s) {
    return s.size() >= 32 && s.size() <= 64 &&
           s.find_first_not_of("0123456789abcdef") == std::string_view::npos;
}

} // namespace

/* ============================================================================
 * 2. moc_repeated_choices.py
 * ============================================================================ */

json repeated_choices_contract() {
    return json{
        {"domain", "basic_math"},
        {"operation", "count_ordered_independent_choices"},
        {"policy", "nonempty-positions-with-replacement-v1"},
    };
}

json repeated_choices_graph() {
    return json{
        {"schema", "anpm.grounded-dag.v1"},
        {"nodes",
         json::array({
             json{{"op", "choices_per_position"}, {"inputs", json::array()}},
             json{{"op", "ordered_position_count"}, {"inputs", json::array()}},
             json{{"op", "integer_power"}, {"inputs", json::array({0, 1})}},
         })},
        {"output", 2},
    };
}

namespace {

const std::array<const char *, 13> kChoiceWords = {
    "zero", "one", "two", "three", "four", "five", "six",
    "seven", "eight", "nine", "ten", "eleven", "twelve",
};

int parse_choice_number(std::string_view val) {
    bool all_digit = !val.empty();
    for (char c : val) {
        if (c < '0' || c > '9') { all_digit = false; break; }
    }
    if (all_digit) return std::stoi(std::string(val));
    for (int i = 0; i < static_cast<int>(kChoiceWords.size()); ++i) {
        if (val == kChoiceWords[i]) return i;
    }
    return -1;
}

const std::string &rc_object_pat() {
    static const std::string p =
        "(?:(?:possible|secret|distinct|different|ordered|access|valid)\\s+)*"
        "(?:codes?|sequences?|arrangements?|strings?|patterns?|configurations?|passwords?)";
    return p;
}

const std::string &rc_symbol_pat() {
    static const std::string p =
        "(?:colou?rs?|symbols?|letters?|digits?|choices?|options?|characters?)";
    return p;
}

const std::string &rc_place_pat() {
    static const std::string p = "(?:positions?|slots?|places?)";
    return p;
}

std::set<std::string> extract_symbol_kinds(const std::string &clause) {
    static const std::regex kSymRe("\\b" + rc_symbol_pat() + "\\b");
    std::set<std::string> kinds;
    for (std::sregex_iterator it(clause.begin(), clause.end(), kSymRe), end; it != end; ++it) {
        std::string w = it->str();
        if (!w.empty() && w.back() == 's') w.pop_back();
        if (w == "colour") w = "color";
        kinds.insert(std::move(w));
    }
    return kinds;
}

std::string regex_sub_with_cb(const std::string &input, const std::regex &rx,
                              const std::function<std::string(const std::smatch &)> &fn) {
    std::string out;
    size_t last = 0;
    for (std::sregex_iterator it(input.begin(), input.end(), rx), end; it != end; ++it) {
        size_t pos = static_cast<size_t>(it->position());
        size_t len = static_cast<size_t>(it->length());
        out.append(input, last, pos - last);
        out += fn(*it);
        last = pos + len;
    }
    out.append(input, last, input.size() - last);
    return out;
}

bool starts_with_math_operator(std::string_view sv) {
    size_t i = 0;
    while (i < sv.size() && (sv[i] == ' ' || sv[i] == '\t')) ++i;
    if (i >= sv.size()) return false;
    unsigned char c = static_cast<unsigned char>(sv[i]);
    if (c == '*' || c == '/' || c == '^' || c == '+' || c == '-') return true;
    // UTF-8 × (C3 97), ÷ (C3 B7), − (E2 88 92)
    if (i + 1 < sv.size() && c == 0xC3 &&
        (static_cast<unsigned char>(sv[i + 1]) == 0x97 ||
         static_cast<unsigned char>(sv[i + 1]) == 0xB7)) {
        return true;
    }
    if (i + 2 < sv.size() && c == 0xE2 &&
        static_cast<unsigned char>(sv[i + 1]) == 0x88 &&
        static_cast<unsigned char>(sv[i + 2]) == 0x92) {
        return true;
    }
    std::string tail = ascii_lower(sv.substr(i));
    auto match_word = [&](std::string_view w) {
        if (tail.rfind(w, 0) != 0) return false;
        if (tail.size() == w.size()) return true;
        unsigned char nxt = static_cast<unsigned char>(tail[w.size()]);
        return !(std::isalnum(nxt) || nxt == '_');
    };
    if (match_word("\\times") || match_word("\\cdot") || match_word("\\div") || match_word("times"))
        return true;
    return false;
}

} // namespace

std::optional<ChoiceDimensions> repeated_choices_bind_cpp(std::string_view prompt) {
    if (utf8_codepoints(prompt) > 600) return std::nullopt;
    std::string text = collapse_ws(ascii_lower(trim_ws(prompt)));
    static const std::regex kGamePrefix(
        R"(^in (?:the|a) game (?:of|called) [a-z][a-z0-9-]{0,24},\s*)");
    text = std::regex_replace(text, kGamePrefix, "");

    static const std::regex kSplitRe(
        R"([.!?;,]+|\s+and\s+(?=(?:no |all |each |every |the [a-z]+ may )))");
    std::vector<std::string> pieces;
    size_t last = 0;
    for (std::sregex_iterator it(text.begin(), text.end(), kSplitRe), end; it != end; ++it) {
        size_t pos = static_cast<size_t>(it->position());
        std::string piece = trim_ws(std::string_view(text).substr(last, pos - last));
        if (!piece.empty()) pieces.push_back(std::move(piece));
        last = pos + static_cast<size_t>(it->length());
    }
    {
        std::string piece = trim_ws(std::string_view(text).substr(last));
        if (!piece.empty()) pieces.push_back(std::move(piece));
    }

    static const std::string kNumber =
        "(?:[0-9]{1,2}|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)";
    static const std::regex kChoiceDim(
        "\\b(" + kNumber + ")\\s+(?:(?:different|distinct|available|possible)\\s+)?" + rc_symbol_pat() + "\\b");
    static const std::regex kPlaceDim(
        "\\b(" + kNumber + ")[ -]+(?:(?:ordered|labeled|labelled|numbered)\\s+)?" + rc_place_pat() + "\\b");
    static const std::regex kTarget(
        "^how many (?:" + rc_object_pat() + ")(?:(?: are (?:there|possible)| can (?:be (?:formed|made)|you (?:form|make))))?$");
    static const std::regex kFill(
        "^(?:no " + rc_place_pat() + " (?:can|may) be (?:left )?(?:empty|blank)|"
        "(?:each|every|all(?: the)?) " + rc_place_pat() + " (?:is|are|must be|has to be) (?:filled|occupied)|"
        "(?:each|every) " + rc_place_pat() + " (?:uses|holds|contains) (?:one|a single) " + rc_symbol_pat() + ")$");
    static const std::regex kRepeat(
        "^(?:(?:(?:a|the|each) )?" + rc_symbol_pat() + " (?:can|may) (?:be (?:repeated|reused)|repeat)|"
        "repetitions? (?:is|are) (?:allowed|permitted)|(?:with replacement|repeats allowed))$");
    static const std::string kLead = "(?:(?:an?|the) )?(?:" + rc_object_pat() + "|row|board|lock)";
    static const std::array<std::regex, 5> kDimStmts = {
        std::regex("^(?:" + kLead + " (?:has|uses|contains|provides) |there are |for (?:an?|the) row of )?(?:@slots|@choices)(?: per (?:slot|position))?$"),
        std::regex("^(?:" + kLead + " (?:has|uses|contains|provides) )?(?:@choices|@slots) and (?:has |uses )?(?:@choices|@slots)(?: per (?:slot|position))?$"),
        std::regex("^(?:" + rc_object_pat() + ") are (?:formed|made) by (?:placing|putting) (?:pegs|pieces|tokens) of @choices (?:in|into) @slots$"),
        std::regex("^(?:" + kLead + " (?:has|uses) )?@slots (?:using|with|from) @choices$"),
        std::regex("^(?:an? )?@slots (?:" + rc_object_pat() + ") (?:uses|has|can use) @choices$"),
    };
    static const std::regex kPerSlotOptions("^(?:each|every) " + rc_place_pat() + " (?:has|offers) @choices$");
    static const std::regex kPerSlotValue(
        "^(?:each|every) " + rc_place_pat() +
        " (?:uses|takes|holds|must (?:contain|hold)|is filled with) (?:one|any one) of (?:the )?@choices$");

    if (pieces.size() < 2 || !std::regex_match(pieces.back(), kTarget))
        return std::nullopt;

    std::vector<int> choices_vals, slots_vals;
    bool repeat = false, filled = false;
    std::set<std::string> choice_kinds, repeated_kinds, filled_kinds;

    for (size_t i = 0; i + 1 < pieces.size(); ++i) {
        std::string clause = pieces[i];
        if (clause.rfind("and ", 0) == 0) clause.erase(0, 4);
        if (std::regex_match(clause, kFill)) {
            auto ks = extract_symbol_kinds(clause);
            filled_kinds.insert(ks.begin(), ks.end());
            filled = true;
            continue;
        }
        if (std::regex_match(clause, kRepeat)) {
            auto ks = extract_symbol_kinds(clause);
            repeated_kinds.insert(ks.begin(), ks.end());
            repeat = true;
            continue;
        }
        clause = regex_sub_with_cb(clause, kChoiceDim, [&](const std::smatch &m) -> std::string {
            choices_vals.push_back(parse_choice_number(m[1].str()));
            auto ks = extract_symbol_kinds(m[0].str());
            choice_kinds.insert(ks.begin(), ks.end());
            return "@choices";
        });
        clause = regex_sub_with_cb(clause, kPlaceDim, [&](const std::smatch &m) -> std::string {
            slots_vals.push_back(parse_choice_number(m[1].str()));
            return "@slots";
        });
        if (std::regex_match(clause, kPerSlotValue)) {
            filled = true;
        } else if (std::regex_match(clause, kPerSlotOptions)) {
            for (const auto &k : choice_kinds) {
                if (k != "choice" && k != "option") return std::nullopt;
            }
        } else {
            bool any_ok = false;
            for (const auto &rx : kDimStmts) {
                if (std::regex_match(clause, rx)) { any_ok = true; break; }
            }
            if (!any_ok) return std::nullopt;
        }
    }

    for (const auto &k : repeated_kinds) {
        if (!choice_kinds.count(k)) return std::nullopt;
    }
    for (const auto &k : filled_kinds) {
        if (!choice_kinds.count(k)) return std::nullopt;
    }
    if (!repeat || !filled || choices_vals.size() != 1 || slots_vals.size() != 1)
        return std::nullopt;
    int c = choices_vals[0], s = slots_vals[0];
    if (c >= 1 && c <= 32 && s >= 1 && s <= 16)
        return ChoiceDimensions(c, s);
    return std::nullopt;
}

std::optional<u128> repeated_choices_conclusion_cpp(std::string_view answer) {
    if (utf8_codepoints(answer) > 10000) return std::nullopt;
    static const std::regex kHedgeRe(
        R"(\b(?:maybe|approximately|assuming|instead|unclear|whether|might)\b)",
        std::regex::ECMAScript | std::regex::icase);
    std::string ans_s(answer);
    if (std::regex_search(ans_s, kHedgeRe)) return std::nullopt;

    auto erase_all = [](std::string &s, std::string_view needle) {
        size_t pos = 0;
        while ((pos = s.find(needle, pos)) != std::string::npos) {
            s.erase(pos, needle.size());
        }
    };
    std::string text = ans_s;
    erase_all(text, "**");
    erase_all(text, "$");
    erase_all(text, "\\,");
    erase_all(text, "\\!");

    // Strip thousands commas: (?<=\d),(?=\d{3}\b)
    {
        std::string cleaned;
        cleaned.reserve(text.size());
        for (size_t i = 0; i < text.size(); ++i) {
            if (text[i] == ',' && i > 0 && std::isdigit(static_cast<unsigned char>(text[i - 1])) &&
                i + 3 < text.size() &&
                std::isdigit(static_cast<unsigned char>(text[i + 1])) &&
                std::isdigit(static_cast<unsigned char>(text[i + 2])) &&
                std::isdigit(static_cast<unsigned char>(text[i + 3])) &&
                (i + 4 == text.size() ||
                 !(std::isalnum(static_cast<unsigned char>(text[i + 4])) || text[i + 4] == '_'))) {
                continue;
            }
            cleaned.push_back(text[i]);
        }
        text = std::move(cleaned);
    }

    static const std::regex kLatexWrap(R"(\\(?:boxed|text|mathrm)\{([^{}]+)\})");
    text = std::regex_replace(text, kLatexWrap, "$1");
    static const std::regex kLatexBrack(R"(\\[\[\]()])");
    text = std::regex_replace(text, kLatexBrack, "");

    static const std::string kClaimPat =
        "(?:answer|result|total|number of (?:possible )?" + rc_object_pat() + ")";
    static const std::string kNumPat = R"(([+-]?[0-9]+(?:\.[0-9]+)?))";
    static const std::regex kLabelRe(
        "\\b" + kClaimPat + "\\s*(?:is\\b|[:=])\\s*" + kNumPat,
        std::regex::ECMAScript | std::regex::icase);
    static const std::regex kEqNumRe("=\\s*" + kNumPat);
    static const std::regex kValidLitRe(R"(^[+]?[0-9]{1,30}(?:\.0+)?$)");

    std::vector<u128> labels;
    for (std::sregex_iterator it(text.begin(), text.end(), kLabelRe), end; it != end; ++it) {
        std::string literal = (*it)[1].str();
        size_t match_end = static_cast<size_t>(it->position() + it->length());
        size_t nl = text.find('\n', match_end);
        std::string remainder = (nl == std::string::npos) ? text.substr(match_end)
                                                          : text.substr(match_end, nl - match_end);
        if (starts_with_math_operator(remainder)) {
            std::string last_lit;
            size_t last_end = 0;
            bool found_eq = false;
            for (std::sregex_iterator eq(remainder.begin(), remainder.end(), kEqNumRe), eq_end;
                 eq != eq_end; ++eq) {
                found_eq = true;
                last_lit = (*eq)[1].str();
                last_end = static_cast<size_t>(eq->position() + eq->length());
            }
            if (!found_eq || starts_with_math_operator(std::string_view(remainder).substr(last_end)))
                return std::nullopt;
            literal = std::move(last_lit);
        }
        if (!std::regex_match(literal, kValidLitRe)) return std::nullopt;
        if (!literal.empty() && literal[0] == '+') literal.erase(0, 1);
        size_t dot = literal.find('.');
        if (dot != std::string::npos) literal.resize(dot);
        auto parsed = parse_u128(literal);
        if (!parsed.has_value()) return std::nullopt;
        labels.push_back(*parsed);
    }

    // Match ending integer with exact lookbehind/lookahead semantics
    static const std::regex kEndSuffixRe(
        "^(?:\\s+(?:possible\\s+)?(?:" + rc_object_pat() + "|ways|outcomes))?[.!]?\\s*$",
        std::regex::ECMAScript | std::regex::icase);
    static const std::regex kEndPrefixRe(
        "(?:^|[=:]\\s*|\\b(?:are|is|yields|gives)\\s+)$",
        std::regex::ECMAScript | std::regex::icase);

    std::optional<u128> ending_val;
    size_t i = 0;
    while (i < text.size()) {
        if (std::isdigit(static_cast<unsigned char>(text[i]))) {
            size_t j = i;
            while (j < text.size() && std::isdigit(static_cast<unsigned char>(text[j]))) ++j;
            size_t dlen = j - i;
            bool lb_ok = (i == 0 || (!std::isdigit(static_cast<unsigned char>(text[i - 1])) &&
                                     text[i - 1] != '.' && text[i - 1] != '-'));
            bool la_ok = (j == text.size() ||
                          !(std::isdigit(static_cast<unsigned char>(text[j])) ||
                            (text[j] == '.' && j + 1 < text.size() &&
                             std::isdigit(static_cast<unsigned char>(text[j + 1])))));
            if (dlen >= 1 && dlen <= 30 && lb_ok && la_ok) {
                std::string suffix = text.substr(j);
                std::string prefix = text.substr(0, i);
                if (std::regex_match(suffix, kEndSuffixRe) &&
                    std::regex_search(prefix, kEndPrefixRe)) {
                    ending_val = parse_u128(std::string_view(text).substr(i, dlen));
                    break;
                }
            }
            i = j;
        } else {
            ++i;
        }
    }
    if (!ending_val.has_value()) return std::nullopt;
    for (u128 v : labels) {
        if (v != *ending_val) return std::nullopt;
    }
    return ending_val;
}

u128 repeated_choices_execute_cpp(const json &graph_obj, const ChoiceDimensions &dims,
                                  json *stages_out) {
    if (!json_same(graph_obj, repeated_choices_graph()))
        throw std::invalid_argument("The choices program has unknown operations or operand order.");
    std::vector<u128> values;
    const auto &nodes = graph_obj.at("nodes");
    for (size_t i = 0; i < nodes.size(); ++i) {
        const auto &node = nodes[i];
        std::string op = node.at("op").get<std::string>();
        const auto &in_idx = node.at("inputs");
        std::vector<u128> inputs;
        for (const auto &idx : in_idx) inputs.push_back(values.at(idx.get<size_t>()));
        u128 value = 0;
        if (op == "choices_per_position") value = static_cast<u128>(dims.choices);
        else if (op == "ordered_position_count") value = static_cast<u128>(dims.slots);
        else value = u128_pow(static_cast<uint64_t>(inputs[0]), static_cast<uint64_t>(inputs[1]));
        values.push_back(value);
        if (stages_out) {
            auto u128_json = [](u128 x) -> json {
                if (x <= static_cast<u128>(std::numeric_limits<uint64_t>::max()))
                    return json(static_cast<uint64_t>(x));
                return json(u128_to_string(x));
            };
            json in_vals = json::array();
            for (u128 v : inputs) in_vals.push_back(u128_json(v));
            stages_out->push_back(json{
                {"key", "choice_node_" + std::to_string(i)},
                {"label", op},
                {"status", "ok"},
                {"details",
                 {
                     {"node", i},
                     {"operation", op},
                     {"operand_nodes", in_idx},
                     {"input_value", std::move(in_vals)},
                     {"output_value", u128_json(value)},
                 }},
            });
        }
    }
    return values.at(graph_obj.at("output").get<size_t>());
}

/* ============================================================================
 * 3. moc_choice_role_forms.py
 * ============================================================================ */

namespace {

struct WordEntry {
    std::string word; // space-separated lowercase
    int value;
};

const std::vector<WordEntry> &form_word_table() {
    static const std::vector<WordEntry> tbl = [] {
        static const std::array<const char *, 20> kSmall = {
            "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
            "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
            "seventeen", "eighteen", "nineteen",
        };
        std::vector<WordEntry> v;
        for (int i = 0; i < 20; ++i) v.push_back({kSmall[i], i});
        for (auto [tens, name] : {std::pair{20, "twenty"}, std::pair{30, "thirty"}}) {
            v.push_back({name, tens});
            for (int i = 1; i < 10; ++i) {
                v.push_back({std::string(name) + " " + kSmall[i], tens + i});
            }
        }
        std::sort(v.begin(), v.end(), [](const WordEntry &a, const WordEntry &b) {
            if (a.word.size() != b.word.size()) return a.word.size() > b.word.size();
            return a.word < b.word;
        });
        return v;
    }();
    return tbl;
}

struct FormToken {
    std::string key;
    size_t start = 0; // codepoint index
    size_t end = 0;
    std::optional<int> value;
};

std::string translate_form_punct(std::string_view folded) {
    Utf8View v(folded);
    std::string out;
    out.reserve(folded.size());
    for (size_t i = 0; i < v.len(); ++i) {
        char32_t cp = v.cps[i];
        if (cp == 0x2019 || cp == 0x2018) out.push_back('\'');
        else if (cp == 0x2013 || cp == 0x2011) out.push_back('-');
        else out.append(v.raw, v.byte_pos[i], v.byte_pos[i + 1] - v.byte_pos[i]);
    }
    return out;
}

std::vector<FormToken> tokenize_form(std::string_view prompt) {
    auto numbers = number_spans_cpp(prompt);
    if (numbers.empty()) return {};
    Utf8View v(prompt);
    for (char32_t cp : v.cps) {
        if (cp < 32 && !is_unicode_space_cp(cp)) return {};
    }
    std::vector<FormToken> tokens;
    auto scan_literals = [&](size_t from, size_t to) {
        size_t i = from;
        while (i < to) {
            char32_t cp = v.cps[i];
            if (is_unicode_space_cp(cp)) { ++i; continue; }
            size_t j = i;
            if (is_unicode_alpha_cp(cp)) {
                while (j < to && is_unicode_alpha_cp(v.cps[j])) ++j;
            } else if (is_unicode_digit_cp(cp)) {
                while (j < to && is_unicode_digit_cp(v.cps[j])) ++j;
            } else {
                j = i + 1;
            }
            std::string key = "w" + translate_form_punct(unicode_casefold(v.slice(i, j)));
            tokens.push_back(FormToken{std::move(key), i, j, std::nullopt});
            i = j;
        }
    };
    size_t at = 0;
    for (const auto &n : numbers) {
        scan_literals(at, n.start);
        tokens.push_back(FormToken{"#", n.start, n.end, n.value});
        at = n.end;
    }
    scan_literals(at, v.len());
    if (tokens.size() > kMaxFormTokens) return {};
    return tokens;
}

std::optional<std::pair<std::vector<FormToken>, json>> form_frame(std::string_view prompt) {
    auto tokens = tokenize_form(prompt);
    if (tokens.empty()) return std::nullopt;
    std::vector<std::pair<std::string, std::vector<FormToken>>> clauses;
    std::vector<FormToken> clause;
    for (const auto &tok : tokens) {
        if (tok.key == "w." || tok.key == "w?") {
            if (!clause.empty()) {
                clauses.emplace_back(tok.key, std::move(clause));
                clause.clear();
            }
        } else {
            clause.push_back(tok);
        }
    }
    if (!clause.empty()) clauses.emplace_back("w.", std::move(clause));

    std::vector<size_t> questions;
    for (size_t i = 0; i < clauses.size(); ++i) {
        if (clauses[i].first == "w?") questions.push_back(i);
    }
    if (questions.size() == 1 && questions[0] == clauses.size() - 1) {
        auto last = std::move(clauses.back());
        clauses.pop_back();
        clauses.insert(clauses.begin(), std::move(last));
    }

    std::vector<FormToken> ordered;
    json sig = json::array();
    for (const auto &[mark, content] : clauses) {
        json keys = json::array();
        for (const auto &tok : content) {
            ordered.push_back(tok);
            keys.push_back(tok.key);
        }
        sig.push_back(json::array({mark, std::move(keys)}));
    }
    std::string lang_id = json_digest(sig);
    json contract = {
        {"domain", "basic_math"},
        {"operation", "bind_ordered_choice_roles"},
        {"policy", kFormPolicy},
        {"language_id", std::move(lang_id)},
    };
    return std::make_pair(std::move(ordered), std::move(contract));
}

std::pair<size_t, size_t> parse_bounds(const json &span) {
    const json *a = nullptr;
    const json *b = nullptr;
    if (span.is_object() && span.contains("start") && span.contains("end")) {
        a = &span["start"];
        b = &span["end"];
    } else if (span.is_array() && span.size() == 2) {
        a = &span[0];
        b = &span[1];
    } else {
        throw std::invalid_argument("A learned role must identify a source span.");
    }
    int64_t sa = 0, sb = 0;
    if (!is_strict_int64(*a, sa) || !is_strict_int64(*b, sb) || sa < 0 || sb < 0)
        throw std::invalid_argument("A learned role must identify a source span.");
    return {static_cast<size_t>(sa), static_cast<size_t>(sb)};
}

std::vector<std::pair<size_t, size_t>> parse_locations(const json &value) {
    if (value.is_array() && !value.empty() && !is_strict_int(value[0])) {
        std::vector<std::pair<size_t, size_t>> out;
        for (const auto &piece : value) out.push_back(parse_bounds(piece));
        return out;
    }
    return {parse_bounds(value)};
}

std::string regex_escape_local(std::string_view s) {
    std::string out;
    out.reserve(s.size() * 2);
    for (char c : s) {
        switch (c) {
        case '\\': case '.': case '^': case '$': case '|': case '?': case '*':
        case '+': case '(': case ')': case '[': case ']': case '{': case '}':
            out.push_back('\\');
            out.push_back(c);
            break;
        default:
            out.push_back(c);
            break;
        }
    }
    return out;
}

Bytes build_form_instructions(std::string_view prompt, const std::vector<FormToken> &tokens,
                              const json &choices, const json &slots,
                              const std::vector<std::string> &fixed_roles) {
    Utf8View pv(prompt);
    std::vector<FormToken> numbers;
    std::vector<uint8_t> codes;
    for (const auto &tok : tokens) {
        if (tok.value.has_value()) {
            numbers.push_back(tok);
            codes.push_back(static_cast<uint8_t>(*tok.value));
        }
    }
    uint8_t enum_count = 0, first = 0, last = 0;
    std::map<std::string, int> roles;

    struct RoleSpec { const char *name; const json *supplied; uint8_t tag; };
    std::array<RoleSpec, 2> specs = {{{ "choices", &choices, kTagChoice }, { "slots", &slots, kTagSlot }}};

    for (const auto &rs : specs) {
        const json &supplied = *rs.supplied;
        if (supplied.is_object() && supplied.value("kind", "") == "enumeration") {
            auto [start, end] = parse_bounds(supplied);
            std::vector<size_t> matches;
            for (size_t i = 0; i < tokens.size(); ++i) {
                if (start <= tokens[i].start && tokens[i].end <= end) matches.push_back(i);
            }
            bool contiguous = !matches.empty();
            for (size_t k = 1; k < matches.size(); ++k) {
                if (matches[k] != matches[k - 1] + 1) { contiguous = false; break; }
            }
            std::vector<std::string> items;
            bool items_ok = supplied.contains("items") && supplied["items"].is_array() &&
                            supplied["items"].size() >= 2 && supplied["items"].size() <= 32;
            int64_t val_i = -1;
            if (items_ok && (!supplied.contains("value") || !is_strict_int64(supplied["value"], val_i) ||
                             static_cast<size_t>(val_i) != supplied["items"].size())) {
                items_ok = false;
            }
            std::set<std::string> unique_items;
            if (items_ok) {
                for (const auto &it : supplied["items"]) {
                    if (!it.is_string() || !has_non_space(it.get_ref<const std::string &>())) {
                        items_ok = false;
                        break;
                    }
                    std::string s = trim_ws(it.get_ref<const std::string &>());
                    unique_items.insert(unicode_casefold(s));
                    items.push_back(std::move(s));
                }
                if (unique_items.size() != items.size()) items_ok = false;
            }
            if (std::string_view(rs.name) != "choices" || matches.empty() || !contiguous ||
                tokens[matches.front()].start != start || tokens[matches.back()].end != end ||
                !items_ok) {
                throw std::invalid_argument("The enumerated source and teacher's distinct alternatives disagree.");
            }
            std::string selected_text = unicode_casefold(trim_ws(pv.slice(start, end)));
            std::string alt_pat = "^";
            for (size_t k = 0; k < items.size(); ++k) {
                if (k) alt_pat += R"(\s*(?:,\s*(?:or\s+)?|\bor\s+)\s*)";
                alt_pat += regex_escape_local(unicode_casefold(items[k]));
            }
            alt_pat += "$";
            std::regex alt_re(alt_pat);
            if (!std::regex_match(selected_text, alt_re))
                throw std::invalid_argument("Listed alternatives do not exactly cover their source.");
            enum_count = static_cast<uint8_t>(items.size());
            first = static_cast<uint8_t>(matches.front());
            last = static_cast<uint8_t>(matches.back());
            roles[rs.name] = static_cast<int>(items.size());
            continue;
        }

        auto loc_vec = parse_locations(supplied);
        std::set<std::pair<size_t, size_t>> loc_set(loc_vec.begin(), loc_vec.end());
        std::vector<size_t> matched;
        for (size_t i = 0; i < numbers.size(); ++i) {
            if (loc_set.count({numbers[i].start, numbers[i].end})) matched.push_back(i);
        }
        if (matched.empty() || matched.size() != loc_set.size())
            throw std::invalid_argument("Teacher's operand is not a complete cardinal in this source.");
        std::set<int> vals;
        for (size_t idx : matched) {
            if (codes[idx] >= kTagChoice)
                throw std::invalid_argument("Role labels overlap or disagree about a repeated operand.");
            vals.insert(*numbers[idx].value);
        }
        if (vals.size() != 1)
            throw std::invalid_argument("Role labels overlap or disagree about a repeated operand.");

        std::vector<json> declared;
        if (supplied.is_array() && !supplied.empty() && supplied[0].is_object()) {
            for (const auto &el : supplied) declared.push_back(el);
        } else {
            declared.push_back(supplied);
        }
        for (const auto &piece : declared) {
            if (!piece.is_object()) continue;
            auto b = parse_bounds(piece);
            auto it = std::find_if(numbers.begin(), numbers.end(),
                                   [&](const FormToken &n) { return n.start == b.first && n.end == b.second; });
            if (it == numbers.end())
                throw std::invalid_argument("The teacher's proposed operand disagrees with its source span.");
            std::string src_txt = pv.slice(it->start, it->end);
            int64_t pval = *it->value;
            if (piece.contains("value") && (!is_strict_int64(piece["value"], pval) || pval != *it->value))
                throw std::invalid_argument("The teacher's proposed operand disagrees with its source span.");
            if (piece.contains("text") && (!piece["text"].is_string() || piece["text"].get_ref<const std::string &>() != src_txt))
                throw std::invalid_argument("The teacher's proposed operand disagrees with its source span.");
        }
        roles[rs.name] = *numbers[matched[0]].value;
        for (size_t idx : matched) codes[idx] = rs.tag;
    }

    ChoiceDimensions(roles.at("choices"), roles.at("slots"));
    for (const auto &fr : fixed_roles) {
        if (!roles.count(fr)) throw std::invalid_argument("Invalid pinned role.");
    }
    auto has_fixed = [&](const char *name) {
        return std::find(fixed_roles.begin(), fixed_roles.end(), name) != fixed_roles.end();
    };
    Bytes out;
    out.reserve(5 + codes.size());
    out.push_back(enum_count);
    out.push_back(first);
    out.push_back(last);
    out.push_back(has_fixed("choices") ? static_cast<uint8_t>(roles["choices"]) : 0);
    out.push_back(has_fixed("slots") ? static_cast<uint8_t>(roles["slots"]) : 0);
    out.insert(out.end(), codes.begin(), codes.end());
    return out;
}

json guard_contract(const std::string &rule, int mask) {
    return json{{"domain", "basic_math"}, {"operation", "choice_role_dependency"}, {"rule", rule}, {"mask", mask}};
}

json recheck_contract(const std::string &rule, const std::string &role, int value) {
    return json{{"domain", "basic_math"}, {"operation", "choice_role_recheck"}, {"rule", rule}, {"role", role}, {"value", value}};
}

json variable_contract(const std::string &rule, const std::string &role) {
    return json{{"domain", "basic_math"}, {"operation", "choice_role_variable"}, {"rule", rule}, {"role", role}};
}

std::array<int, 2> read_form_guards(anpm_store *store, const std::string &rule) {
    std::array<int, 2> pins = {0, 0};
    for (int mask : {1, 2, 3}) {
        auto row = store_lookup_execution_cpp(store, guard_contract(rule, mask));
        if (!row.has_value()) continue;
        if (!row->contains("program") || !(*row)["program"].is_array() ||
            (*row)["program"].size() != 2 || (*row)["program"][0] != kPinFormat ||
            !(*row)["program"][1].is_string()) {
            throw std::invalid_argument("Unrecognized learned role guard.");
        }
        Bytes vals;
        if (!from_hex((*row)["program"][1].get_ref<const std::string &>(), vals) || vals.size() != 2)
            throw std::invalid_argument("Invalid role guard.");
        int calc_mask = (vals[0] ? 1 : 0) | (vals[1] ? 2 : 0);
        if (calc_mask != mask) throw std::invalid_argument("Invalid role guard.");
        for (int i = 0; i < 2; ++i) {
            if (vals[i] && pins[i] != 0 && pins[i] != vals[i])
                throw std::invalid_argument("Incompatible dependency evidence.");
            if (vals[i]) pins[i] = vals[i];
        }
    }
    return pins;
}

void validate_variable_proof(const std::string &rule, const std::string &name, const json &proof,
                             const std::function<bool(const std::string &)> &eligible_source,
                             std::array<int, 2> observed_values, const std::string &teacher_id) {
    int idx = (name == "choices") ? 0 : 1;
    std::string target_id = contract_id_cpp(repeated_choices_contract());
    if (!proof.is_object() ||
        proof.value("target_contract_id", "") != target_id ||
        proof.value("source_form_id", "") != rule ||
        !proof.contains("source_independent") || !proof["source_independent"].is_boolean() || !proof["source_independent"].get<bool>() ||
        !proof.contains("no_secondary_dependency") || !proof["no_secondary_dependency"].is_boolean() || !proof["no_secondary_dependency"].get<bool>() ||
        !proof.contains("source_choices") || !proof.contains("source_slots")) {
        throw std::invalid_argument("Symbolic supervision lacks a matching source, target or independent role.");
    }
    int64_t sc = 0, ss = 0;
    if (!is_strict_int64(proof["source_choices"], sc) || !is_strict_int64(proof["source_slots"], ss) ||
        sc != observed_values[0] || ss != observed_values[1]) {
        throw std::invalid_argument("Symbolic supervision lacks a matching source, target or independent role.");
    }
    if (!proof.contains("source_clause") || !proof["source_clause"].is_string() ||
        !has_non_space(proof["source_clause"].get_ref<const std::string &>()) ||
        !eligible_source(proof["source_clause"].get_ref<const std::string &>())) {
        throw std::invalid_argument("The symbolic source clause must contain the original operand.");
    }
    if (!proof.contains("contrasts") || !proof["contrasts"].is_array() || proof["contrasts"].size() != 2 ||
        !proof.contains("witnesses") || !proof["witnesses"].is_array() || proof["witnesses"].size() != 4) {
        throw std::invalid_argument("Source permission requires two scope contrasts and four numerical checks.");
    }

    std::vector<int> changed;
    std::vector<std::string> ids;
    ids.push_back(teacher_id);
    if (!proof.contains("symbolic_request_id") || !proof["symbolic_request_id"].is_string() ||
        proof["symbolic_request_id"].get_ref<const std::string &>().empty()) {
        throw std::invalid_argument("The held-back role change and native IDs must be independent.");
    }
    ids.push_back(proof["symbolic_request_id"].get<std::string>());
    for (const auto &ct : proof["contrasts"]) {
        if (!ct.is_string() || ct.get_ref<const std::string &>().empty())
            throw std::invalid_argument("The held-back role change and native IDs must be independent.");
        ids.push_back(ct.get<std::string>());
    }
    for (const auto &w : proof["witnesses"]) {
        int64_t val = 0;
        if (!w.is_object() || !w.contains("value") || !is_strict_int64(w["value"], val))
            throw std::invalid_argument("A variable-role witness failed source-specific verification.");
        auto vals = observed_values;
        vals[idx] = static_cast<int>(val);
        ChoiceDimensions dims(vals[0], vals[1]);
        u128 expected = u128_pow(static_cast<uint64_t>(dims.choices), static_cast<uint64_t>(dims.slots));
        auto matches_u128 = [&](const json &jv) -> bool {
            if (jv.is_boolean()) return false;
            if (jv.is_number_unsigned()) return static_cast<u128>(jv.get<uint64_t>()) == expected;
            if (jv.is_number_integer()) return jv.get<int64_t>() >= 0 && static_cast<u128>(jv.get<int64_t>()) == expected;
            if (jv.is_string()) { auto p = parse_u128(jv.get_ref<const std::string &>()); return p && *p == expected; }
            return false;
        };
        if (val == observed_values[idx] ||
            !w.contains("expected") || !matches_u128(w["expected"]) ||
            !w.contains("observed") || !matches_u128(w["observed"]) ||
            !w.contains("teacher_id") || !w["teacher_id"].is_string() ||
            w["teacher_id"].get_ref<const std::string &>().empty()) {
            throw std::invalid_argument("A variable-role witness failed source-specific verification.");
        }
        ids.push_back(w["teacher_id"].get<std::string>());
        changed.push_back(static_cast<int>(val));
    }
    std::set<int> uniq_changed(changed.begin(), changed.end());
    std::set<std::string> uniq_ids(ids.begin(), ids.end());
    int64_t hb = 0;
    if (uniq_changed.size() != 4 ||
        !proof.contains("heldback_value") || !is_strict_int64(proof["heldback_value"], hb) ||
        changed.back() != hb || uniq_ids.size() != ids.size()) {
        throw std::invalid_argument("The held-back role change and native IDs must be independent.");
    }
}

json record_form_changes(anpm_store *store, const std::string &rule,
                         const Bytes &old_code, const Bytes &new_code,
                         const json &evidence, std::array<int, 2> observed_values,
                         const std::map<std::string, std::function<bool(const std::string &)>> &role_sources) {
    if (old_code.size() != new_code.size() ||
        !std::equal(old_code.begin(), old_code.begin() + 3, new_code.begin()) ||
        !std::equal(old_code.begin() + 5, old_code.end(), new_code.begin() + 5)) {
        throw std::invalid_argument("Incompatible role labels for the same complete source form.");
    }
    auto previous = read_form_guards(store, rule);
    std::array<uint8_t, 2> additions = {0, 0};

    std::set<std::string> fixed_set, dep_set;
    if (evidence.contains("fixed_roles") && evidence["fixed_roles"].is_array()) {
        for (const auto &v : evidence["fixed_roles"]) if (v.is_string()) fixed_set.insert(v.get<std::string>());
    }
    if (evidence.contains("dependent_roles") && evidence["dependent_roles"].is_array()) {
        for (const auto &v : evidence["dependent_roles"]) if (v.is_string()) dep_set.insert(v.get<std::string>());
    }
    for (const auto &d : dep_set) {
        if (!fixed_set.count(d))
            throw std::invalid_argument("A dependent role must have a source-qualified fixed value.");
    }

    static constexpr std::array<const char *, 2> kRoleNames = {"choices", "slots"};
    for (int i = 0; i < 2; ++i) {
        uint8_t pin = new_code[3 + i];
        if ((pin && old_code[3 + i] != 0 && old_code[3 + i] != pin) ||
            (pin && previous[i] != 0 && previous[i] != pin)) {
            throw std::invalid_argument("Conflicting numerical values for a dependent role.");
        }
        if (pin && (!old_code[3 + i] || dep_set.count(kRoleNames[i])) && !previous[i]) {
            additions[i] = pin;
        }
    }

    std::vector<std::pair<std::string, int>> exceptions;
    if (evidence.contains("requalified_values") && evidence["requalified_values"].is_object()) {
        for (auto it = evidence["requalified_values"].begin(); it != evidence["requalified_values"].end(); ++it) {
            const std::string &name = it.key();
            if ((name != "choices" && name != "slots") || !it.value().is_array())
                throw std::invalid_argument("Invalid numerical requalification.");
            int i = (name == "choices") ? 0 : 1;
            if (!old_code[3 + i] || previous[i] || additions[i] || dep_set.count(name)) continue;
            std::map<int, std::string> verified;
            for (const auto &w : it.value()) {
                int64_t n = 0;
                if (!w.is_object() || !w.contains("value") || !is_strict_int64(w["value"], n) ||
                    !w.contains("teacher_id") || !w["teacher_id"].is_string() ||
                    w["teacher_id"].get_ref<const std::string &>().empty() || n == old_code[3 + i]) {
                    throw std::invalid_argument("Requalification needs a new source value and teacher receipt.");
                }
                auto vals = observed_values;
                vals[i] = static_cast<int>(n);
                ChoiceDimensions dims(vals[0], vals[1]);
                u128 expected = u128_pow(static_cast<uint64_t>(dims.choices), static_cast<uint64_t>(dims.slots));
                auto matches_u128 = [&](const json &jv) -> bool {
                    if (jv.is_boolean()) return false;
                    if (jv.is_number_unsigned()) return static_cast<u128>(jv.get<uint64_t>()) == expected;
                    if (jv.is_number_integer()) return jv.get<int64_t>() >= 0 && static_cast<u128>(jv.get<int64_t>()) == expected;
                    if (jv.is_string()) { auto p = parse_u128(jv.get_ref<const std::string &>()); return p && *p == expected; }
                    return false;
                };
                if (!w.contains("expected") || !matches_u128(w["expected"]) ||
                    !w.contains("observed") || !matches_u128(w["observed"])) {
                    throw std::invalid_argument("Changed source failed independent numerical verification.");
                }
                verified[static_cast<int>(n)] = w["teacher_id"].get<std::string>();
            }
            std::set<std::string> uniq_tids;
            for (const auto &[_, tid] : verified) uniq_tids.insert(tid);
            if (verified.size() < 2 || uniq_tids.size() != verified.size())
                throw std::invalid_argument("Requalification requires distinct changed values and native receipts.");
            for (const auto &[nv, _] : verified) exceptions.emplace_back(name, nv);
        }
    }

    std::vector<std::string> released;
    if (evidence.contains("variable_roles") && evidence["variable_roles"].is_object()) {
        for (auto it = evidence["variable_roles"].begin(); it != evidence["variable_roles"].end(); ++it) {
            const std::string &name = it.key();
            if (name != "choices" && name != "slots")
                throw std::invalid_argument("Unknown variable role.");
            int i = (name == "choices") ? 0 : 1;
            if (!old_code[3 + i] || previous[i] || additions[i] || dep_set.count(name)) continue;
            validate_variable_proof(rule, name, it.value(), role_sources.at(name), observed_values,
                                    evidence.at("teacher_request_id").get<std::string>());
            released.push_back(name);
        }
    }

    if (additions[0] || additions[1]) {
        int mask = (additions[0] ? 1 : 0) | (additions[1] ? 2 : 0);
        Bytes ab = {additions[0], additions[1]};
        store_admit_cpp(store, guard_contract(rule, mask), json::array({kPinFormat, to_hex(ab)}), evidence);
    }
    for (const auto &[name, n] : exceptions) {
        store_admit_cpp(store, recheck_contract(rule, name, n), json::array({kRecheckFormat}), evidence);
    }
    for (const auto &name : released) {
        store_admit_cpp(store, variable_contract(rule, name), json::array({kVariableFormat}), evidence);
    }

    json tightened = json::object();
    for (int i = 0; i < 2; ++i) {
        if (additions[i]) tightened[kRoleNames[i]] = additions[i];
    }
    json req_arr = json::array();
    for (const auto &[name, n] : exceptions) req_arr.push_back(json::array({name, n}));
    return json{
        {"tightened", std::move(tightened)},
        {"requalified", std::move(req_arr)},
        {"variable", released},
    };
}

} // namespace

std::vector<NumberSpan> number_spans_cpp(std::string_view prompt) {
    Utf8View v(prompt);
    if (v.len() > kMaxFormText) return {};
    const auto &tbl = form_word_table();
    std::vector<NumberSpan> result;

    size_t i = 0;
    while (i < v.len()) {
        bool prev_word = (i > 0 && is_unicode_word_cp(v.cps[i - 1]));
        if (!prev_word) {
            // Case 1: ASCII digits [0-9]+
            if (v.cps[i] >= U'0' && v.cps[i] <= U'9') {
                size_t j = i;
                while (j < v.len() && v.cps[j] >= U'0' && v.cps[j] <= U'9') ++j;
                if (j == v.len() || !is_unicode_word_cp(v.cps[j])) {
                    std::string raw = v.slice(i, j);
                    if (raw.size() > 2 || (raw.size() > 1 && raw[0] == '0')) return {};
                    result.push_back(NumberSpan{i, j, raw, std::stoi(raw)});
                    if (result.size() > kMaxFormNumerals) return {};
                    i = j;
                    continue;
                }
            }
            // Case 2: cardinal English word (0..39)
            if (is_unicode_alpha_cp(v.cps[i])) {
                bool matched = false;
                for (const auto &we : tbl) {
                    size_t wlen = we.word.size();
                    if (i + wlen > v.len()) continue;
                    bool ok = true;
                    for (size_t k = 0; k < wlen; ++k) {
                        char32_t cp = unicode_casefold_cp(v.cps[i + k]);
                        char wc = we.word[k];
                        if (wc == ' ') {
                            if (cp != U' ' && cp != U'-') { ok = false; break; }
                        } else {
                            if (cp != static_cast<char32_t>(static_cast<unsigned char>(wc))) {
                                ok = false;
                                break;
                            }
                        }
                    }
                    if (!ok) continue;
                    size_t j = i + wlen;
                    if (j < v.len() && is_unicode_word_cp(v.cps[j])) continue;
                    result.push_back(NumberSpan{i, j, v.slice(i, j), we.value});
                    if (result.size() > kMaxFormNumerals) return {};
                    i = j;
                    matched = true;
                    break;
                }
                if (matched) continue;
            }
        }
        ++i;
    }
    return result;
}

json admit_form_cpp(const fs::path &store_dir, anpm_store *store, std::string_view prompt,
                    const json &choices_span, const json &slots_span, const json &evidence) {
    auto frame = form_frame(prompt);
    if (!frame.has_value() || !evidence.is_object() ||
        !evidence.contains("teacher_request_id") || !evidence["teacher_request_id"].is_string() ||
        evidence["teacher_request_id"].get_ref<const std::string &>().empty() ||
        !evidence.contains("proof") || !evidence["proof"].is_string() ||
        evidence["proof"].get_ref<const std::string &>().empty()) {
        throw std::invalid_argument("A learned form requires bounded source text and a teacher proof.");
    }
    auto graph_rec = store_lookup_execution_cpp(store, repeated_choices_contract());
    if (!graph_rec.has_value() || !graph_rec->value("numeric_qualified", false))
        throw std::invalid_argument("The underlying choice graph must be independently admitted.");

    const auto &[tokens, contract] = *frame;
    std::vector<std::string> fixed_roles;
    if (evidence.contains("fixed_roles") && evidence["fixed_roles"].is_array()) {
        for (const auto &v : evidence["fixed_roles"]) {
            if (!v.is_string()) throw std::invalid_argument("Invalid pinned role.");
            fixed_roles.push_back(v.get<std::string>());
        }
    }
    Bytes code = build_form_instructions(prompt, tokens, choices_span, slots_span, fixed_roles);
    json program = json::array({kFormFormat, to_hex(code)});
    auto record = store_lookup_execution_cpp(store, contract);
    std::string rule_id = contract_id_cpp(contract);
    json updates = json::object();

    Utf8View pv(prompt);
    auto make_grounded_clause = [&](const json &span_spec) -> std::function<bool(const std::string &)> {
        return [pv, span_spec](const std::string &clause) -> bool {
            size_t bpos = pv.raw.find(clause);
            if (bpos == std::string::npos || pv.raw.find(clause, bpos + 1) != std::string::npos)
                return false;
            size_t c_start = pv.byte_to_cp(bpos);
            size_t c_end = pv.byte_to_cp(bpos + clause.size());
            for (auto [a, b] : parse_locations(span_spec)) {
                if (c_start <= a && b <= c_end) return true;
            }
            return false;
        };
    };
    std::map<std::string, std::function<bool(const std::string &)>> role_sources = {
        {"choices", make_grounded_clause(choices_span)},
        {"slots", make_grounded_clause(slots_span)},
    };

    if (record.has_value()) {
        const json &old = record->at("program");
        if (!old.is_array() || old.size() != 2 || old[0] != kFormFormat || !old[1].is_string())
            throw std::invalid_argument("An incompatible router already occupies this contract.");
        Bytes old_bytes;
        if (!from_hex(old[1].get_ref<const std::string &>(), old_bytes))
            throw std::invalid_argument("An incompatible router already occupies this contract.");
        Bytes any_role = build_form_instructions(prompt, tokens, choices_span, slots_span, {"choices", "slots"});
        updates = record_form_changes(store, rule_id, old_bytes, code, evidence,
                                      {any_role[3], any_role[4]}, role_sources);
        program = old;
    } else {
        bool has_extra = (evidence.contains("dependent_roles") && !evidence["dependent_roles"].empty()) ||
                         (evidence.contains("variable_roles") && !evidence["variable_roles"].empty()) ||
                         (evidence.contains("requalified_values") && !evidence["requalified_values"].empty());
        if (has_extra) {
            Bytes any_role = build_form_instructions(prompt, tokens, choices_span, slots_span, {"choices", "slots"});
            updates = record_form_changes(store, rule_id, code, code, evidence,
                                          {any_role[3], any_role[4]}, role_sources);
        }
        store_admit_cpp(store, contract, program, evidence);
    }

    if (!store_dir.empty()) {
        link_remember_cpp(store_dir, contract, "choices_and_slots", repeated_choices_contract(),
                          "SourceSpans", "OrderedChoiceInputs");
    }

    json res = {
        {"decision", record.has_value() ? "verified" : "admitted"},
        {"contract_id", rule_id},
        {"target_contract_id", contract_id_cpp(repeated_choices_contract())},
        {"program", program},
        {"form", contract},
    };
    for (auto it = updates.begin(); it != updates.end(); ++it) res[it.key()] = it.value();
    return res;
}

FormResolution resolve_form_cpp(anpm_store *store, std::string_view prompt) {
    auto frame = form_frame(prompt);
    if (!frame.has_value()) return FormResolution{false, std::nullopt, nullptr};
    const auto &[tokens, contract] = *frame;
    auto row = store_lookup_execution_cpp(store, contract);
    if (!row.has_value()) return FormResolution{false, std::nullopt, nullptr};

    std::string rule_id = contract_id_cpp(contract);
    auto default_veto = [&]() {
        return FormResolution{
            true, std::nullopt,
            json{
                {"kind", "choice_role_guard"},
                {"rule_id", rule_id},
                {"reason", "The source values do not satisfy the complete learned wording record."},
            },
        };
    };

    if (!row->contains("program") || !(*row)["program"].is_array() ||
        (*row)["program"].size() != 2 || (*row)["program"][0] != kFormFormat ||
        !(*row)["program"][1].is_string()) {
        return default_veto();
    }
    Bytes code;
    if (!from_hex((*row)["program"][1].get_ref<const std::string &>(), code))
        return default_veto();

    std::vector<FormToken> numbers;
    for (const auto &tok : tokens) {
        if (tok.value.has_value()) numbers.push_back(tok);
    }
    if (code.size() != 5 + numbers.size()) return default_veto();

    Utf8View pv(prompt);
    uint8_t enum_count = code[0], first = code[1], last = code[2];
    uint8_t choices_pin = code[3], slots_pin = code[4];

    std::map<std::string, json> roles;
    if (enum_count) {
        if (!(enum_count >= 2 && enum_count <= 32 && first <= last && last < tokens.size()))
            return default_veto();
        size_t a = tokens[first].start, b = tokens[last].end;
        if (a >= b) return default_veto();
        roles["choices"] = json{
            {"kind", "listed_alternatives"},
            {"value", static_cast<int>(enum_count)},
            {"start", a},
            {"end", b},
            {"source", pv.slice(a, b)},
        };
    }

    for (size_t i = 0; i < numbers.size(); ++i) {
        const auto &n = numbers[i];
        uint8_t tag = code[5 + i];
        if (tag == kTagChoice || tag == kTagSlot) {
            std::string name = (tag == kTagChoice) ? "choices" : "slots";
            if (roles.count(name) &&
                (roles[name].at("value").get<int>() != *n.value || roles[name].at("kind") != "count")) {
                return default_veto();
            }
            roles[name] = json{
                {"kind", "count"},
                {"value", *n.value},
                {"start", n.start},
                {"end", n.end},
                {"source", pv.slice(n.start, n.end)},
            };
        } else if (tag != *n.value) {
            return default_veto();
        }
    }
    if (roles.size() != 2 || !roles.count("choices") || !roles.count("slots"))
        return default_veto();

    std::array<int, 2> guards = {0, 0};
    try {
        guards = read_form_guards(store, rule_id);
    } catch (const std::invalid_argument &) {
        return default_veto();
    }

    static constexpr std::array<const char *, 2> kRoleNames = {"choices", "slots"};
    std::array<int, 2> baselines = {choices_pin, slots_pin};
    for (int i = 0; i < 2; ++i) {
        const char *name = kRoleNames[i];
        int val = roles[name].at("value").get<int>();
        if (guards[i] && guards[i] != val) {
            return FormResolution{
                true, std::nullopt,
                json{
                    {"kind", "choice_role_guard"},
                    {"rule_id", rule_id},
                    {"role", name},
                    {"observed", val},
                    {"required", guards[i]},
                    {"reason", "Another reference in the learned wording fixes this operand."},
                },
            };
        }
        if (baselines[i] && baselines[i] != val) {
            auto general = store_lookup_execution_cpp(store, variable_contract(rule_id, name));
            bool has_general = general.has_value() && general->contains("program") &&
                               json_same((*general)["program"], json::array({kVariableFormat}));
            if (!has_general) {
                auto ovr = store_lookup_execution_cpp(store, recheck_contract(rule_id, name, val));
                bool has_ovr = ovr.has_value() && ovr->contains("program") &&
                               json_same((*ovr)["program"], json::array({kRecheckFormat}));
                if (!has_ovr) {
                    return FormResolution{
                        true, std::nullopt,
                        json{
                            {"kind", "choice_role_guard"},
                            {"rule_id", rule_id},
                            {"role", name},
                            {"observed", val},
                            {"required", baselines[i]},
                            {"reason", "This operand change has no verified permission."},
                        },
                    };
                }
            }
        }
    }

    try {
        ChoiceDimensions dims(roles["choices"].at("value").get<int>(),
                              roles["slots"].at("value").get<int>());
        json details = {
            {"kind", "learned_choice_roles"},
            {"rule_id", rule_id},
            {"target_contract_id", contract_id_cpp(repeated_choices_contract())},
            {"operation", repeated_choices_contract().at("operation")},
            {"choices", roles["choices"]},
            {"slots", roles["slots"]},
        };
        return FormResolution{true, dims, std::move(details)};
    } catch (const std::invalid_argument &) {
        return default_veto();
    }
}

/* ============================================================================
 * 4. moc_choice_clauses.py
 * ============================================================================ */

namespace {

struct ClauseSig {
    Digest digest{};
    std::vector<NumberSpan> spans;
};

std::optional<ClauseSig> clause_signature(std::string_view text) {
    bool question = !text.empty() && text.back() == '?';
    std::string_view body = (!text.empty() && (text.back() == '.' || text.back() == '?'))
                                ? text.substr(0, text.size() - 1)
                                : text;
    auto tokens = tokenize_form("0 " + std::string(body));
    if (tokens.size() <= 1 || tokens.size() > 200) return std::nullopt;
    json keys = json::array();
    for (size_t i = 1; i < tokens.size(); ++i) keys.push_back(tokens[i].key);
    Digest d = sha256_sv(canonical_json(json::array({question, std::move(keys)})));
    return ClauseSig{d, number_spans_cpp(body)};
}

std::optional<json> clause_contract(const std::vector<std::string> &parts) {
    if (parts.empty()) return std::nullopt;
    auto tail = clause_signature(parts.back());
    if (!tail.has_value()) return std::nullopt;
    return json{
        {"domain", "basic_math"},
        {"operation", "choice_clause_family"},
        {"policy", kClauseVersion},
        {"required_tail", to_hex(tail->digest)},
        {"clauses", parts.size()},
    };
}

std::optional<std::string> substitute_clause_dims(std::string_view prompt,
                                                  const ChoiceDimensions &dims, int c, int s) {
    auto spans = number_spans_cpp(prompt);
    std::vector<int> vals;
    for (const auto &sp : spans) vals.push_back(sp.value);
    std::vector<int> expected = {dims.choices, dims.slots};
    std::sort(vals.begin(), vals.end());
    std::sort(expected.begin(), expected.end());
    if (vals != expected) return std::nullopt;
    std::string out(prompt);
    for (auto it = spans.rbegin(); it != spans.rend(); ++it) {
        int val = (it->value == dims.choices) ? c : s;
        out = replace_cp_span(out, it->start, it->end, std::to_string(val));
    }
    return out;
}

json enqueue_clause_seed(const fs::path &store_dir, const json &item) {
    if (!item.contains("prompt") || !item["prompt"].is_string() ||
        !source_shape_cpp(item["prompt"].get_ref<const std::string &>()).has_value()) {
        return json(nullptr);
    }
    json copy = json::object();
    for (const char *k : {"kind", "execution_status", "curriculum", "prompt", "reference",
                          "default_zone", "image_present", "admission", "reason", "bindings",
                          "variant", "concept", "request_id", "teacher_id", "teacher_adapter",
                          "teacher_provider", "teacher_answer", "teacher_finish",
                          "prompt_positions", "decode_positions", "usage", "teacher_identity"}) {
        if (item.contains(k)) copy[k] = item[k];
    }
    std::string rev_of = item.contains("review_of") && item["review_of"].is_string()
                             ? item["review_of"].get<std::string>()
                             : item.at("id").get<std::string>();
    copy["kind"] = "request";
    copy["review_of"] = rev_of;
    copy["review_key"] = std::string(kClauseVersion) + "/" + rev_of;
    return router_enqueue_no_kick(store_dir, copy);
}

} // namespace

std::vector<std::string> split_clauses_cpp(std::string_view prompt) {
    if (utf8_codepoints(prompt) > 900) return {};
    std::string trimmed = trim_ws(prompt);
    if (trimmed.empty()) return {};
    Utf8View v(trimmed);
    std::vector<std::string> parts;
    size_t start = 0;
    size_t i = 0;
    while (i < v.len()) {
        if (is_unicode_space_cp(v.cps[i]) && i > 0 &&
            (v.cps[i - 1] == U'.' || v.cps[i - 1] == U'?' || v.cps[i - 1] == U'!')) {
            if (i > start) parts.push_back(v.slice(start, i));
            while (i < v.len() && is_unicode_space_cp(v.cps[i])) ++i;
            start = i;
        } else {
            ++i;
        }
    }
    if (start < v.len()) parts.push_back(v.slice(start, v.len()));
    return parts;
}

std::optional<ClauseShape> source_shape_cpp(std::string_view prompt) {
    auto parts = split_clauses_cpp(prompt);
    if (parts.size() != 3 || parts[2].empty() || parts[2].back() != '?' ||
        (!parts[0].empty() && parts[0].back() == '?') ||
        (!parts[1].empty() && parts[1].back() == '?')) {
        return std::nullopt;
    }
    auto dims = repeated_choices_bind_cpp(prompt);
    if (!dims.has_value() || dims->choices == dims->slots) return std::nullopt;
    for (const auto &p : parts) {
        if (!clause_signature(p).has_value()) return std::nullopt;
    }
    std::vector<int> nums;
    for (const auto &n : number_spans_cpp(parts[0])) nums.push_back(n.value);
    std::vector<int> expected = {dims->choices, dims->slots};
    std::sort(nums.begin(), nums.end());
    std::sort(expected.begin(), expected.end());
    if (nums != expected || !number_spans_cpp(parts[1]).empty() || !number_spans_cpp(parts[2]).empty())
        return std::nullopt;
    auto contract = clause_contract(parts);
    if (!contract.has_value()) return std::nullopt;
    return ClauseShape{std::move(parts), *dims, std::move(*contract)};
}

Bytes compile_family_cpp(const std::vector<std::string> &parts, const ChoiceDimensions &dims,
                         const std::map<int, std::string> &alternatives) {
    Bytes body;
    body.push_back(static_cast<uint8_t>(parts.size()));
    for (int i = 0; i < static_cast<int>(parts.size()); ++i) {
        std::vector<std::string> variants = {parts[i]};
        if (auto ait = alternatives.find(i); ait != alternatives.end())
            variants.push_back(ait->second);
        body.push_back(static_cast<uint8_t>(variants.size()));
        std::optional<Bytes> ports;
        std::set<Digest> seen;
        for (const auto &text : variants) {
            auto sig = clause_signature(text);
            if (!sig.has_value()) throw std::invalid_argument("Invalid clause text");
            if (seen.count(sig->digest))
                throw std::invalid_argument("A copied clause adds no learned alternative");
            seen.insert(sig->digest);
            Bytes tags;
            for (const auto &n : sig->spans) {
                uint8_t tag = (n.value == dims.choices) ? kTagChoice
                              : (n.value == dims.slots) ? kTagSlot
                                                        : static_cast<uint8_t>(n.value);
                tags.push_back(tag);
            }
            Bytes sorted_tags = tags;
            std::sort(sorted_tags.begin(), sorted_tags.end());
            if (ports.has_value() && sorted_tags != *ports)
                throw std::invalid_argument("The replacement changed a numerical port");
            ports = std::move(sorted_tags);
            body.insert(body.end(), sig->digest.begin(), sig->digest.end());
            body.push_back(static_cast<uint8_t>(tags.size()));
            body.insert(body.end(), tags.begin(), tags.end());
        }
    }
    return body;
}

std::optional<std::pair<ChoiceDimensions, json>> bind_family_cpp(anpm_store *store,
                                                                 std::string_view prompt) {
    auto parts = split_clauses_cpp(prompt);
    if (parts.size() != 3 || parts[2].empty() || parts[2].back() != '?' ||
        number_spans_cpp(prompt).empty()) {
        return std::nullopt;
    }
    auto contract = clause_contract(parts);
    if (!contract.has_value()) return std::nullopt;
    auto row = store_lookup_execution_cpp(store, *contract);
    if (!row.has_value()) return std::nullopt;
    if (!row->contains("program") || !(*row)["program"].is_array() ||
        (*row)["program"].size() != 2 || (*row)["program"][0] != kClauseFormat ||
        !(*row)["program"][1].is_string()) {
        return std::nullopt;
    }
    Bytes blob;
    if (!from_hex((*row)["program"][1].get_ref<const std::string &>(), blob))
        return std::nullopt;
    if (blob.empty() || blob[0] != parts.size() || blob.size() > 1800) return std::nullopt;

    Utf8View pv(prompt);
    size_t cursor = 1;
    std::map<std::string, json> roles;
    json steps = json::array();
    size_t byte_search_start = 0;
    static constexpr std::array<const char *, 3> kFuncs = {"operands", "applicability", "requested result"};

    for (size_t idx = 0; idx < parts.size(); ++idx) {
        auto sig = clause_signature(parts[idx]);
        if (!sig.has_value() || cursor >= blob.size()) return std::nullopt;
        uint8_t count = blob[cursor++];
        if (count != 1 && count != 2) return std::nullopt;
        std::optional<std::pair<int, Bytes>> matched;
        for (int j = 0; j < count; ++j) {
            if (cursor + 33 > blob.size()) return std::nullopt;
            Digest dig{};
            std::memcpy(dig.data(), blob.data() + cursor, 32);
            uint8_t length = blob[cursor + 32];
            cursor += 33;
            if (cursor + length > blob.size()) return std::nullopt;
            Bytes tags(blob.begin() + static_cast<ptrdiff_t>(cursor),
                       blob.begin() + static_cast<ptrdiff_t>(cursor + length));
            cursor += length;
            if (dig == sig->digest && length == sig->spans.size()) {
                if (matched.has_value()) return std::nullopt;
                matched = std::make_pair(j, std::move(tags));
            }
        }
        if (!matched.has_value()) return std::nullopt;
        size_t boff = pv.raw.find(parts[idx], byte_search_start);
        if (boff == std::string::npos) return std::nullopt;
        byte_search_start = boff + parts[idx].size();
        size_t cp_off = pv.byte_to_cp(boff);

        for (size_t k = 0; k < matched->second.size(); ++k) {
            uint8_t tag = matched->second[k];
            const auto &n = sig->spans[k];
            if (tag == kTagChoice || tag == kTagSlot) {
                std::string name = (tag == kTagChoice) ? "choices" : "slots";
                if (roles.count(name)) return std::nullopt;
                roles[name] = json{
                    {"kind", "count"},
                    {"source", n.text},
                    {"start", cp_off + n.start},
                    {"end", cp_off + n.end},
                    {"value", n.value},
                };
            } else if (tag != n.value) {
                return std::nullopt;
            }
        }
        steps.push_back(json{
            {"clause", idx},
            {"variant", matched->first},
            {"clause_id", to_hex(sig->digest)},
            {"function", kFuncs[idx]},
        });
    }

    if (cursor != blob.size() || roles.size() != 2 || !roles.count("choices") || !roles.count("slots"))
        return std::nullopt;
    try {
        ChoiceDimensions dims(roles["choices"].at("value").get<int>(),
                              roles["slots"].at("value").get<int>());
        json meta = {
            {"kind", "learned_choice_clauses"},
            {"rule_id", contract_id_cpp(*contract)},
            {"target_contract_id", contract_id_cpp(repeated_choices_contract())},
            {"operation", repeated_choices_contract().at("operation")},
            {"clauses", std::move(steps)},
            {"choices", roles["choices"]},
            {"slots", roles["slots"]},
        };
        return std::make_pair(dims, std::move(meta));
    } catch (const std::invalid_argument &) {
        return std::nullopt;
    }
}

/* ============================================================================
 * 5. moc_choice_role_teaching.py
 * ============================================================================ */

namespace {

std::pair<std::vector<json>, std::vector<json>> extract_options(std::string_view prompt) {
    std::vector<json> counts;
    for (const auto &sp : number_spans_cpp(prompt)) {
        if (sp.value >= 1 && sp.value <= 32) counts.push_back(sp.to_json());
    }
    std::vector<json> lists;
    Utf8View pv(prompt);
    static const std::regex kEitherRe(R"(\b([A-Za-z]{2,24})\s+or\s+([A-Za-z]{2,24})\b)",
                                      std::regex::ECMAScript | std::regex::icase);
    std::string ps(prompt);
    for (std::sregex_iterator it(ps.begin(), ps.end(), kEitherRe), end; it != end; ++it) {
        std::string a = (*it)[1].str();
        std::string b = (*it)[2].str();
        if (ascii_lower(a) != ascii_lower(b)) {
            size_t ba = static_cast<size_t>(it->position());
            size_t bb = ba + static_cast<size_t>(it->length());
            lists.push_back(json{
                {"start", pv.byte_to_cp(ba)},
                {"end", pv.byte_to_cp(bb)},
                {"text", it->str()},
                {"value", 2},
                {"kind", "enumeration"},
                {"items", json::array({a, b})},
            });
        }
    }
    return {std::move(counts), std::move(lists)};
}

std::optional<json> ground_quote(std::string_view prompt, std::string_view quote,
                                 int value, const std::vector<json> &candidates) {
    std::vector<json> compat;
    for (const auto &c : candidates) {
        if (c.at("value").get<int>() == value) compat.push_back(c);
    }
    if (!has_non_space(quote) || utf8_codepoints(quote) > utf8_codepoints(prompt))
        return std::nullopt;
    std::string q_cf = unicode_casefold(trim_ws(quote));
    std::string p_cf = unicode_casefold(prompt);
    Utf8View pv_cf(p_cf);
    size_t q_cp_len = utf8_codepoints(q_cf);

    std::vector<size_t> starts;
    size_t pos = 0;
    while (pos + q_cf.size() <= p_cf.size()) {
        size_t found = p_cf.find(q_cf, pos);
        if (found == std::string::npos) break;
        starts.push_back(pv_cf.byte_to_cp(found));
        pos = found + q_cf.size(); // non-overlapping, matching Python re.finditer
    }

    std::vector<json> hits;
    for (const auto &s : compat) {
        size_t s_start = s.at("start").get<size_t>();
        size_t s_end = s.at("end").get<size_t>();
        for (size_t st : starts) {
            if (st <= s_start && s_end <= st + q_cp_len) {
                hits.push_back(s);
                break;
            }
        }
    }
    if (hits.size() == 1) return hits[0];
    return std::nullopt;
}

json read_or_ask_probe(const fs::path &store_dir, const json &item,
                       const json &messages, const json &schema,
                       json &cache, anpm_induced_teacher_cb teacher_cb, void *ctx) {
    json packet = {{"messages", messages}, {"schema", schema}, {"budget", 440}};
    std::string digest = to_hex(sha256_sv(py_json_dumps(packet, true, false)));
    std::string teacher_id = item.at("teacher_id").get<std::string>();
    std::string key = is_hex_32_to_64(teacher_id) ? teacher_id : to_hex(sha256_sv(teacher_id));

    fs::path root_store = store_dir.empty() && item.contains("store") && item["store"].is_string()
                              ? expand_and_resolve(item["store"].get_ref<const std::string &>())
                              : store_dir;
    fs::path root = root_store / kRouterFolder / "role-probes" / key;
    fs::path file = root / (digest + ".json");
    std::error_code ec;
    json receipt;
    if (!root_store.empty() && fs::is_regular_file(file, ec)) {
        receipt = read_json_file(file);
        if (!receipt.contains("request") || !json_same(receipt["request"], packet))
            throw std::invalid_argument("Choice-role receipt does not belong to this question.");
    } else {
        check_ram_headroom(10);
        json data = complete_worker_probe_cpp(packet, teacher_cb, ctx);
        if (data.value("qualification_incomplete", false)) {
            if (!root_store.empty()) {
                ensure_dir_synced(root);
                json inc = data;
                inc["request"] = packet;
                save_json_atomic(root / (digest + ".incomplete"), inc);
            }
            throw UnfinishedRoleProbeError("The structured role probe did not complete within either budget.");
        }
        if (!independent_receipt(data, item, json::array()))
            throw std::invalid_argument("Choice-role supervision requires an independent completed teacher receipt.");
        receipt = data;
        receipt["request"] = packet;
        if (!root_store.empty()) {
            ensure_dir_synced(root);
            save_json_atomic(file, receipt);
        }
    }
    if (!independent_receipt(receipt, item, cache))
        throw std::invalid_argument("Wrong teacher identity or repeated qualification call.");
    cache.push_back(receipt);
    return receipt;
}

std::optional<u128> ask_count_probe(const fs::path &store_dir, const json &item,
                                    const std::string &question, json &cache,
                                    anpm_induced_teacher_cb teacher_cb, void *ctx) {
    json messages = json::array({
        json{{"role", "system"},
             {"content",
              "Solve the complete quoted word problem. Return an integer count when "
              "the result is uniquely determined. Set determined false for contradictory or missing information. "
              "Supply the number of complete outcomes in count. Distinguish all requested outputs."}},
        json{{"role", "user"}, {"content", question}},
    });
    json schema = make_json_schema_ordered({
        {"determined", json{{"type", "boolean"}}},
        {"count", json{{"type", "integer"}}},
    });
    json row = read_or_ask_probe(store_dir, item, messages, schema, cache, teacher_cb, ctx);
    const json &val = row.at("structured");
    if (!val.value("determined", false)) return std::nullopt;
    const json &cnt = val.at("count");
    if (cnt.is_number_unsigned()) return static_cast<u128>(cnt.get<uint64_t>());
    if (cnt.is_number_integer() && cnt.get<int64_t>() >= 0) return static_cast<u128>(cnt.get<int64_t>());
    return std::nullopt;
}

json source_roles_probe(const fs::path &store_dir, const json &item,
                        const std::string &question, json &cache,
                        anpm_induced_teacher_cb teacher_cb, void *ctx) {
    json schema = make_json_schema_ordered({
        {"position_phrase", json{{"type", "string"}}},
        {"positions", json{{"type", "integer"}}},
        {"alternatives_phrase", json{{"type", "string"}}},
        {"alternatives", json{{"type", "integer"}}},
        {"ordered", json{{"type", "boolean"}}},
        {"all_filled", json{{"type", "boolean"}}},
        {"independent_with_reuse", json{{"type", "boolean"}}},
        {"asks_count", json{{"type", "boolean"}}},
    });
    json messages = json::array({
        json{{"role", "system"},
             {"content",
              "Read the problem and extract the facts as stated. positions is how many locations "
              "are filled in one complete outcome. alternatives is how many distinct possibilities each location admits. "
              "Quote a short literal substring for each containing the count or the explicit list of alternatives. "
              "Mark ordered when changing the position of occupants can distinguish outcomes. An explicit sequence, "
              "or distinguishable locations, also establishes order. Mark all_filled when every location has an occupant. "
              "Mark independent_with_reuse when each location can pick from the entire same set, even after an earlier pick. "
              "Mark asks_count only for the number of complete possibilities. Set false for missing or contradictory facts. "
              "When a final amendment supersedes a condition, apply that amendment."}},
        json{{"role", "user"}, {"content", question}},
    });
    return read_or_ask_probe(store_dir, item, messages, schema, cache, teacher_cb, ctx).at("structured");
}

std::optional<json> repair_source_quote_probe(const fs::path &store_dir, const json &item,
                                              const std::string &question, const std::string &role,
                                              int value, const std::vector<json> &opts, json &cache,
                                              anpm_induced_teacher_cb teacher_cb, void *ctx) {
    std::vector<json> avail;
    for (const auto &sp : opts) {
        if (sp.at("value").get<int>() == value) avail.push_back(sp);
    }
    if (avail.empty()) return std::nullopt;
    Utf8View qv(question);
    json examples = json::array();
    for (const auto &sp : avail) {
        size_t s = sp.at("start").get<size_t>();
        size_t e = sp.at("end").get<size_t>();
        size_t lo = (s > 14) ? (s - 14) : 0;
        size_t hi = std::min(qv.len(), e + 17);
        examples.push_back(json{{"substring", sp.at("text")}, {"context", qv.slice(lo, hi)}});
    }
    std::string user_str = py_json_dumps_ordered_obj({
        {"problem", question},
        {"role", role},
        {"reported_amount", value},
        {"source_occurrences", examples},
    });
    json messages = json::array({
        json{{"role", "system"},
             {"content",
              "Your previous extraction identified the amount but the quoted words "
              "did not locate it. Read the complete problem again. Copy a literal contiguous phrase which "
              "contains the actual reported count or list AND identifies its role. Use an empty string if the "
              "reported amount for that role is unjustified. Do not simply name an object or a direction."}},
        json{{"role", "user"}, {"content", user_str}},
    });
    json schema = make_json_schema_ordered({{"literal", json{{"type", "string"}}}});
    std::string lit = read_or_ask_probe(store_dir, item, messages, schema, cache, teacher_cb, ctx)
                          .at("structured")
                          .at("literal")
                          .get<std::string>();
    return ground_quote(question, lit, value, avail);
}

json affected_scope_probe(const fs::path &store_dir, const json &item,
                          const std::string &question, json &cache,
                          anpm_induced_teacher_cb teacher_cb, void *ctx) {
    json schema = make_json_schema_ordered({
        {"ordered_distinctions", json{{"type", "boolean"}}},
        {"may_reuse_freely", json{{"type", "boolean"}}},
    });
    json messages = json::array({
        json{{"role", "system"},
             {"content",
              "Interpret the amended problem. The amendment overrides any earlier statement it "
              "contradicts. State whether swapping positions still distinguishes outcomes, and whether a choice made at "
              "one position is always available again at later positions. Report what the rules allow, even if the "
              "specific numbers would make one rule irrelevant to this particular example."}},
        json{{"role", "user"}, {"content", question}},
    });
    return read_or_ask_probe(store_dir, item, messages, schema, cache, teacher_cb, ctx).at("structured");
}

json dependencies_probe(const fs::path &store_dir, const json &item,
                        const std::string &source, const json &c, const json &s, json &cache,
                        anpm_induced_teacher_cb teacher_cb, void *ctx) {
    json found = json::object();
    std::array<std::pair<const char *, const json *>, 2> roles = {{{"choices", &c}, {"slots", &s}}};
    json schema = make_json_schema_ordered({
        {"literal", json{{"type", "string"}}},
        {"implied_number", json{{"type", "integer"}}},
    });
    for (const auto &[role, span] : roles) {
        if (span->value("kind", "") == "enumeration") continue;
        std::string masked = replace_cp_span(source, span->at("start").get<size_t>(),
                                             span->at("end").get<size_t>(), "[unknown count]");
        std::string erased_desc = (std::string_view(role) == "slots")
                                      ? "total ordered positions"
                                      : "how many different alternatives at one position";
        std::string user_str = py_json_dumps_ordered_obj({{"erased_role", erased_desc}, {"text", masked}});
        json messages = json::array({
            json{{"role", "system"},
                 {"content",
                  "One number in a user question has been erased. Look for a DIFFERENT "
                  "explicit numerical expression that by itself still specifies exactly the erased quantity. A word "
                  "implying some particular cardinality can count. Ordinary plural or singular inflection, position "
                  "order, which alternative was used, and the words representing one occupant per position do not "
                  "establish the total number of places or alternatives. If the remaining text forces no exact "
                  "number for the erased role, return 0 and an empty quotation. Otherwise quote the exact other words "
                  "and state the number those particular words require."}},
            json{{"role", "user"}, {"content", user_str}},
        });
        json res = read_or_ask_probe(store_dir, item, messages, schema, cache, teacher_cb, ctx).at("structured");
        std::string quote = trim_ws(res.at("literal").get_ref<const std::string &>());
        int64_t implied = 0;
        if (!quote.empty() && quote.find("[unknown") == std::string::npos &&
            unicode_casefold(masked).find(unicode_casefold(quote)) != std::string::npos &&
            is_strict_int64(res.at("implied_number"), implied) &&
            implied == span->at("value").get<int>()) {
            found[role] = json{
                {"quote", quote},
                {"teacher_id", cache.back().at("id")},
                {"value", implied},
            };
        }
    }
    return found;
}

bool decomposed_probe(const fs::path &store_dir, const json &item,
                      const std::string &question, int c, int s, json &cache,
                      anpm_induced_teacher_cb teacher_cb, void *ctx) {
    json messages = json::array({
        json{{"role", "system"},
             {"content",
              "Solve the given complete problem independently. Extract the number of "
              "alternatives at one location, the number of positions, and the final number of outcomes. "
              "Check the arithmetic. Use false if the conditions are contradictory or do not specify the count."}},
        json{{"role", "user"}, {"content", question}},
    });
    json schema = make_json_schema_ordered({
        {"determined", json{{"type", "boolean"}}},
        {"alternatives", json{{"type", "integer"}}},
        {"positions", json{{"type", "integer"}}},
        {"total", json{{"type", "integer"}}},
    });
    json val = read_or_ask_probe(store_dir, item, messages, schema, cache, teacher_cb, ctx).at("structured");
    if (!val.value("determined", false)) return false;
    int64_t alt = 0, pos = 0;
    if (!is_strict_int64(val.at("alternatives"), alt) || !is_strict_int64(val.at("positions"), pos))
        return false;
    u128 expected = u128_pow(static_cast<uint64_t>(c), static_cast<uint64_t>(s));
    const json &tot = val.at("total");
    bool tot_ok = false;
    if (!tot.is_boolean()) {
        if (tot.is_number_unsigned()) tot_ok = static_cast<u128>(tot.get<uint64_t>()) == expected;
        else if (tot.is_number_integer() && tot.get<int64_t>() >= 0)
            tot_ok = static_cast<u128>(tot.get<int64_t>()) == expected;
    }
    return alt == c && pos == s && tot_ok;
}

json request_alternative_probe(const fs::path &store_dir, const json &item, int c, int s,
                               anpm_induced_teacher_cb teacher_cb, void *ctx) {
    json observations = json::array();
    json target = {{"choices", c}, {"positions", s}};
    std::string user_str = py_json_dumps_ordered_obj({
        {"example", item.at("prompt")},
        {"quantities", json::object()}, // placeholder replaced below
    });
    // Build exact ordered user JSON: {"example": ..., "quantities": {"choices": c, "positions": s}}
    user_str = "{\"example\": " + py_json_dumps(item.at("prompt"), false, true) +
               ", \"quantities\": {\"choices\": " + std::to_string(c) +
               ", \"positions\": " + std::to_string(s) + "}}";
    json q_resp = read_or_ask_probe(
        store_dir, item,
        json::array({
            json{{"role", "system"},
                 {"content",
                  "Write one natural new English counting question with substantially different "
                  "wording from the example. Preserve the specified two quantities and all the original independent "
                  "position constraints. Change how the facts and question are phrased. Include the conditions in the new "
                  "question so it is self-contained. Do not give any answer or discuss this instruction."}},
            json{{"role", "user"}, {"content", user_str}},
        }),
        make_json_schema_ordered({{"question", json{{"type", "string"}}}}),
        observations, teacher_cb, ctx);
    std::string text = trim_ws(q_resp.at("structured").at("question").get_ref<const std::string &>());
    size_t tlen = utf8_codepoints(text);
    if (tlen < 12 || tlen > 600 ||
        unicode_casefold(text) == unicode_casefold(item.at("prompt").get_ref<const std::string &>())) {
        return json{
            {"decision", "withheld"},
            {"reason", "The alternative lacked a distinct bounded question."},
            {"observations", std::move(observations)},
        };
    }
    auto number = ask_count_probe(store_dir, item, text, observations, teacher_cb, ctx);
    u128 expected = u128_pow(static_cast<uint64_t>(c), static_cast<uint64_t>(s));
    if (!number.has_value() || *number != expected) {
        return json{
            {"decision", "withheld"},
            {"reason", "The independently solved alternative changed the source count."},
            {"observations", std::move(observations)},
        };
    }
    const json &native = observations.back();
    json candidate = json::object();
    for (const char *k : {"reference", "default_zone", "teacher_provider", "teacher_adapter", "teacher_identity"}) {
        if (item.contains(k)) candidate[k] = item[k];
    }
    candidate["kind"] = "request";
    candidate["execution_status"] = "teacher";
    candidate["curriculum"] = true;
    candidate["image_present"] = false;
    candidate["prompt"] = text;
    candidate["teacher_answer"] = u128_to_string(*number);
    candidate["teacher_finish"] = "eos";
    candidate["teacher_id"] = native.at("id");
    candidate["request_id"] = native.at("id");
    candidate["variant"] = "teacher_authored_choice_language";
    candidate["prompt_positions"] = native.contains("prompt_rows") ? native["prompt_rows"] : json(nullptr);
    candidate["decode_positions"] = native.contains("decode_rows") ? native["decode_rows"] : json(nullptr);
    candidate["admission"] = json::object();
    candidate["bindings"] = json::object();
    candidate["concept"] = json::object();
    candidate["reason"] = "Independent solved example proposed by the teacher.";
    candidate["role_parent"] = item.at("id");
    candidate["role_author"] = q_resp.at("id");
    candidate["role_target"] = target;
    if (native.contains("usage")) candidate["usage"] = native["usage"];
    json queued = router_enqueue_no_kick(store_dir, candidate);
    return json{
        {"decision", queued.at("decision")},
        {"id", queued.contains("id") ? queued["id"] : json(nullptr)},
        {"observations", std::move(observations)},
    };
}

std::pair<json, std::string> variable_role_proof_probe(const fs::path &store_dir, const json &item,
                                                       const std::string &role, const json &c, const json &s,
                                                       const json &value_proofs, const json &contrasts,
                                                       json &cache, anpm_induced_teacher_cb teacher_cb, void *ctx) {
    const std::string &prompt = item.at("prompt").get_ref<const std::string &>();
    auto nums = number_spans_cpp(prompt);
    std::set<size_t> nstarts;
    for (const auto &n : nums) nstarts.insert(n.start);
    std::set<size_t> expected_starts = {c.at("start").get<size_t>(), s.at("start").get<size_t>()};
    if (nums.size() != 2 || nstarts != expected_starts)
        return {json::object(), "Additional numerical spans require their own agreement checks."};

    std::map<int, json> tests;
    if (value_proofs.is_array()) {
        for (const auto &x : value_proofs) {
            if (x.is_object() && x.contains("expected") && x.contains("observed") &&
                json_same(x["expected"], x["observed"])) {
                tests[x.at("value").get<int>()] = x;
            }
        }
    }
    std::set<std::string> tids;
    for (const auto &[_, x] : tests) tids.insert(x.at("teacher_id").get<std::string>());
    if (tests.size() < 3 || tids.size() != tests.size())
        return {json::object(), "Three independently solved changed values are required."};

    std::vector<json> rules;
    std::set<std::string> conds;
    if (contrasts.is_array()) {
        for (const auto &x : contrasts) {
            if (!x.is_object() || !x.contains("condition") || !x["condition"].is_string()) continue;
            std::string cond = x["condition"].get<std::string>();
            if (x.contains("observed") && x["observed"].is_object() &&
                x["observed"].contains(cond) && x["observed"][cond].is_boolean() &&
                x["observed"][cond].get<bool>() == false) {
                rules.push_back(x);
                conds.insert(cond);
            }
        }
    }
    if (conds != std::set<std::string>{"ordered_distinctions", "may_reuse_freely"})
        return {json::object(), "The original scope contrasts are incomplete."};

    const json &span = (role == "choices") ? c : s;
    int target = -1;
    for (int cand : {3, 4, 2, 5, 6, 7, 8, 9}) {
        if (!tests.count(cand) && cand != span.at("value").get<int>()) { target = cand; break; }
    }
    std::string fact_str = py_json_dumps_ordered_obj({
        {"question", prompt},
        {"marked_numeral", span.at("text")},
        {"marked_role", role},
        {"position_count", s.at("value")},
        {"alternatives_per_position", c.at("value")},
    });
    json message = json::array({
        json{{"role", "system"},
             {"content",
              "Interpret a numerical statement in the quoted problem. Copy the entire "
              "literal clause containing the marked numeral that specifies its role. If the marked numeral alone is "
              "replaced by a positive integer M, state whether the problem still describes uniform independent assignments "
              "for any M without changing the other number. Give the number of outcomes algebraically using M, the other "
              "number, and ^ for exponentiation. Report any OTHER bound on that parameter stated by this specific problem "
              "from other words; write NONE if there is none. Do not impose physical assumptions."}},
        json{{"role", "user"}, {"content", fact_str}},
    });
    json schema = make_json_schema_ordered({
        {"source_clause", json{{"type", "string"}}},
        {"independent_parameter", json{{"type", "boolean"}}},
        {"outcome_expression", json{{"type", "string"}}},
        {"other_source_bound", json{{"type", "string"}}},
    });
    json raw = read_or_ask_probe(store_dir, item, message, schema, cache, teacher_cb, ctx);
    const json &q = raw.at("structured");
    std::string clause = trim_ws(q.at("source_clause").get_ref<const std::string &>());
    std::string p_cf = unicode_casefold(prompt);
    std::string c_cf = unicode_casefold(clause);
    size_t bpos = clause.empty() ? std::string::npos : p_cf.find(c_cf);
    Utf8View pv_cf(p_cf);
    size_t cp_pos = (bpos == std::string::npos) ? std::string::npos : pv_cf.byte_to_cp(bpos);
    size_t c_cp_len = utf8_codepoints(clause);

    std::string symbolic = q.at("outcome_expression").get<std::string>();
    {
        std::string tmp;
        for (size_t i = 0; i < symbolic.size(); ++i) {
            if (symbolic[i] == ' ' || symbolic[i] == '(' || symbolic[i] == ')') continue;
            if (symbolic[i] == '*' && i + 1 < symbolic.size() && symbolic[i + 1] == '*') {
                tmp.push_back('^');
                ++i;
                continue;
            }
            tmp.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(symbolic[i]))));
        }
        symbolic = std::move(tmp);
    }
    std::string expected_sym = (role == "choices")
                                   ? ("m^" + std::to_string(s.at("value").get<int>()))
                                   : (std::to_string(c.at("value").get<int>()) + "^m");
    std::string bound_upper = trim_ws(q.at("other_source_bound").get_ref<const std::string &>());
    for (char &ch : bound_upper) ch = static_cast<char>(std::toupper(static_cast<unsigned char>(ch)));

    if (!(q.value("independent_parameter", false) && bound_upper == "NONE" &&
          cp_pos != std::string::npos &&
          cp_pos <= span.at("start").get<size_t>() &&
          span.at("end").get<size_t>() <= cp_pos + c_cp_len &&
          symbolic == expected_sym)) {
        return {json::object(), "The teacher did not independently specify a source-grounded unbounded parameter and its algebra."};
    }

    int cv = (role == "choices") ? target : c.at("value").get<int>();
    int sv = (role == "choices") ? s.at("value").get<int>() : target;
    std::string changed = replace_cp_span(prompt, span.at("start").get<size_t>(),
                                          span.at("end").get<size_t>(), std::to_string(target));
    if (!decomposed_probe(store_dir, item, changed, cv, sv, cache, teacher_cb, ctx))
        return {json::object(), "Held-back magnitude or role binding disagreed with independent arithmetic."};

    u128 calculated = u128_pow(static_cast<uint64_t>(cv), static_cast<uint64_t>(sv));
    json calc_j = (calculated <= static_cast<u128>(std::numeric_limits<uint64_t>::max()))
                      ? json(static_cast<uint64_t>(calculated))
                      : json(u128_to_string(calculated));
    tests[target] = json{
        {"value", target},
        {"expected", calc_j},
        {"observed", calc_j},
        {"teacher_id", cache.back().at("id")},
    };
    json contrast_ids = json::array();
    for (const auto &r : rules) contrast_ids.push_back(r.at("id"));
    json witnesses = json::array();
    for (const auto &[_, x] : tests) witnesses.push_back(x);
    // Ensure heldback target witness is last (matching Python dict insertion order!)
    witnesses.clear();
    if (value_proofs.is_array()) {
        std::set<int> added;
        for (const auto &x : value_proofs) {
            if (x.is_object() && x.contains("expected") && x.contains("observed") &&
                json_same(x["expected"], x["observed"])) {
                int v = x.at("value").get<int>();
                if (v != target && !added.count(v)) {
                    witnesses.push_back(tests[v]);
                    added.insert(v);
                }
            }
        }
    }
    witnesses.push_back(tests[target]);

    json proof = {
        {"target_contract_id", contract_id_cpp(repeated_choices_contract())},
        {"source_choices", c.at("value")},
        {"source_slots", s.at("value")},
        {"source_clause", clause},
        {"symbolic_request_id", raw.at("id")},
        {"source_independent", true},
        {"no_secondary_dependency", true},
        {"contrasts", std::move(contrast_ids)},
        {"witnesses", std::move(witnesses)},
        {"heldback_value", target},
    };
    return {std::move(proof), "verified"};
}

std::pair<json, json> qualify_variable_roles_probe(const fs::path &store_dir, anpm_store *store,
                                                   const json &item, const json &c, const json &s,
                                                   const json &requalified, const json &contrasts,
                                                   json &cache, const json &evidence, json record,
                                                   anpm_induced_teacher_cb teacher_cb, void *ctx) {
    json permissions = json::object();
    json results = json::object();
    std::set<std::string> deps;
    if (evidence.contains("dependent_roles") && evidence["dependent_roles"].is_array()) {
        for (const auto &d : evidence["dependent_roles"]) if (d.is_string()) deps.insert(d.get<std::string>());
    }
    for (auto it = requalified.begin(); it != requalified.end(); ++it) {
        const std::string &role = it.key();
        if (deps.count(role)) continue;
        auto [proof, reason] = variable_role_proof_probe(
            store_dir, item, role, c, s, it.value(), contrasts, cache, teacher_cb, ctx);
        results[role] = json{{"reason", reason}};
        if (proof.empty()) continue;
        proof["source_form_id"] = record.at("contract_id");
        permissions[role] = proof;
        results[role]["proof"] = std::move(proof);
    }
    if (!permissions.empty()) {
        json ev2 = evidence;
        ev2["variable_roles"] = permissions;
        record = admit_form_cpp(store_dir, store, item.at("prompt").get_ref<const std::string &>(), c, s, ev2);
    }
    return {std::move(record), std::move(results)};
}

} // namespace

std::optional<u128> visible_count_cpp(std::string_view text) {
    auto val = repeated_choices_conclusion_cpp(text);
    if (val.has_value()) return val;
    if (utf8_codepoints(text) <= 110) {
        static const std::regex kTerseRe(R"(^\s*(?:\*\*)?(\d{1,24})(?:\*\*)?(?:\s+[A-Za-z -]+)?[.!]?\s*$)");
        static const std::regex kQualRe(R"(\b(?:if|maybe|or|approximately|assuming|unless)\b)",
                                        std::regex::ECMAScript | std::regex::icase);
        std::string s(text);
        std::smatch m;
        if (std::regex_match(s, m, kTerseRe) && !std::regex_search(s, kQualRe))
            return parse_u128(m[1].str());
    }
    return std::nullopt;
}

bool choice_role_compatible_cpp(const json &item) {
    if (!item.is_object()) return false;
    if (item.value("image_present", false)) return false;
    std::string prompt = item.value("prompt", "");
    size_t plen = utf8_codepoints(prompt);
    if (plen < 12 || plen > 600) return false;
    std::string ta = (item.contains("teacher_answer") && item["teacher_answer"].is_string())
                         ? item["teacher_answer"].get<std::string>()
                         : std::string();
    auto n = visible_count_cpp(ta);
    if (!n.has_value() || *n < 2) return false;
    auto [nums, lists] = extract_options(prompt);
    if (nums.size() > 10 || lists.size() > 3) return false;
    std::vector<json> all_c = nums;
    all_c.insert(all_c.end(), lists.begin(), lists.end());
    for (const auto &s : nums) {
        int sv = s.at("value").get<int>();
        if (sv < 1 || sv > 16) continue;
        for (const auto &c : all_c) {
            int cv = c.at("value").get<int>();
            if (c.at("start").get<size_t>() != s.at("start").get<size_t>() &&
                cv >= 2 && u128_pow(static_cast<uint64_t>(cv), static_cast<uint64_t>(sv)) == *n) {
                return true;
            }
        }
    }
    return false;
}

json complete_worker_probe_cpp(const json &packet, anpm_induced_teacher_cb teacher_cb, void *ctx) {
    const json &messages = packet.at("messages");
    bool has_schema = packet.contains("schema") && !packet["schema"].is_null();
    const json *schema_ptr = has_schema ? &packet["schema"] : nullptr;
    int budget = packet.at("budget").get<int>();
    json incomplete = json::array();
    json reply;
    try {
        reply = call_teacher_cpp(messages, schema_ptr, budget, teacher_cb, ctx);
    } catch (const IncompleteProbeError &err) {
        std::string fr = err.receipt.is_object() ? err.receipt.value("finish_reason", "") : std::string();
        if (!has_schema || (fr != "limit" && fr != "length" && fr != "max_tokens" && fr != "eos" && fr != "stop"))
            throw;
        json rec1 = err.receipt;
        rec1["budget"] = budget;
        incomplete.push_back(std::move(rec1));
        try {
            reply = call_teacher_cpp(messages, schema_ptr, 2 * budget, teacher_cb, ctx);
        } catch (const IncompleteProbeError &retry) {
            json rec2 = retry.receipt;
            rec2["budget"] = 2 * budget;
            incomplete.push_back(std::move(rec2));
            return json{
                {"qualification_incomplete", true},
                {"incomplete_attempts", std::move(incomplete)},
            };
        }
    }
    json kept = json::object();
    for (const char *k : {"id", "teacher_adapter", "teacher_identity", "teacher_provider", "answer",
                          "structured", "finish_reason", "prompt_rows", "decode_rows", "elapsed_ms", "usage"}) {
        if (reply.contains(k)) kept[k] = reply[k];
    }
    if (!incomplete.empty()) kept["incomplete_attempts"] = std::move(incomplete);
    return kept;
}

json teach_clauses_cpp(const fs::path &store_dir, const json &item,
                       anpm_induced_teacher_cb teacher_cb, void *ctx) {
    std::string prompt = (item.contains("prompt") && item["prompt"].is_string())
                             ? item["prompt"].get<std::string>()
                             : std::string();
    auto frame = source_shape_cpp(prompt);
    json probes = json::array();
    json checks = json::array();
    auto withheld = [&](const std::string &reason) {
        return json{
            {"proposed_domain", "basic_math"},
            {"rules", json::array()},
            {"quantity_probes", probes},
            {"clause_checks", checks},
            {"decision", "withheld"},
            {"reason", reason},
        };
    };
    if (!frame.has_value() || item.value("teacher_finish", "") != "eos")
        return withheld("The source lacks a separable dimension statement, applicability clause and final question.");

    StoreGuard store(store_dir, 0);
    auto record = store_lookup_execution_cpp(store.handle, repeated_choices_contract());
    u128 expected_orig = u128_pow(static_cast<uint64_t>(frame->dims.choices),
                                  static_cast<uint64_t>(frame->dims.slots));
    auto ta_val = repeated_choices_conclusion_cpp(item.value("teacher_answer", ""));
    if (!record.has_value() || !record->value("numeric_qualified", false) ||
        !record->contains("graph") || !json_same((*record)["graph"], repeated_choices_graph()) ||
        !ta_val.has_value() || *ta_val != expected_orig) {
        return withheld("The source and independently admitted arithmetic must agree.");
    }

    auto ask = [&](const std::string &system, const std::string &user,
                   const std::vector<std::pair<std::string, json>> &fields) -> json {
        json msgs = json::array({
            json{{"role", "system"}, {"content", system}},
            json{{"role", "user"}, {"content", user}},
        });
        return read_or_ask_probe(store_dir, item, msgs, make_json_schema_ordered(fields),
                                 probes, teacher_cb, ctx)
            .at("structured");
    };

    std::map<int, std::string> alternatives;
    for (int i : {0, 1}) {
        const std::string &old = frame->parts[i];
        std::string req_u = py_json_dumps_ordered_obj({
            {"statement", old},
            {"edit", "Use a different opening subject or verb. Rewrite."},
        });
        json r = ask(
            "You are a copy editor. Restate the supplied statement using a new sentence structure and different opening words. A verbatim quotation is incorrect. Keep its meaning and all quantities. Output your NEW sentence only.",
            req_u, {{"replacement", json{{"type", "string"}}}});
        std::string alt = trim_ws(r.at("replacement").get_ref<const std::string &>());
        size_t alen = utf8_codepoints(alt);
        auto alt_sig = clause_signature(alt);
        auto old_sig = clause_signature(old);
        if (alen < 12 || alen > 350 || split_clauses_cpp(alt).size() != 1 ||
            alt.back() == '?' || !alt_sig.has_value() || !old_sig.has_value() ||
            alt_sig->digest == old_sig->digest) {
            return withheld("The teacher did not produce a distinct complete declarative clause.");
        }
        std::string ver_u = py_json_dumps_ordered_obj({{"original", old}, {"replacement", alt}});
        json verdict = ask(
            "Assess the two statements in this context with the rest fixed. Do they say exactly the same substantive thing in BOTH directions, including the identities of entities and how they are related? Mark false if any constraint is newly added, missing, ambiguous or inverted. Rewording alone is fine.",
            ver_u, {
                {"same_facts", json{{"type", "boolean"}}},
                {"same_referents", json{{"type", "boolean"}}},
                {"same_constraints", json{{"type", "boolean"}}},
            });
        for (const char *vk : {"same_facts", "same_referents", "same_constraints"}) {
            if (!verdict.contains(vk) || !verdict[vk].is_boolean() || !verdict[vk].get<bool>())
                return withheld("The equivalence check found changed facts, entities or conditions.");
        }
        std::vector<std::string> temporary = frame->parts;
        temporary[i] = alt;
        std::string joined = temporary[0] + " " + temporary[1] + " " + temporary[2];
        for (auto [c, s] : {std::pair{3, 2}, std::pair{2, 4}}) {
            auto changed = substitute_clause_dims(joined, frame->dims, c, s);
            if (!changed.has_value())
                return withheld("A replacement lost a numerical port or introduced an extra quantity.");
            json actual = ask(
                "Compute the number the user requested. Record how many choices there are per position, the number of positions, and the number of possible outcomes.",
                *changed, {
                    {"choices_per_position", json{{"type", "integer"}}},
                    {"positions", json{{"type", "integer"}}},
                    {"number_of_outcomes", json{{"type", "integer"}}},
                });
            int64_t expected = static_cast<int64_t>(u128_pow(static_cast<uint64_t>(c), static_cast<uint64_t>(s)));
            checks.push_back(json{
                {"slot", i},
                {"expected_ports", json::array({c, s})},
                {"expected", expected},
                {"observed", actual},
                {"id", probes.back().at("id")},
            });
            int64_t ac = 0, ap = 0, ao = 0;
            if (!is_strict_int64(actual.at("choices_per_position"), ac) ||
                !is_strict_int64(actual.at("positions"), ap) ||
                !is_strict_int64(actual.at("number_of_outcomes"), ao) ||
                ac != c || ap != s || ao != expected) {
                return withheld("A single replacement failed role alignment or independent enumeration.");
            }
        }
        alternatives[i] = alt;
    }

    Bytes code;
    try {
        code = compile_family_cpp(frame->parts, frame->dims, alternatives);
    } catch (const std::invalid_argument &exc) {
        return withheld(exc.what());
    }
    json program = json::array({kClauseFormat, to_hex(code)});
    auto prior = store_lookup_execution_cpp(store.handle, frame->contract);
    if (prior.has_value() && (!prior->contains("program") || !json_same((*prior)["program"], program)))
        return withheld("The same question anchor identifies more than one clause family.");

    json alt_json = json::object();
    for (const auto &[k, v] : alternatives) alt_json[std::to_string(k)] = v;
    json probe_ids = json::array();
    for (const auto &p : probes) probe_ids.push_back(p.at("id"));
    json proof = {
        {"teacher_request_id", item.at("teacher_id")},
        {"proof", "Two verified bidirectional clause transformations and independently enumerated changed inputs."},
        {"source", frame->parts},
        {"alternatives", alt_json},
        {"checks", checks},
        {"native_probes", std::move(probe_ids)},
    };
    store_admit_cpp(store.handle, frame->contract, program, proof);
    link_remember_cpp(store_dir, frame->contract, "qualified_clause_ports", repeated_choices_contract(),
                      "ChoiceRoleBindings", "OrderedChoiceInputs");
    return json{
        {"proposed_domain", "basic_math"},
        {"rules", json::array()},
        {"quantity_probes", std::move(probes)},
        {"clause_checks", std::move(checks)},
        {"decision", prior.has_value() ? "verified" : "admitted"},
        {"reason", proof.at("proof")},
        {"clause_contract_id", contract_id_cpp(frame->contract)},
        {"alternatives", std::move(alt_json)},
        {"clause_program_bytes", code.size()},
    };
}

std::optional<json> teach_choice_roles_cpp(const fs::path &store_dir, const json &item,
                                           std::string_view guess,
                                           anpm_induced_teacher_cb teacher_cb, void *ctx) {
    if (!choice_role_compatible_cpp(item)) return std::nullopt;
    StoreGuard store(store_dir, 0);
    auto existing = store_lookup_execution_cpp(store.handle, repeated_choices_contract());
    if (!existing.has_value() || !existing->value("numeric_qualified", false) ||
        !existing->contains("graph") || !json_same((*existing)["graph"], repeated_choices_graph())) {
        return std::nullopt;
    }

    const std::string &question = item.at("prompt").get_ref<const std::string &>();
    json cache = json::array();
    json checks = json::array();
    json decision = {
        {"proposed_domain", std::string(guess)},
        {"rules", json::array()},
        {"quantity_probes", json::array()},
        {"role_checks", json::array()},
    };
    auto reject = [&](const std::string &reason) {
        decision["quantity_probes"] = cache;
        decision["role_checks"] = checks;
        decision["decision"] = "withheld";
        decision["reason"] = reason;
        return decision;
    };

    json facts = source_roles_probe(store_dir, item, question, cache, teacher_cb, ctx);
    decision["source_facts"] = facts;
    for (const char *k : {"ordered", "all_filled", "independent_with_reuse", "asks_count"}) {
        if (!facts.value(k, false))
            return reject("Source-grounded teacher facts do not establish every required scope condition.");
    }

    auto [nums, lists] = extract_options(question);
    std::vector<json> nums_and_lists = nums;
    nums_and_lists.insert(nums_and_lists.end(), lists.begin(), lists.end());

    auto c = ground_quote(question, facts.at("alternatives_phrase").get_ref<const std::string &>(),
                          facts.at("alternatives").get<int>(), nums_and_lists);
    auto s = ground_quote(question, facts.at("position_phrase").get_ref<const std::string &>(),
                          facts.at("positions").get<int>(), nums);
    if (!c.has_value()) {
        c = repair_source_quote_probe(store_dir, item, question, "alternatives available at one position",
                                      facts.at("alternatives").get<int>(), nums_and_lists, cache, teacher_cb, ctx);
    }
    if (!s.has_value()) {
        s = repair_source_quote_probe(store_dir, item, question, "number of positions filled in one outcome",
                                      facts.at("positions").get<int>(), nums, cache, teacher_cb, ctx);
    }
    auto vc = visible_count_cpp(item.at("teacher_answer").get_ref<const std::string &>());
    if (!c.has_value() || !s.has_value() || c->at("start") == s->at("start") || !vc.has_value() ||
        u128_pow(static_cast<uint64_t>(c->at("value").get<int>()),
                 static_cast<uint64_t>(s->at("value").get<int>())) != *vc) {
        return reject("The teacher's operand values, literal source quotations and visible result do not agree.");
    }
    if (item.contains("role_target") && item["role_target"].is_object() && !item["role_target"].empty()) {
        json expected_target = {{"choices", c->at("value")}, {"positions", s->at("value")}};
        if (!json_same(item["role_target"], expected_target))
            return reject("The teacher-authored variant changed the source's role alignment.");
    }

    decision["scope_counterexamples"] = json::array();
    const std::array<std::pair<const char *, const char *>, 2> kAmendments = {{
        {"Count unordered selections instead. Rearranging the same selected occupants never creates a distinct result.",
         "ordered_distinctions"},
        {"An alternative used earlier cannot be selected again, even when another position needs an occupant.",
         "may_reuse_freely"},
    }};
    for (const auto &[amendment, flag] : kAmendments) {
        std::string counter = question + "\nFinal amendment to the rules: " + amendment;
        json verdict = affected_scope_probe(store_dir, item, counter, cache, teacher_cb, ctx);
        decision["scope_counterexamples"].push_back(json{
            {"condition", flag},
            {"observed", verdict},
            {"id", cache.back().at("id")},
        });
        if (verdict.value(flag, false))
            return reject("The teacher retained a permission explicitly withdrawn by a scope contrast.");
    }

    json deps = dependencies_probe(store_dir, item, question, *c, *s, cache, teacher_cb, ctx);
    decision["secondary_cardinal_references"] = deps;
    std::vector<std::string> fixed;
    for (auto it = deps.begin(); it != deps.end(); ++it) fixed.push_back(it.key());
    auto in_fixed = [&](const std::string &r) {
        return std::find(fixed.begin(), fixed.end(), r) != fixed.end();
    };
    if (c->value("kind", "") == "enumeration" && !in_fixed("choices"))
        fixed.push_back("choices");

    json requalified = json::object();
    struct RoleLoop { std::string role; const json *span; const json *other; };
    std::array<RoleLoop, 2> loops = {{{"choices", &*c, &*s}, {"slots", &*s, &*c}}};
    for (const auto &rl : loops) {
        if (in_fixed(rl.role)) continue;
        std::vector<int> values;
        for (int x : {3, 4, 2, 5, 6, 7}) {
            if (x != rl.span->at("value").get<int>()) values.push_back(x);
        }
        std::vector<json> recovered;
        size_t needed = 2;
        for (size_t vi = 0; vi < std::min<size_t>(3, values.size()); ++vi) {
            int n = values[vi];
            std::string changed = replace_cp_span(question, rl.span->at("start").get<size_t>(),
                                                  rl.span->at("end").get<size_t>(), std::to_string(n));
            int cv = (rl.role == "choices") ? n : rl.other->at("value").get<int>();
            int sv = (rl.role == "choices") ? rl.other->at("value").get<int>() : n;
            u128 expected = u128_pow(static_cast<uint64_t>(cv), static_cast<uint64_t>(sv));
            auto actual = ask_count_probe(store_dir, item, changed, cache, teacher_cb, ctx);
            auto u128_j = [](u128 x) -> json {
                return (x <= static_cast<u128>(std::numeric_limits<uint64_t>::max()))
                           ? json(static_cast<uint64_t>(x))
                           : json(u128_to_string(x));
            };
            json exp_j = u128_j(expected);
            json obs_j = actual.has_value() ? u128_j(*actual) : json(nullptr);
            json chk = {
                {"role", rl.role},
                {"value", n},
                {"changed", changed},
                {"expected", exp_j},
                {"observed", obs_j},
                {"teacher_id", cache.back().at("id")},
            };
            checks.push_back(chk);
            if (!actual.has_value() || *actual != expected) {
                if (!recovered.empty() || !decomposed_probe(store_dir, item, changed, cv, sv, cache, teacher_cb, ctx)) {
                    fixed.push_back(rl.role);
                    break;
                }
                json corr = {
                    {"role", rl.role},
                    {"value", n},
                    {"changed", changed},
                    {"expected", exp_j},
                    {"observed", exp_j},
                    {"teacher_id", cache.back().at("id")},
                    {"correction_of", chk.at("teacher_id")},
                };
                checks.push_back(corr);
                needed = 3;
                recovered.push_back(corr);
            } else if (!recovered.empty()) {
                if (!decomposed_probe(store_dir, item, changed, cv, sv, cache, teacher_cb, ctx)) {
                    fixed.push_back(rl.role);
                    break;
                }
                recovered.push_back(json{
                    {"role", rl.role},
                    {"value", n},
                    {"expected", exp_j},
                    {"observed", exp_j},
                    {"teacher_id", cache.back().at("id")},
                });
            }
            std::set<int> passed_vals;
            for (const auto &x : checks) {
                if (x.at("role") == rl.role && json_same(x.at("observed"), x.at("expected")))
                    passed_vals.insert(x.at("value").get<int>());
            }
            if (passed_vals.size() >= needed) break;
        }
        if (recovered.size() >= 2 && !in_fixed(rl.role)) {
            std::map<int, json> all_proven;
            for (const auto &q : checks) {
                if (q.at("role") == rl.role && json_same(q.at("expected"), q.at("observed")))
                    all_proven[q.at("value").get<int>()] = q;
            }
            for (const auto &q : recovered) all_proven[q.at("value").get<int>()] = q;
            json arr = json::array();
            for (const auto &[_, v] : all_proven) arr.push_back(v);
            requalified[rl.role] = std::move(arr);
        }
    }

    std::vector<json> verified;
    for (const auto &q : checks) {
        if (!in_fixed(q.at("role").get<std::string>()) && json_same(q.at("observed"), q.at("expected")))
            verified.push_back(q);
    }
    if (verified.size() < 2)
        return reject("No numerical operand passed two independent source-preserving interventions.");

    json interventions = json::array();
    for (const auto &q : verified) interventions.push_back(q.at("teacher_id"));
    json dep_list = json::array();
    for (auto it = deps.begin(); it != deps.end(); ++it) dep_list.push_back(it.key());
    json evidence = {
        {"teacher_request_id", item.at("teacher_id")},
        {"proof", "Source spans, teacher scope contrast and independent changed-input counts."},
        {"fixed_roles", fixed},
        {"dependent_roles", dep_list},
        {"requalified_values", requalified},
        {"interventions", std::move(interventions)},
        {"review_id", item.at("id")},
        {"source_answer_sha256", to_hex(sha256_sv(item.at("teacher_answer").get_ref<const std::string &>()))},
    };
    if (!requalified.empty()) {
        auto existing_form = resolve_form_cpp(store.handle, question);
        if (!(existing_form.found && existing_form.dims.has_value())) {
            std::vector<std::string> merged = fixed;
            for (auto it = requalified.begin(); it != requalified.end(); ++it) {
                if (std::find(merged.begin(), merged.end(), it.key()) == merged.end())
                    merged.push_back(it.key());
            }
            evidence["fixed_roles"] = merged;
        }
    }
    json record = admit_form_cpp(store_dir, store.handle, question, *c, *s, evidence);
    if (!requalified.empty() && !item.value("curriculum", false)) {
        auto [rec2, vr_review] = qualify_variable_roles_probe(
            store_dir, store.handle, item, *c, *s, requalified,
            decision["scope_counterexamples"], cache, evidence, record, teacher_cb, ctx);
        record = std::move(rec2);
        decision["variable_role_review"] = std::move(vr_review);
    }
    if (!(item.contains("role_parent") && !item["role_parent"].is_null() &&
          (!item["role_parent"].is_string() || !item["role_parent"].get_ref<const std::string &>().empty())) &&
        !item.value("curriculum", false)) {
        decision["authored_alternative"] = request_alternative_probe(
            store_dir, item, c->at("value").get<int>(), s->at("value").get<int>(), teacher_cb, ctx);
    }
    decision["quantity_probes"] = std::move(cache);
    decision["role_checks"] = std::move(checks);
    decision["decision"] = record.at("decision");
    decision["role_form"] = std::move(record);
    decision["fixed_roles"] = fixed;
    decision["source_roles"] = json{{"choices", *c}, {"slots", *s}};
    decision["reason"] = "Teacher-grounded operand positions passed the source, scope contrast and changed-input checks.";
    return decision;
}

std::optional<json> recover_validated_values_cpp(const fs::path &store_dir, const json &row) {
    if (!row.is_object()) return std::nullopt;
    json old = (row.contains("role_form") && row["role_form"].is_object()) ? row["role_form"] : json::object();
    json previous = (old.contains("requalified") && old["requalified"].is_array()) ? old["requalified"] : json::array();
    std::string dec = row.value("decision", "");
    if (previous.empty() || (dec != "admitted" && dec != "verified")) return std::nullopt;
    json roles = (row.contains("source_roles") && row["source_roles"].is_object()) ? row["source_roles"] : json::object();
    if (roles.size() != 2 || !roles.contains("choices") || !roles.contains("slots") ||
        !choice_role_compatible_cpp(row)) {
        return std::nullopt;
    }
    const json &c = roles["choices"];
    const json &s = roles["slots"];
    auto vc = visible_count_cpp(row.at("teacher_answer").get_ref<const std::string &>());
    if (!vc.has_value() || u128_pow(static_cast<uint64_t>(c.at("value").get<int>()),
                                    static_cast<uint64_t>(s.at("value").get<int>())) != *vc) {
        return std::nullopt;
    }

    std::unordered_map<std::string, json> receipts;
    if (row.contains("quantity_probes") && row["quantity_probes"].is_array()) {
        for (const auto &p : row["quantity_probes"]) {
            if (p.is_object() && p.contains("id") && p["id"].is_string())
                receipts[p["id"].get<std::string>()] = p;
        }
    }
    std::set<std::string> prev_roles;
    for (const auto &x : previous) {
        if (x.is_array() && x.size() >= 1 && x[0].is_string())
            prev_roles.insert(x[0].get<std::string>());
    }
    json sec_refs = (row.contains("secondary_cardinal_references") && row["secondary_cardinal_references"].is_object())
                        ? row["secondary_cardinal_references"]
                        : json::object();
    json values = json::object();
    const std::string &prompt = row.at("prompt").get_ref<const std::string &>();
    for (const auto &role : prev_roles) {
        if (!roles.contains(role) || sec_refs.contains(role)) continue;
        std::map<int, json> valid;
        if (row.contains("role_checks") && row["role_checks"].is_array()) {
            for (const auto &chk : row["role_checks"]) {
                if (!chk.is_object() || chk.value("role", "") != role) continue;
                int64_t n = 0;
                int limit = (role == "choices") ? 32 : 16;
                if (!chk.contains("value") || !is_strict_int64(chk["value"], n) || n < 1 || n > limit)
                    continue;
                std::string changed = replace_cp_span(prompt, roles[role].at("start").get<size_t>(),
                                                      roles[role].at("end").get<size_t>(), std::to_string(n));
                int cv = (role == "choices") ? static_cast<int>(n) : c.at("value").get<int>();
                int sv = (role == "choices") ? s.at("value").get<int>() : static_cast<int>(n);
                u128 oracle = u128_pow(static_cast<uint64_t>(cv), static_cast<uint64_t>(sv));
                json oracle_j = (oracle <= static_cast<u128>(std::numeric_limits<uint64_t>::max()))
                                    ? json(static_cast<uint64_t>(oracle))
                                    : json(u128_to_string(oracle));
                std::string tid = chk.value("teacher_id", "");
                auto rit = receipts.find(tid);
                if (rit == receipts.end()) continue;
                const json &proof = rit->second;
                if (!independent_receipt(proof, row, json::array()) ||
                    !chk.contains("observed") || !json_same(chk["observed"], oracle_j) ||
                    !chk.contains("expected") || !json_same(chk["expected"], oracle_j)) {
                    continue;
                }
                if (!proof.contains("request") || !proof["request"].is_object() ||
                    !proof["request"].contains("messages") || !proof["request"]["messages"].is_array() ||
                    proof["request"]["messages"].empty()) {
                    continue;
                }
                json expected_user = {{"role", "user"}, {"content", changed}};
                if (!json_same(proof["request"]["messages"].back(), expected_user)) continue;
                const json &answer = proof.at("structured");
                json opt1 = {{"count", oracle_j}, {"determined", true}};
                json opt2 = {{"determined", true}, {"alternatives", cv}, {"positions", sv}, {"total", oracle_j}};
                if (!json_same(answer, opt1) && !json_same(answer, opt2)) continue;
                valid[static_cast<int>(n)] = json{
                    {"value", n}, {"expected", oracle_j}, {"observed", oracle_j}, {"teacher_id", proof.at("id")},
                };
            }
        }
        std::set<int> prev_vals;
        for (const auto &x : previous) {
            if (x.is_array() && x.size() >= 2 && x[0] == role && is_strict_int(x[1]))
                prev_vals.insert(x[1].get<int>());
        }
        bool has_extra = false;
        for (const auto &[nv, _] : valid) {
            if (!prev_vals.count(nv)) { has_extra = true; break; }
        }
        if (has_extra && valid.size() >= 2) {
            json arr = json::array();
            for (const auto &[_, v] : valid) arr.push_back(v);
            values[role] = std::move(arr);
        }
    }
    if (values.empty()) return std::nullopt;
    json dep_list = json::array();
    for (auto it = sec_refs.begin(); it != sec_refs.end(); ++it) dep_list.push_back(it.key());
    json proof = {
        {"teacher_request_id", row.at("teacher_id")},
        {"proof", "Offline verification of original input, native changed questions, role-specific answers and complete successful intervention set."},
        {"fixed_roles", row.at("fixed_roles")},
        {"dependent_roles", std::move(dep_list)},
        {"source_review", row.at("id")},
        {"requalified_values", std::move(values)},
    };
    StoreGuard store(store_dir, 0);
    return admit_form_cpp(store_dir, store.handle, prompt, c, s, proof);
}

std::optional<json> recover_symbolic_scope_cpp(const fs::path &store_dir, const json &row,
                                               anpm_induced_teacher_cb teacher_cb, void *ctx) {
    if (!row.is_object()) return std::nullopt;
    json record = (row.contains("role_form") && row["role_form"].is_object()) ? row["role_form"] : json::object();
    std::set<std::string> names;
    if (record.contains("requalified") && record["requalified"].is_array()) {
        for (const auto &el : record["requalified"]) {
            if (el.is_array() && el.size() >= 2 && el[0].is_string())
                names.insert(el[0].get<std::string>());
        }
    }
    if (row.value("curriculum", false) || names.empty() ||
        !row.contains("scope_counterexamples") || !row["scope_counterexamples"].is_array() ||
        row["scope_counterexamples"].empty() || !choice_role_compatible_cpp(row)) {
        return std::nullopt;
    }
    std::unordered_map<std::string, json> probes;
    if (row.contains("quantity_probes") && row["quantity_probes"].is_array()) {
        for (const auto &x : row["quantity_probes"]) {
            if (x.is_object() && x.contains("id") && x["id"].is_string())
                probes[x["id"].get<std::string>()] = x;
        }
    }
    const json &roles = row.at("source_roles");
    json sec_refs = (row.contains("secondary_cardinal_references") && row["secondary_cardinal_references"].is_object())
                        ? row["secondary_cardinal_references"]
                        : json::object();
    const std::string &prompt = row.at("prompt").get_ref<const std::string &>();
    json values = json::object();
    for (const auto &role : names) {
        if (sec_refs.contains(role)) continue;
        std::map<int, json> valid;
        if (row.contains("role_checks") && row["role_checks"].is_array()) {
            for (const auto &x : row["role_checks"]) {
                if (!x.is_object() || x.value("role", "") != role ||
                    !x.contains("expected") || !x.contains("observed") ||
                    !json_same(x["expected"], x["observed"])) {
                    continue;
                }
                auto pit = probes.find(x.value("teacher_id", ""));
                if (pit == probes.end() || !independent_receipt(pit->second, row, json::array()))
                    continue;
                const json &native = pit->second;
                std::string text = replace_cp_span(prompt, roles.at(role).at("start").get<size_t>(),
                                                   roles.at(role).at("end").get<size_t>(),
                                                   std::to_string(x.at("value").get<int>()));
                if (!native.contains("request") || !native["request"].contains("messages") ||
                    native["request"]["messages"].empty() ||
                    !json_same(native["request"]["messages"].back(), json{{"role", "user"}, {"content", text}})) {
                    continue;
                }
                const json &res = native.at("structured");
                if (!res.contains("determined") || !res["determined"].is_boolean() || !res["determined"].get<bool>())
                    continue;
                json val_field = res.contains("count") ? res["count"]
                                 : (res.contains("total") ? res["total"] : json(nullptr));
                if (!json_same(val_field, x["expected"])) continue;
                valid[x.at("value").get<int>()] = x;
            }
        }
        if (valid.size() >= 3) {
            json arr = json::array();
            for (const auto &[_, v] : valid) arr.push_back(v);
            values[role] = std::move(arr);
        }
    }
    if (values.empty()) return std::nullopt;
    json item = row;
    item["store"] = store_dir.string();
    json dep_list = json::array();
    for (auto it = sec_refs.begin(); it != sec_refs.end(); ++it) dep_list.push_back(it.key());
    json ev = {
        {"teacher_request_id", row.at("teacher_id")},
        {"proof", "Independent symbolic and held-back scope qualification."},
        {"fixed_roles", row.at("fixed_roles")},
        {"dependent_roles", std::move(dep_list)},
        {"requalified_values", values},
        {"review_id", row.at("id")},
    };
    json cache = json::array();
    StoreGuard store(store_dir, 0);
    auto [rec2, reasons] = qualify_variable_roles_probe(
        store_dir, store.handle, item, roles.at("choices"), roles.at("slots"), values,
        row.at("scope_counterexamples"), cache, ev, record, teacher_cb, ctx);
    return json{
        {"review_id", row.at("id")},
        {"record", std::move(rec2)},
        {"results", std::move(reasons)},
        {"probes", std::move(cache)},
    };
}

/* ============================================================================
 * 6. moc_repeated_choices.py qualify & serve (handle)
 * ============================================================================ */

std::optional<json> qualify_repeated_choices_cpp(const fs::path &store_dir, const json &item,
                                                 std::string_view guess,
                                                 anpm_induced_teacher_cb teacher_cb, void *ctx) {
    if (!item.is_object() || !item.contains("prompt") || !item["prompt"].is_string() ||
        item.value("image_present", false)) {
        return std::nullopt;
    }
    auto dims = repeated_choices_bind_cpp(item["prompt"].get_ref<const std::string &>());
    if (!dims.has_value()) return std::nullopt;

    struct Hyp {
        std::string name;
        std::function<u128(uint64_t, uint64_t)> fn;
    };
    const std::vector<Hyp> hyps = {
        {"choices ** slots", [](uint64_t c, uint64_t s) { return u128_pow(c, s); }},
        {"slots ** choices", [](uint64_t c, uint64_t s) { return u128_pow(s, c); }},
        {"choices * slots", [](uint64_t c, uint64_t s) { return static_cast<u128>(c) * static_cast<u128>(s); }},
        {"ordered without replacement", [](uint64_t c, uint64_t s) { return u128_perm(c, s); }},
        {"unordered with replacement", [](uint64_t c, uint64_t s) { return u128_comb(c + s - 1, s); }},
        {"unordered without replacement", [](uint64_t c, uint64_t s) { return u128_comb(c, s); }},
    };

    json observations = json::array();
    json vocab = json::array();
    for (const auto &h : hyps) vocab.push_back(h.name);
    json selection = {
        {"vocabulary", std::move(vocab)},
        {"survivors", json::array()},
        {"chosen_before_confirmation", nullptr},
    };
    auto withheld = [&](const std::string &reason) {
        return json{
            {"proposed_domain", std::string(guess)},
            {"rules", json::array()},
            {"quantity_probes", observations},
            {"choice_selection", selection},
            {"decision", "withheld"},
            {"reason", reason},
        };
    };

    auto source = repeated_choices_conclusion_cpp(item.value("teacher_answer", ""));
    std::vector<size_t> candidates;
    if (source.has_value()) {
        for (size_t i = 0; i < hyps.size(); ++i) {
            if (*source == hyps[i].fn(static_cast<uint64_t>(dims->choices),
                                      static_cast<uint64_t>(dims->slots))) {
                candidates.push_back(i);
            }
        }
    }
    selection["survivors"].push_back(candidates.size());
    if (candidates.empty())
        return withheld("The original answer did not establish an eligible count.");

    std::vector<std::pair<int, int>> probes;
    for (auto p : {std::pair{3, 2}, std::pair{2, 4}, std::pair{4, 3}, std::pair{5, 2}}) {
        if (p != std::pair{dims->choices, dims->slots}) probes.push_back(p);
        if (probes.size() == 3) break;
    }

    for (size_t idx = 0; idx < probes.size(); ++idx) {
        auto [c, s] = probes[idx];
        if (idx == 2) {
            if (candidates.size() != 1 || hyps[candidates[0]].name != "choices ** slots")
                return withheld("The observed counts do not uniquely select the verified ordered product.");
            selection["chosen_before_confirmation"] = hyps[candidates[0]].name;
        }
        std::string prompt = "A code has " + std::to_string(s) + " positions and " +
                             std::to_string(c) + " symbols. Symbols can repeat. "
                             "Every position must be filled. How many codes are possible?";
        json msgs = json::array({
            json{{"role", "system"},
                 {"content",
                  "Solve the question. Give a short calculation in ordinary text. "
                  "End with RESULT = <number> using the actual numeric answer."}},
            json{{"role", "user"}, {"content", prompt}},
        });
        check_ram_headroom(10);
        json reply = call_teacher_cpp(msgs, nullptr, 1024, teacher_cb, ctx);
        json witness = {{"prompt", prompt}};
        for (const char *k : {"id", "teacher_adapter", "teacher_identity", "teacher_provider", "answer",
                              "finish_reason", "prompt_rows", "decode_rows", "elapsed_ms", "usage"}) {
            if (reply.contains(k)) witness[k] = reply[k];
        }
        bool verified = independent_receipt(witness, item, observations);
        observations.push_back(witness);
        auto observed = repeated_choices_conclusion_cpp(witness.value("answer", ""));
        u128 oracle = u128_pow(static_cast<uint64_t>(c), static_cast<uint64_t>(s));
        if (!verified || !observed.has_value() || *observed != oracle)
            return withheld("A changed answer failed independent enumeration or lacked complete teacher evidence.");
        if (idx < 2) {
            std::vector<size_t> next_cand;
            for (size_t hi : candidates) {
                if (hyps[hi].fn(static_cast<uint64_t>(c), static_cast<uint64_t>(s)) == *observed)
                    next_cand.push_back(hi);
            }
            candidates = std::move(next_cand);
            selection["survivors"].push_back(candidates.size());
        } else {
            if (repeated_choices_execute_cpp(repeated_choices_graph(), ChoiceDimensions(c, s)) != *observed)
                return withheld("The reserved confirmation disagreed with the selected graph.");
        }
    }

    json evidence = {
        {"teacher_request_id", item.at("teacher_id")},
        {"teacher_adapter", item.contains("teacher_adapter") ? item["teacher_adapter"] : json(nullptr)},
        {"teacher_answer_sha256", to_hex(sha256_sv(item.at("teacher_answer").get_ref<const std::string &>()))},
        {"teacher_equation", selection.at("chosen_before_confirmation")},
        {"review_id", item.at("id")},
        {"proof", "Enumerated ordered Cartesian products on changed inputs."},
        {"changed_inputs", observations},
        {"induction", selection},
    };
    StoreGuard store(store_dir, 0);
    json contract = repeated_choices_contract();
    auto prior = store_lookup_execution_cpp(store.handle, contract);
    json packed = repeated_choices_graph();
    json prog_ops = json::array();
    for (const auto &n : packed.at("nodes")) prog_ops.push_back(n.at("op"));
    store_admit_cpp(store.handle, contract, prog_ops, evidence, &packed);

    json res = {
        {"proposed_domain", std::string(guess)},
        {"rules", json::array()},
        {"quantity_probes", std::move(observations)},
        {"choice_selection", std::move(selection)},
        {"decision", prior.has_value() ? "verified" : "admitted"},
        {"contract_id", contract_id_cpp(contract)},
        {"reason", "Unique ordered-product program confirmed by an additional independently solved example."},
    };
    if (!prior.has_value()) {
        res["clause_followup"] = enqueue_clause_seed(store_dir, item);
    }
    return res;
}

ServeResult serve_repeated_choices_cpp(const fs::path &store_dir, std::string_view prompt) {
    StoreGuard store(store_dir, 0);
    json stages = json::array();
    auto add_stage = [&](const std::string &key, const std::string &label,
                         const std::string &status, const json &details) {
        stages.push_back(json{{"key", key}, {"label", label}, {"status", status}, {"details", details}});
    };

    std::optional<ChoiceDimensions> dims;
    std::optional<json> learned;

    auto form_res = resolve_form_cpp(store.handle, prompt);
    if (form_res.found) {
        if (!form_res.dims.has_value()) {
            add_stage("choice_role_guard", "Check the learned wording guard", "deferred", form_res.details);
            json run = {
                {"handled", false},
                {"choice_role_veto", form_res.details},
                {"stages", std::move(stages)},
            };
            return ServeResult{false, true, std::move(run)};
        }
        dims = form_res.dims;
        learned = std::move(form_res.details);
    } else {
        dims = repeated_choices_bind_cpp(prompt);
        if (!dims.has_value()) {
            auto fam = bind_family_cpp(store.handle, prompt);
            if (!fam.has_value()) return ServeResult{false, false, nullptr};
            dims = fam->first;
            learned = std::move(fam->second);
        }
    }

    json contract = repeated_choices_contract();
    auto record = store_lookup_execution_cpp(store.handle, contract);
    if (!record.has_value() || !record->value("numeric_qualified", false) ||
        !record->contains("graph") || !json_same((*record)["graph"], repeated_choices_graph())) {
        return ServeResult{false, false, nullptr};
    }

    json run = json::object();
    if (learned.has_value()) {
        run["router_binding"] = *learned;
        add_stage("learned_choice_roles", "Teacher-verified wording \xC2\xB7 choices and slots", "ok", *learned);
    }
    json bindings = {
        {"choices", dims->choices},
        {"slots", dims->slots},
        {"repetition", true},
        {"ordered", true},
        {"empty_slots", false},
    };
    add_stage("bind", "Bind ordered, filled positions and repeatable choices", "ok", bindings);
    std::string identity = contract_id_cpp(contract);
    json admission = {
        {"event", "hit"},
        {"label", "Load the qualified finite-choice graph"},
        {"status", "ok"},
        {"contract", contract},
        {"receipt_contract_id", identity},
    };
    u128 total = repeated_choices_execute_cpp(record->at("graph"), *dims, &stages);
    std::string ans = u128_to_string(total);
    add_stage("finish", "Return the number of possible ordered outcomes", "ok", json{{"answer", ans}});

    run["handled"] = true;
    run["route"] = "moc";
    run["accepted"] = true;
    run["answer"] = ans;
    run["variant"] = "ordered_independent_choices";
    run["bindings"] = std::move(bindings);
    run["program"] = record->at("program");
    run["compiled_graph"] = record->at("graph");
    run["contract_id"] = std::move(identity);
    run["admission"] = std::move(admission);
    run["stages"] = std::move(stages);
    return ServeResult{true, false, std::move(run)};
}

} // namespace anpm::induced_detail

/* ============================================================================
 * C ABI exports for Choice Clauses, Role Forms, Role Teaching & Repeated Choices
 * ============================================================================ */

extern "C" {

using namespace anpm::induced_detail;

int anpm_choice_clauses_parse(const char *prompt, char **json_out) {
    clear_error();
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        auto shape = source_shape_cpp(prompt);
        if (!shape.has_value()) {
            *json_out = nullptr;
            return 0;
        }
        json out = {
            {"parts", shape->parts},
            {"choices", shape->dims.choices},
            {"slots", shape->dims.slots},
            {"contract", shape->contract},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_choice_clauses_split(const char *prompt, char **json_out) {
    clear_error();
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        json out = split_clauses_cpp(prompt);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_choice_clauses_compile(const char *req_json, char **json_out) {
    clear_error();
    try {
        if (!req_json || !json_out) throw std::invalid_argument("Null argument");
        json j = json::parse(req_json);
        if (!j.is_object() || !j.contains("parts") || !j["parts"].is_array() ||
            !j.contains("choices") || !j.contains("slots")) {
            throw std::invalid_argument("compile_family requires parts, choices, slots");
        }
        auto parts = j["parts"].get<std::vector<std::string>>();
        ChoiceDimensions dims(j["choices"].get<int>(), j["slots"].get<int>());
        std::map<int, std::string> alts;
        if (j.contains("alternatives") && j["alternatives"].is_object()) {
            for (auto it = j["alternatives"].begin(); it != j["alternatives"].end(); ++it) {
                alts[std::stoi(it.key())] = it.value().get<std::string>();
            }
        }
        Bytes code = compile_family_cpp(parts, dims, alts);
        json out = {
            {"format", "verified-choice-clauses.v1"},
            {"program_hex", to_hex(code)},
            {"bytes", code.size()},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_choice_clauses_bind(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    try {
        if (!store_path || !prompt || !json_out) throw std::invalid_argument("Null argument");
        StoreGuard store(expand_and_resolve(store_path), 0);
        auto res = bind_family_cpp(store.handle, prompt);
        if (!res.has_value()) {
            *json_out = nullptr;
            return 0;
        }
        json out = {
            {"choices", res->first.choices},
            {"slots", res->first.slots},
            {"binding", res->second},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_choice_clauses_teach(const char *store_path, const char *item_json,
                              anpm_induced_teacher_cb teacher_cb, void *ctx,
                              char **json_out) {
    clear_error();
    try {
        if (!store_path || !item_json || !json_out) throw std::invalid_argument("Null argument");
        json item = json::parse(item_json);
        json out = teach_clauses_cpp(expand_and_resolve(store_path), item, teacher_cb, ctx);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_choice_role_number_spans(const char *prompt, char **json_out) {
    clear_error();
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        json arr = json::array();
        for (const auto &sp : number_spans_cpp(prompt)) arr.push_back(sp.to_json());
        *json_out = dup_string(arr.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_choice_role_forms_admit(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    try {
        if (!store_path || !req_json || !json_out) throw std::invalid_argument("Null argument");
        json req = json::parse(req_json);
        if (!req.is_object() || !req.contains("prompt") || !req["prompt"].is_string() ||
            !req.contains("choices_span") || !req.contains("slots_span") || !req.contains("evidence")) {
            throw std::invalid_argument("admit_form requires prompt, choices_span, slots_span, evidence");
        }
        fs::path sdir = expand_and_resolve(store_path);
        StoreGuard store(sdir, 0);
        json out = admit_form_cpp(sdir, store.handle, req["prompt"].get_ref<const std::string &>(),
                                  req["choices_span"], req["slots_span"], req["evidence"]);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_choice_role_forms_match(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    try {
        if (!store_path || !prompt || !json_out) throw std::invalid_argument("Null argument");
        StoreGuard store(expand_and_resolve(store_path), 0);
        auto res = resolve_form_cpp(store.handle, prompt);
        if (!res.found) {
            *json_out = nullptr;
            return 0;
        }
        if (!res.dims.has_value()) {
            json out = {{"matched", false}, {"choice_role_veto", res.details}};
            *json_out = dup_string(out.dump());
            return 0;
        }
        json out = {
            {"matched", true},
            {"choices", res.dims->choices},
            {"slots", res.dims->slots},
            {"binding", res.details},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_choice_role_teach(const char *store_path, const char *req_json,
                           anpm_induced_teacher_cb teacher_cb, void *ctx,
                           char **json_out) {
    clear_error();
    try {
        if (!store_path || !req_json || !json_out) throw std::invalid_argument("Null argument");
        json req = json::parse(req_json);
        if (!req.is_object()) throw std::invalid_argument("req_json must be a JSON object");
        const json &item = (req.contains("item") && req["item"].is_object()) ? req["item"] : req;
        std::string guess = req.value("guess", "basic_math");
        auto res = teach_choice_roles_cpp(expand_and_resolve(store_path), item, guess, teacher_cb, ctx);
        if (!res.has_value()) {
            *json_out = nullptr;
            return 0;
        }
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_choice_role_probe(const char *packet_json,
                           anpm_induced_teacher_cb teacher_cb, void *ctx,
                           char **json_out) {
    clear_error();
    try {
        if (!packet_json || !json_out) throw std::invalid_argument("Null argument");
        json packet = json::parse(packet_json);
        json out = complete_worker_probe_cpp(packet, teacher_cb, ctx);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_choice_role_compatible(const char *item_json) {
    clear_error();
    try {
        if (!item_json) throw std::invalid_argument("Null argument");
        json item = json::parse(item_json);
        return choice_role_compatible_cpp(item) ? 1 : 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_choice_role_visible_count(const char *text, char **json_out) {
    clear_error();
    try {
        if (!json_out) throw std::invalid_argument("Null argument");
        if (!text) {
            *json_out = nullptr;
            return 0;
        }
        auto v = visible_count_cpp(text);
        if (!v.has_value()) {
            *json_out = nullptr;
            return 0;
        }
        json out = {{"value", u128_to_string(*v)}};
        if (*v <= static_cast<u128>(std::numeric_limits<uint64_t>::max()))
            out["int"] = static_cast<uint64_t>(*v);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_choice_role_recover(const char *store_path, const char *row_json,
                             int symbolic, anpm_induced_teacher_cb teacher_cb,
                             void *ctx, char **json_out) {
    clear_error();
    try {
        if (!store_path || !row_json || !json_out) throw std::invalid_argument("Null argument");
        json row = json::parse(row_json);
        fs::path sdir = expand_and_resolve(store_path);
        auto res = symbolic ? recover_symbolic_scope_cpp(sdir, row, teacher_cb, ctx)
                            : recover_validated_values_cpp(sdir, row);
        if (!res.has_value()) {
            *json_out = nullptr;
            return 0;
        }
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_repeated_choices_bind(const char *prompt, char **json_out) {
    clear_error();
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        auto dims = repeated_choices_bind_cpp(prompt);
        if (!dims.has_value()) {
            *json_out = nullptr;
            return 0;
        }
        json out = {{"choices", dims->choices}, {"slots", dims->slots}};
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_repeated_choices_conclusion(const char *answer, char **json_out) {
    clear_error();
    try {
        if (!answer || !json_out) throw std::invalid_argument("Null argument");
        auto v = repeated_choices_conclusion_cpp(answer);
        if (!v.has_value()) {
            *json_out = nullptr;
            return 0;
        }
        json out = {{"value", u128_to_string(*v)}};
        if (*v <= static_cast<u128>(std::numeric_limits<uint64_t>::max()))
            out["int"] = static_cast<uint64_t>(*v);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_repeated_choices_qualify(const char *store_path, const char *req_json,
                                  anpm_induced_teacher_cb teacher_cb, void *ctx,
                                  char **json_out) {
    clear_error();
    try {
        if (!store_path || !req_json || !json_out) throw std::invalid_argument("Null argument");
        json req = json::parse(req_json);
        if (!req.is_object()) throw std::invalid_argument("req_json must be a JSON object");
        const json &item = (req.contains("item") && req["item"].is_object()) ? req["item"] : req;
        std::string guess = req.value("guess", "basic_math");
        auto res = qualify_repeated_choices_cpp(expand_and_resolve(store_path), item, guess, teacher_cb, ctx);
        if (!res.has_value()) {
            *json_out = nullptr;
            return 0;
        }
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_repeated_choices_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    try {
        if (!store_path || !prompt || !json_out) throw std::invalid_argument("Null argument");
        auto res = serve_repeated_choices_cpp(expand_and_resolve(store_path), prompt);
        if (res.handled) {
            *json_out = dup_string(res.run.dump());
            return 1;
        }
        if (res.vetoed) {
            *json_out = dup_string(res.run.dump());
            return 0;
        }
        *json_out = nullptr;
        return 0;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
