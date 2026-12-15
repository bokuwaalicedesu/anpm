#include "relations_internal.hpp"

namespace anpm::rel {

/* ============================================================================
 * 1. Discrete Integer Relations (moc_discrete_relation.py & moc_discrete_teacher.py)
 * ============================================================================ */

namespace discrete {

constexpr const char *VERSION = "discrete-integer-language.v1";
constexpr int64_t MAX_BOUND = 1000000000LL; // 10^9

const std::map<std::string, Bytes> &programs() {
    static const std::map<std::string, Bytes> kProgs = {
        {"multiple", Bytes{1, 2, 4, 0, 5, 0, 6}},
        {"power_digit", Bytes{0, 1, 3, 7}},
    };
    return kProgs;
}

const std::map<std::string, std::array<std::string, 2>> &ports() {
    static const std::map<std::string, std::array<std::string, 2>> kPorts = {
        {"multiple", {"divisor", "exclusive_limit"}},
        {"power_digit", {"base", "exponent"}},
    };
    return kPorts;
}

json relation_key(const std::string &family) {
    return json{{"domain", "integer_expression"}, {"policy", VERSION}, {"operation", family}};
}

std::string program_hex(const std::string &family) {
    const auto &p = programs().at(family);
    return to_hex(p.data(), p.size());
}

json pack_vocab(const std::string &family, const json &vocab) {
    if (!programs().count(family)) throw ValueError("Unknown discrete relation family.");
    return json::array({VERSION, program_hex(family), pack_b85_json(vocab)});
}

bool is_term_phrase(std::string_view t) {
    if (t.empty()) return false;
    int words = 0;
    size_t i = 0, n = t.size();
    while (i < n) {
        size_t s = i;
        while (i < n && is_ascii_lower(t[i])) ++i;
        if (i == s) return false;
        ++words;
        if (words > 7) return false;
        if (i == n) break;
        if (t[i] != ' ') return false;
        ++i;
        if (i == n) return false;
    }
    return words >= 1 && words <= 7;
}

json unpack_vocab(const std::string &family, const json &program) {
    if (!programs().count(family)) throw ValueError("Unsupported integer reader.");
    if (!program.is_array() || program.size() != 3 || !program[0].is_string() ||
        !program[1].is_string() || !program[2].is_string() ||
        program[0].get<std::string>() != VERSION ||
        program[1].get<std::string>() != program_hex(family) ||
        program[2].get<std::string>().size() > 16384) {
        throw ValueError("Unsupported integer reader.");
    }
    json vocab;
    try {
        vocab = unpack_b85_json(program[2].get<std::string>(), 16384, 32768);
    } catch (const std::exception &) {
        throw ValueError("Incomplete integer reader.");
    }
    std::set<std::string> required =
        (family == "multiple") ? std::set<std::string>{"MAX", "LIMIT", "STEP"}
                               : std::set<std::string>{"DIGIT", "POSITION", "POWER"};
    if (!vocab.is_object() || vocab.size() != required.size()) {
        throw ValueError("Incomplete integer reader.");
    }
    for (const auto &k : required) {
        if (!vocab.contains(k)) throw ValueError("Incomplete integer reader.");
        const auto &terms = vocab[k];
        if (!terms.is_array() || terms.size() > 120) throw ValueError("Invalid reader terms.");
        for (const auto &t : terms) {
            if (!t.is_string() || !is_term_phrase(t.get<std::string>())) {
                throw ValueError("Invalid reader terms.");
            }
        }
    }
    return vocab;
}

int64_t pow_mod_u64(uint64_t base, uint64_t exp, uint64_t mod) {
    if (mod == 1) return 0;
    uint64_t result = 1 % mod;
    base %= mod;
    while (exp > 0) {
        if (exp & 1ULL) result = (result * base) % mod;
        base = (base * base) % mod;
        exp >>= 1ULL;
    }
    return static_cast<int64_t>(result);
}

int64_t evaluate_code(const std::string &family, const Bytes &code, int64_t a, int64_t b) {
    auto it = programs().find(family);
    if (it == programs().end() || code != it->second || !(0 <= a && a < MAX_BOUND) ||
        !(0 < b && b < MAX_BOUND) || (family == "multiple" && !(0 < a && a < b))) {
        throw ValueError("Unsupported operands or operation.");
    }
    std::vector<int64_t> stack;
    for (uint8_t node : code) {
        if (node < 4) {
            int64_t vals[4] = {a, b, 1, 10};
            stack.push_back(vals[node]);
        } else if (node == 7) {
            if (stack.size() < 3) throw ValueError("Stack underflow.");
            int64_t modulus = stack.back();
            stack.pop_back();
            int64_t exponent = stack.back();
            stack.pop_back();
            int64_t base = stack.back();
            stack.pop_back();
            stack.push_back(pow_mod_u64(static_cast<uint64_t>(base),
                                        static_cast<uint64_t>(exponent),
                                        static_cast<uint64_t>(modulus)));
        } else {
            if (stack.size() < 2) throw ValueError("Stack underflow.");
            int64_t right = stack.back();
            stack.pop_back();
            int64_t left = stack.back();
            stack.pop_back();
            if (node == 4) stack.push_back(left - right);
            else if (node == 5) stack.push_back(left / right);
            else if (node == 6) stack.push_back(left * right);
            else throw ValueError("Unknown opcode.");
        }
    }
    if (stack.empty()) throw ValueError("Empty stack.");
    return stack[0];
}

bool is_valid_integer_tok(std::string_view n) {
    if (n.empty() || n.size() > 9) return false;
    if (n == "0") return true;
    if (n[0] < '1' || n[0] > '9') return false;
    for (char c : n) {
        if (!is_ascii_digit(c)) return false;
    }
    return true;
}

std::vector<std::pair<size_t, size_t>> find_number_spans(std::string_view prompt) {
    std::vector<std::pair<size_t, size_t>> out;
    for (size_t i = 0; i < prompt.size();) {
        if (is_ascii_digit(prompt[i])) {
            size_t j = i;
            while (j < prompt.size() && is_ascii_digit(prompt[j])) ++j;
            out.emplace_back(i, j);
            i = j;
        } else {
            ++i;
        }
    }
    return out;
}

bool plausibility(std::string_view prompt) {
    if (prompt.empty() || prompt.size() > 180) return false;
    auto spans = find_number_spans(prompt);
    if (spans.size() != 2) return false;
    for (auto [a, b] : spans) {
        if (!is_valid_integer_tok(prompt.substr(a, b - a))) return false;
    }
    return true;
}

std::string regex_escape(std::string_view s) {
    std::string out;
    out.reserve(s.size() * 2);
    for (char c : s) {
        if (std::string_view(R"(\.^$|()[]{}*+?)").find(c) != std::string_view::npos) {
            out.push_back('\\');
        }
        out.push_back(c);
    }
    return out;
}

std::string oneof_regex(const json &phrases_arr) {
    std::vector<std::string> phrases;
    if (phrases_arr.is_array()) {
        for (const auto &v : phrases_arr) {
            if (v.is_string()) phrases.push_back(v.get<std::string>());
        }
    }
    if (phrases.empty()) return "(?!)";
    std::sort(phrases.begin(), phrases.end(),
              [](const std::string &a, const std::string &b) { return a.size() > b.size(); });
    std::string out = "(?:";
    for (size_t i = 0; i < phrases.size(); ++i) {
        if (i) out.push_back('|');
        out.append(regex_escape(phrases[i]));
    }
    out.push_back(')');
    return out;
}

std::optional<std::pair<int64_t, int64_t>> bind_discrete(const std::string &family,
                                                         const json &vocab,
                                                         std::string_view prompt) {
    if (!plausibility(prompt)) return std::nullopt;
    std::string q = normalized_ws_lower(prompt);
    if (!q.empty() && (q.back() == '?' || q.back() == '.')) {
        q.pop_back();
        while (!q.empty() && is_ascii_space(q.back())) q.pop_back();
    }
    // Strip paired math-mode delimiters
    static const std::regex kMathMode(R"(\$([0-9^{} ]+)\$|\\\(([0-9^{} ]+)\\\))");
    {
        std::string out;
        size_t last = 0;
        for (auto it = std::sregex_iterator(q.begin(), q.end(), kMathMode);
             it != std::sregex_iterator(); ++it) {
            size_t pos = static_cast<size_t>(it->position(0));
            size_t len = static_cast<size_t>(it->length(0));
            out.append(q.substr(last, pos - last));
            out.append((*it)[1].matched ? (*it)[1].str() : (*it)[2].str());
            last = pos + len;
        }
        out.append(q.substr(last));
        q = std::move(out);
    }
    static const std::regex kExpBrace(R"(\^ *\{([0-9]+)\})");
    q = std::regex_replace(q, kExpBrace, "^$1");

    const std::string INT_PAT = "(?:0|[1-9][0-9]{0,8})";
    const std::string ask =
        R"((?:(?:what(?:'s| is)?|which(?: is)?|find|give(?: me)?|tell me|show me|determine|calculate|choose|pick|select|name|return) )?)";
    const std::string the = R"((?:the )?)";

    std::set<std::pair<int64_t, int64_t>> pairs;
    if (family == "multiple") {
        const std::string unit = R"((?:(?:positive |whole )?(?:number|integer|value)s? )?)";
        const std::string adj = oneof_regex(vocab.at("MAX"));
        const std::string div = oneof_regex(vocab.at("STEP")) + " (" + INT_PAT + ")";
        const std::string cap = oneof_regex(vocab.at("LIMIT")) + " (" + INT_PAT + ")";
        const std::string link = R"((?:(?:that |which )?(?:is |are )?(?:a )?))";

        // Pair (pattern, a_is_group1)
        std::array<std::pair<std::string, bool>, 5> patterns = {{
            {"^" + ask + the + adj + " " + unit + link + div + " " + link + cap + "$", true},
            {"^" + ask + the + adj + " " + unit + link + cap + " " + link + div + "$", false},
            {"^(?:among|of|from) (?:all )?" + the + unit + link + div + " " + link + cap + ",? " +
                 ask + the + adj + "(?: one)?$",
             true},
            {"^" + ask + the + unit + link + cap + " " + link + div + " is " + the + adj + "$",
             false},
            {"^" + ask + the + unit + link + div + " " + link + cap + " is " + the + adj + "$",
             true},
        }};
        for (const auto &[pat, a_first] : patterns) {
            std::regex re(pat);
            std::smatch m;
            if (std::regex_match(q, m, re)) {
                int64_t g1 = std::stoll(m[1].str());
                int64_t g2 = std::stoll(m[2].str());
                pairs.emplace(a_first ? g1 : g2, a_first ? g2 : g1);
            }
        }
    } else if (family == "power_digit") {
        const std::string expr = "(" + INT_PAT + R"()(?: *\^ *| )" +
                                 oneof_regex(vocab.at("POWER")) + " )(" + INT_PAT + ")";
        const std::string place = oneof_regex(vocab.at("POSITION"));
        const std::string want =
            "(?:" + oneof_regex(vocab.at("DIGIT")) + "|digit in " + the + place + ")";

        std::array<std::string, 4> patterns = {
            "^" + ask + the + want + " (?:of|in|for) " + expr + "$",
            "^(?:in|for) " + expr + ",? " + ask + the + want + "$",
            "^(?:what|which) digit (?:is|appears) in " + the + place + " (?:of|in) " + expr + "$",
            "^(?:in|for) " + expr + ",? (?:what|which) digit (?:is|appears) in " + the + place + "$",
        };
        for (const auto &pat : patterns) {
            std::regex re(pat);
            std::smatch m;
            if (std::regex_match(q, m, re)) {
                pairs.emplace(std::stoll(m[1].str()), std::stoll(m[2].str()));
            }
        }
    } else {
        return std::nullopt;
    }

    if (pairs.size() != 1) return std::nullopt;
    auto [a, b] = *pairs.begin();
    if (b <= 0 || (family == "multiple" && !(0 < a && a < b))) return std::nullopt;
    return std::make_pair(a, b);
}

/* ============================================================================
 * Discrete Teacher (moc_discrete_teacher.py)
 * ============================================================================ */

const std::unordered_set<std::string> &purchase_function_words() {
    static const std::unordered_set<std::string> kFn = [] {
        auto toks = split_ws(
            "a an the is are was were do does did and , ; : i me my we our us you your he she "
            "they their it its this that there can could would has have had of to at in on by "
            "with from as for what which");
        return std::unordered_set<std::string>(toks.begin(), toks.end());
    }();
    return kFn;
}

const std::map<std::string, std::string> &role_defs() {
    static const std::map<std::string, std::string> kRoles = {
        {"MAX", "Select the greatest integer satisfying the constraints."},
        {"STEP", "Require divisibility by the number immediately following the phrase."},
        {"LIMIT", "The number immediately following the phrase is a STRICT upper bound. Equality forbidden."},
        {"DIGIT", "Return only the rightmost decimal digit (zero through nine)."},
        {"POWER", "Raise the first quantity to the power specified by the following quantity."},
    };
    return kRoles;
}

const std::map<std::string, std::string> &role_apps() {
    static const std::map<std::string, std::string> kApps = {
        {"MAX", "From eligible values 4, 8 and 12 choose 12."},
        {"STEP", "For parameter 7 allow 14 and 21 because the answer has to be divisible by 7."},
        {"LIMIT", "For boundary 20 accept 19 but reject 20 and 21."},
        {"DIGIT", "For 1234 return just 4."},
        {"POWER", "For 2 followed by 3 compute 8."},
    };
    return kApps;
}

std::vector<std::string> family_roles(const std::string &family) {
    if (family == "multiple") return {"MAX", "STEP", "LIMIT"};
    return {"DIGIT", "POWER"};
}

json compile_terms(const std::string &family, const std::map<std::string, std::vector<std::string>> &by_role,
                   const std::vector<std::string> &connectors = {},
                   const std::vector<std::string> &positions = {}) {
    static const std::regex kVeto(
        R"(\b(?:not|no|nor|never|or|equal\w*|inclus\w*|exceed\w*|least|lowest|smallest|second|nearest|first|left\w*|tens|hundreds)\b)");
    std::map<std::string, std::set<std::string>> out;

    if (family == "multiple") {
        static const std::regex kMax(
            R"(^(?:(?:\w+ )?the )?([a-z]+)(?: (?:whole |allowed )?(?:integer|number|value))?$)");
        static const std::regex kStep(R"(^(?:is )?(?:a )?([a-z]+) (of|by)$)");
        static const std::regex kLimit(
            R"(^(?:(?:must )?(?:stay|be|remain) )?strictly ([a-z]+(?: than)?)$)");

        if (auto it = by_role.find("MAX"); it != by_role.end()) {
            for (const auto &text : it->second) {
                std::smatch m;
                if (std::regex_match(text, m, kMax) && !std::regex_search(text, kVeto)) {
                    out["MAX"].insert(m[1].str());
                }
            }
        }
        if (auto it = by_role.find("STEP"); it != by_role.end()) {
            for (const auto &text : it->second) {
                std::smatch m;
                if (std::regex_match(text, m, kStep) && !std::regex_search(text, kVeto)) {
                    out["STEP"].insert(m[1].str() + " " + m[2].str());
                    if (m[2].str() == "of" && !ends_with(m[1].str(), "s")) {
                        out["STEP"].insert(m[1].str() + "s of");
                    }
                }
            }
        }
        if (auto it = by_role.find("LIMIT"); it != by_role.end()) {
            for (const auto &text : it->second) {
                std::smatch m;
                if (std::regex_match(text, m, kLimit) && !std::regex_search(text, kVeto)) {
                    out["LIMIT"].insert(m[1].str());
                    out["LIMIT"].insert("strictly " + m[1].str());
                }
            }
        }
        json res = json::object();
        for (const std::string &r : {std::string("MAX"), std::string("STEP"), std::string("LIMIT")}) {
            res[r] = std::vector<std::string>(out[r].begin(), out[r].end());
        }
        return res;
    }

    static const std::regex kDigit(R"(^([a-z]+ (?:decimal )?digit)(?: of)?$)");
    static const std::regex kPos(R"(^([a-z]+) (place|position|column)$)");
    if (auto it = by_role.find("DIGIT"); it != by_role.end()) {
        for (const auto &text : it->second) {
            std::smatch m;
            if (std::regex_match(text, m, kDigit) && !std::regex_search(text, kVeto)) {
                std::string g = m[1].str();
                if (g != "a digit" && g != "the digit" && g != "decimal digit") {
                    out["DIGIT"].insert(g);
                }
            }
        }
    }
    for (const auto &text : positions) {
        std::smatch m;
        if (std::regex_match(text, m, kPos) && !std::regex_search(text, kVeto)) {
            out["POSITION"].insert(text);
            out["DIGIT"].insert(m[1].str() + " digit");
        }
    }
    for (const auto &c : connectors) out["POWER"].insert(c);

    json res = json::object();
    for (const std::string &r :
         {std::string("DIGIT"), std::string("POSITION"), std::string("POWER")}) {
        res[r] = std::vector<std::string>(out[r].begin(), out[r].end());
    }
    return res;
}

std::map<std::string, int64_t> family_outcomes(const std::string &family, int64_t a, int64_t b) {
    std::map<std::string, int64_t> matching;
    matching[family] = evaluate_code(family, programs().at(family), a, b);
    if (family == "multiple") {
        matching["inclusive"] = (b / a) * a;
        matching["above"] = (b / a + 1) * a;
        matching["remainder"] = b % a;
        matching["quotient"] = b / a;
    } else {
        int64_t last2 = pow_mod_u64(static_cast<uint64_t>(a), static_cast<uint64_t>(b), 100);
        matching["tens"] = last2 / 10;
        matching["last_two"] = last2;
        matching["swapped"] = pow_mod_u64(static_cast<uint64_t>(b), static_cast<uint64_t>(a), 10);
    }
    return matching;
}

std::pair<std::string, json> identify_family(const fs::path &folder, const TeacherBridge &teacher,
                                             const std::string &prompt) {
    const std::string instruction =
        "Identify the complete requested output. multiple means the greatest integer divisible by "
        "one number and STRICTLY LESS than a second number. power_digit means the SINGLE rightmost "
        "base-ten digit of one integer raised to another integer. Other questions, additional "
        "constraints, ambiguity or missing operands require OTHER. Give the first input (divisor "
        "or base) and second input (exclusive limit or exponent) in mathematical order. No "
        "solution.";
    return teacher.guard_call(
        folder, "family", instruction, prompt,
        obj_schema(json{{"task", enum_schema({"multiple", "power_digit", "OTHER"})},
                        {"first", string_schema()},
                        {"second", string_schema()}}));
}

std::map<std::string, std::vector<std::string>> collect_words(const fs::path &folder,
                                                              const TeacherBridge &teacher,
                                                              const std::string &family,
                                                              const std::string &prompt) {
    auto roles = family_roles(family);
    std::map<std::string, std::vector<std::pair<std::string, std::string>>> assignments;
    static const std::regex kOfferRe(R"(^[a-z]+(?:[ '-][a-z]+){0,5}$)");
    auto offer = [&](std::string_view text, const std::string &role, const std::string &author) {
        std::string norm = normalized_ws_lower(text);
        if (std::regex_match(norm, kOfferRe)) {
            assignments[norm].emplace_back(role, author);
        }
    };

    std::string p_low = ascii_tolower(prompt);
    std::string p_sha = sha256_hex(prompt);
    static const std::regex kWordsSpan(R"([a-z]+(?: [a-z]+)*)");
    const auto &fn_words = purchase_function_words();
    for (auto it = std::sregex_iterator(p_low.begin(), p_low.end(), kWordsSpan);
         it != std::sregex_iterator(); ++it) {
        auto chunk = split_ws((*it)[0].str());
        for (size_t i = 0; i < chunk.size(); ++i) {
            if (fn_words.count(chunk[i])) continue;
            for (size_t j = i + 1; j <= std::min(chunk.size(), i + 3); ++j) {
                std::vector<std::string> slice(chunk.begin() + static_cast<ptrdiff_t>(i),
                                               chunk.begin() + static_cast<ptrdiff_t>(j));
                offer(join_words(slice), "SOURCE", p_sha);
            }
        }
    }

    std::array<std::string, 2> registers = {"ordinary casual English",
                                            "school textbook and worksheet English"};
    json w12_props = json::object();
    for (int i = 0; i < 12; ++i) w12_props["w" + std::to_string(i)] = string_schema();
    json w12_schema = obj_schema(w12_props);

    for (const auto &key : roles) {
        for (size_t view = 0; view < 2; ++view) {
            auto [author, entries] = teacher.guard_call(
                folder, "terms-" + key + "-" + std::to_string(view),
                "Provide different synonyms. Output only the phrase for each field. Do not write "
                "questions, solve problems, or repeat the prompt. Use no numbers.",
                "I need twelve short, varied English phrases conveying this precise meaning: " +
                    role_defs().at(key) +
                    " Use the shortest phrases people use, including prepositions if applicable. "
                    "Write in " +
                    registers[view] + ".",
                w12_schema);
            for (int i = 0; i < 12; ++i) {
                offer(entries.at("w" + std::to_string(i)).get<std::string>(), key, author);
            }
        }
    }

    json n8_props = json::object();
    for (int i = 0; i < 8; ++i) n8_props["n" + std::to_string(i)] = string_schema();
    auto [neg_author, exprs] = teacher.guard_call(
        folder, "alternatives",
        "Give eight short phrases which would CHANGE the operation, comparison or output in this "
        "problem. No numbers.",
        prompt, obj_schema(n8_props));
    for (int i = 0; i < 8; ++i) {
        offer(exprs.at("n" + std::to_string(i)).get<std::string>(), "OTHER", neg_author);
    }

    struct Rec {
        std::vector<std::pair<std::string, std::string>> authors;
        std::vector<std::pair<std::string, std::string>> votes;
        std::string role;
    };
    std::map<std::string, Rec> records;
    for (const auto &[p, v] : assignments) records[p].authors = v;

    std::vector<std::string> role_choices = roles;
    role_choices.push_back("OTHER");
    json choice_schema = enum_schema(role_choices);

    std::array<const std::map<std::string, std::string> *, 2> meanings = {&role_defs(), &role_apps()};
    for (size_t view = 0; view < 2; ++view) {
        std::vector<std::string> texts;
        texts.reserve(records.size());
        for (const auto &[k, _] : records) texts.push_back(k);
        PyRandom(view).shuffle(texts);

        std::string instructions =
            "Assign each English fragment to its precise mathematical meaning. "
            "Ambiguous/incomplete, opposite or merely related meanings are OTHER. ";
        for (size_t k = 0; k < roles.size(); ++k) {
            if (k) instructions.push_back('\n');
            instructions += roles[k] + ": " + meanings[view]->at(roles[k]);
        }
        for (size_t i = 0; i < texts.size(); i += 7) {
            size_t end = std::min(i + 7, texts.size());
            json block = json::object();
            json props = json::object();
            for (size_t j = 0; i + j < end; ++j) {
                std::string nm = "p" + std::to_string(j);
                block[nm] = texts[i + j];
                props[nm] = choice_schema;
            }
            auto [reviewer, verdict] = teacher.guard_call(
                folder, "readings-" + std::to_string(view) + "-" + std::to_string(i), instructions,
                py_json_dumps(block, true), obj_schema(props));
            for (size_t j = 0; i + j < end; ++j) {
                std::string nm = "p" + std::to_string(j);
                records[texts[i + j]].votes.emplace_back(verdict.at(nm).get<std::string>(),
                                                         reviewer);
            }
        }
    }

    json saved_records = json::object();
    std::map<std::string, std::vector<std::string>> out;
    for (const auto &r : roles) out[r] = {};
    for (auto &[phrase, entry] : records) {
        std::set<std::string> votes, authors;
        for (const auto &[r, _] : entry.votes) votes.insert(r);
        for (const auto &[r, _] : entry.authors) authors.insert(r);
        bool accepted = (votes.size() == 1) && (authors.count("SOURCE") || votes == authors);
        entry.role = accepted ? *votes.begin() : "OTHER";
        if (out.count(entry.role)) out[entry.role].push_back(phrase);

        json a_arr = json::array(), v_arr = json::array();
        for (const auto &[r, id] : entry.authors) a_arr.push_back(json::array({r, id}));
        for (const auto &[r, id] : entry.votes) v_arr.push_back(json::array({r, id}));
        saved_records[phrase] = {{"authors", a_arr}, {"votes", v_arr}, {"role", entry.role}};
    }
    if (!folder.empty()) atomic_save_json(folder / "accepted-words.json", saved_records);
    return out;
}

std::vector<std::string> power_connectors(const fs::path &folder, const TeacherBridge &teacher) {
    json p6_props = json::object();
    for (int i = 0; i < 6; ++i) p6_props["p" + std::to_string(i)] = string_schema();
    auto [_, proposals] = teacher.guard_call(
        folder, "connectors", "Fill in the blank with a few words, no numbers. Vary the phrase.",
        "In '2 ___ 7' what short English connecting words would mean exponentiation, 2^7? "
        "The number in words always comes AFTER the connector. Provide six variants.",
        obj_schema(p6_props));
    static const std::regex kConn(R"(^[A-Za-z]+(?: [A-Za-z]+){0,5}$)");
    std::set<std::string> phrases_set;
    for (int i = 0; i < 6; ++i) {
        std::string p = trim_ws(proposals.at("p" + std::to_string(i)).get<std::string>());
        if (std::regex_match(p, kConn)) phrases_set.insert(ascii_tolower(p));
    }
    if (phrases_set.empty()) return {};
    std::vector<std::string> phrases(phrases_set.begin(), phrases_set.end());
    std::set<std::string> accepted(phrases.begin(), phrases.end());

    std::array<std::pair<int64_t, int64_t>, 2> tests = {{{2, 5}, {4, 3}}};
    for (size_t i = 0; i < 2; ++i) {
        auto [base, exp] = tests[i];
        int64_t expected = 1;
        for (int64_t e = 0; e < exp; ++e) expected *= base;
        json prompts = json::object();
        json props = json::object();
        for (size_t k = 0; k < phrases.size(); ++k) {
            std::string nm = "p" + std::to_string(k);
            prompts[nm] = std::to_string(base) + " " + phrases[k] + " " + std::to_string(exp);
            props[nm] = json{{"type", "integer"}};
        }
        auto [_2, answers] = teacher.guard_call(
            folder, "connectors-apply-" + std::to_string(i),
            "Calculate the integer value of each expression. Output -1 when unclear.",
            py_json_dumps(prompts, true), obj_schema(props));
        std::set<std::string> next;
        for (size_t k = 0; k < phrases.size(); ++k) {
            std::string nm = "p" + std::to_string(k);
            if (accepted.count(phrases[k]) && is_json_strict_int(answers.at(nm)) &&
                answers.at(nm).get<int64_t>() == expected) {
                next.insert(phrases[k]);
            }
        }
        accepted = std::move(next);
    }
    return std::vector<std::string>(accepted.begin(), accepted.end());
}

std::vector<std::string> position_words(const fs::path &folder, const TeacherBridge &teacher) {
    json t8_props = json::object();
    for (int i = 0; i < 8; ++i) t8_props["t" + std::to_string(i)] = string_schema();
    auto [_, names] = teacher.guard_call(
        folder, "position-names", "You are describing place values in a primary-school textbook.",
        "List eight possible names for the POSITION or column of 7 in the decimal integer 8427. "
        "Describe its location in words, two or three words per entry. Do not include numerals.",
        obj_schema(t8_props));
    static const std::regex kPosW(R"(^[A-Za-z]+(?:[' ]+[A-Za-z]+){1,3}$)");
    std::set<std::string> opt_set;
    for (int i = 0; i < 8; ++i) {
        std::string p = trim_ws(names.at("t" + std::to_string(i)).get<std::string>());
        if (std::regex_match(p, kPosW)) opt_set.insert(ascii_tolower(p));
    }
    if (opt_set.empty()) return {};
    std::vector<std::string> options(opt_set.begin(), opt_set.end());
    std::set<std::string> passed(options.begin(), options.end());

    for (int value : {3605, 8594}) {
        json queries = json::object();
        json props = json::object();
        for (size_t i = 0; i < options.size(); ++i) {
            std::string k = "q" + std::to_string(i);
            queries[k] = options[i];
            props[k] = json{{"type", "integer"}};
        }
        queries["control"] = "tens place";
        props["control"] = json{{"type", "integer"}};
        auto [_2, answers] = teacher.guard_call(
            folder, "position-check-" + std::to_string(value),
            "For each location in this single decimal number, give the actual digit there or -1 if "
            "ambiguous.",
            std::to_string(value) + " " + py_json_dumps(queries, true), obj_schema(props));
        if (!is_json_strict_int(answers.at("control")) ||
            answers.at("control").get<int>() != (value / 10) % 10) {
            return {};
        }
        std::set<std::string> next;
        for (size_t i = 0; i < options.size(); ++i) {
            std::string k = "q" + std::to_string(i);
            if (passed.count(options[i]) && is_json_strict_int(answers.at(k)) &&
                answers.at(k).get<int>() == value % 10) {
                next.insert(options[i]);
            }
        }
        passed = std::move(next);
    }
    return std::vector<std::string>(passed.begin(), passed.end());
}

std::vector<json> checked_inputs(const fs::path &folder, const TeacherBridge &teacher,
                                 const std::string &prompt, const std::string &family,
                                 const std::array<std::pair<size_t, size_t>, 2> &positions) {
    std::array<std::pair<int64_t, int64_t>, 3> probes =
        (family == "multiple")
            ? std::array<std::pair<int64_t, int64_t>, 3>{{{4, 20}, {7, 25}, {3, 18}}}
            : std::array<std::pair<int64_t, int64_t>, 3>{{{3, 6}, {7, 3}, {2, 4}}};
    std::vector<json> records;
    for (size_t i = 0; i < 3; ++i) {
        std::array<std::pair<std::pair<size_t, size_t>, int64_t>, 2> subs = {{
            {positions[0], probes[i].first},
            {positions[1], probes[i].second},
        }};
        if (subs[0].first < subs[1].first) std::swap(subs[0], subs[1]);
        std::string q = prompt;
        for (const auto &[loc, n] : subs) {
            q = q.substr(0, loc.first) + std::to_string(n) + q.substr(loc.second);
        }
        auto [uid, data] = teacher.guard_call(
            folder, "amount-" + std::to_string(i),
            "Solve this arithmetic problem exactly. Pay attention to the boundary and requested "
            "output. Return just the integer.",
            q, obj_schema(json{{"answer", json{{"type", "integer"}}}}));
        records.push_back(json{
            {"uid", uid},
            {"pair", json::array({probes[i].first, probes[i].second})},
            {"question", q},
            {"value", data.at("answer")},
        });
    }
    return records;
}

std::pair<json, json> nominate_discrete(const fs::path &folder, const TeacherBridge &teacher,
                                        const std::string &prompt, int64_t y,
                                        const std::vector<std::pair<size_t, size_t>> &operands,
                                        const json &plan, const std::string &uid) {
    std::string family = plan.at("task").get<std::string>();
    std::string req0 = plan.at("first").get<std::string>();
    std::string req1 = plan.at("second").get<std::string>();
    std::string op0 = prompt.substr(operands[0].first, operands[0].second - operands[0].first);
    std::string op1 = prompt.substr(operands[1].first, operands[1].second - operands[1].first);

    std::vector<std::string> sorted_req = {req0, req1};
    std::vector<std::string> sorted_ops = {op0, op1};
    std::sort(sorted_req.begin(), sorted_req.end());
    std::sort(sorted_ops.begin(), sorted_ops.end());
    if (sorted_req != sorted_ops) {
        throw ValueError("Teacher did not identify both source quantities.");
    }
    int64_t pa = std::stoll(req0), pb = std::stoll(req1);
    std::array<std::pair<size_t, size_t>, 2> ordered =
        (req0 == op0) ? std::array<std::pair<size_t, size_t>, 2>{operands[0], operands[1]}
                      : std::array<std::pair<size_t, size_t>, 2>{operands[1], operands[0]};

    if (family_outcomes(family, pa, pb).at(family) != y) {
        throw ValueError("Teacher answer disagrees with the proposed operation.");
    }
    std::vector<json> checks;
    checks.push_back(json{{"question", prompt},
                          {"pair", json::array({pa, pb})},
                          {"value", y},
                          {"uid", uid}});
    auto extra_checks = checked_inputs(folder, teacher, prompt, family, ordered);
    checks.insert(checks.end(), extra_checks.begin(), extra_checks.end());

    std::optional<std::set<std::string>> fits;
    for (auto &trial : checks) {
        int64_t ta = trial["pair"][0].get<int64_t>();
        int64_t tb = trial["pair"][1].get<int64_t>();
        int64_t tv = trial["value"].get<int64_t>();
        auto vals = family_outcomes(family, ta, tb);
        trial["predictions"] = vals;
        std::set<std::string> surv;
        for (const auto &[name, v] : vals) {
            if (v == tv) surv.insert(name);
        }
        if (!fits) {
            fits = std::move(surv);
        } else {
            std::set<std::string> inter;
            for (const auto &s : *fits) {
                if (surv.count(s)) inter.insert(s);
            }
            fits = std::move(inter);
        }
    }
    if (!fits || *fits != std::set<std::string>{family}) {
        throw ValueError("Changed inputs did not uniquely identify the operation.");
    }

    auto terms = collect_words(folder, teacher, family, prompt);
    std::vector<std::string> conns, pos_ws;
    if (family == "power_digit") {
        conns = power_connectors(folder, teacher);
        pos_ws = position_words(folder, teacher);
    }
    json vocab = compile_terms(family, terms, conns, pos_ws);
    json program = pack_vocab(family, vocab);
    if (unpack_vocab(family, program) != vocab) {
        throw ValueError("The reader did not recover every source port in order.");
    }
    for (const auto &m : checks) {
        auto bound = bind_discrete(family, vocab, m.at("question").get<std::string>());
        if (!bound || bound->first != m["pair"][0].get<int64_t>() ||
            bound->second != m["pair"][1].get<int64_t>()) {
            throw ValueError("The reader did not recover every source port in order.");
        }
    }

    std::vector<std::string> negatives = {"Do not " + prompt, prompt + " Also explain.",
                                          prompt + " Include 42."};
    if (family == "multiple") {
        for (const char *cap : {"at most", "less than or equal to", "not exceeding", "above",
                                "over", "more than", "greater than", "at least", "up to", "less",
                                "near", "after"}) {
            negatives.push_back(std::string("What is the largest multiple of 4 ") + cap + " 20?");
        }
        for (const char *target : {"smallest", "minimum", "second largest", "least", "nearest"}) {
            negatives.push_back(std::string("What is the ") + target + " multiple of 4 below 20?");
        }
    } else {
        for (const char *target : {"digit", "tens digit", "second digit", "leading digit",
                                   "first digit", "number", "last two digits"}) {
            negatives.push_back(std::string("Find the ") + target + " of 3^6.");
        }
    }
    for (const auto &q : negatives) {
        if (bind_discrete(family, vocab, q).has_value()) {
            throw ValueError("A non-equivalent instruction was accepted.");
        }
    }
    json proof = {
        {"source_and_probes", checks},
        {"adverse", negatives},
        {"terms", vocab},
        {"selected_program", program},
        {"teacher", teacher.configuration()},
    };
    return {program, proof};
}

std::optional<json> qualify_discrete(const json &item, const StoreHandle &store,
                                     const TeacherBridge &teacher, const std::string &guess) {
    std::string q = item.value("prompt", "");
    if (item.value("image_present", false) || item.value("teacher_finish", "") != "eos" ||
        !item.contains("teacher_id") || !item["teacher_id"].is_string() ||
        item["teacher_id"].get<std::string>().empty() || !plausibility(q)) {
        return std::nullopt;
    }
    std::string ans = item.value("teacher_answer", "");
    static const std::regex kFinalInt(R"((?:^|\s)(?:\*\*)?(0|[1-9][0-9]{0,8})(?:\*\*)?\.?\s*$)");
    std::smatch m;
    if (!std::regex_search(ans, m, kFinalInt)) return std::nullopt;
    int64_t y = std::stoll(m[1].str());

    auto operands = find_number_spans(q);
    if (operands.size() != 2) return std::nullopt;
    int64_t a = std::stoll(q.substr(operands[0].first, operands[0].second - operands[0].first));
    int64_t b = std::stoll(q.substr(operands[1].first, operands[1].second - operands[1].first));

    std::set<std::string> possible;
    for (const auto &[fam, code] : programs()) {
        if (store.lookup_execution(relation_key(fam))) continue;
        for (const auto &[x, z] : std::array<std::pair<int64_t, int64_t>, 2>{{{a, b}, {b, a}}}) {
            try {
                if (evaluate_code(fam, code, x, z) == y) possible.insert(fam);
            } catch (const ValueError &) {
            }
        }
    }
    if (possible.empty()) return std::nullopt;

    json config = teacher.configuration();
    if (item.contains("teacher_adapter") && item["teacher_adapter"].is_string() &&
        item["teacher_adapter"].get<std::string>() != config.value("adapter", "")) {
        return std::nullopt;
    }
    if (item.contains("teacher_identity") && !item["teacher_identity"].is_null() &&
        item["teacher_identity"] != config) {
        return std::nullopt;
    }

    fs::path parent_dir = store.path() / VERSION / contract_id_of(config);
    fs::path folder = parent_dir / sha256_hex(q);
    std::error_code ec;
    fs::create_directories(folder, ec);
    FileLock lock(parent_dir / "learner.lock", true);

    json program, proof;
    std::string family;
    try {
        auto [uid, plan] = identify_family(folder, teacher, q);
        family = plan.at("task").get<std::string>();
        if (!possible.count(family) || store.lookup_execution(relation_key(family))) {
            return std::nullopt;
        }
        auto res = nominate_discrete(folder, teacher, q, y, operands, plan, uid);
        program = std::move(res.first);
        proof = std::move(res.second);
    } catch (const ValueError &exc) {
        return json{{"decision", "withheld"},
                    {"rules", json::array()},
                    {"proposed_domain", guess},
                    {"reason", exc.what()}};
    } catch (const json::out_of_range &exc) {
        return json{{"decision", "withheld"},
                    {"rules", json::array()},
                    {"proposed_domain", guess},
                    {"reason", exc.what()}};
    }

    proof["teacher_request_id"] = item.at("teacher_id");
    proof["teacher_answer_sha256"] = sha256_hex(ans);
    atomic_save_json(folder / "qualification.json", proof);
    json evidence = {
        {"teacher_request_id", proof["teacher_request_id"]},
        {"teacher_answer_sha256", proof["teacher_answer_sha256"]},
        {"proof", contract_id_of(proof)},
        {"source", VERSION},
        {"source_path", fs::relative(folder, store.path()).generic_string()},
    };
    json key = relation_key(family);
    store.admit(key, program, evidence);
    return json{
        {"decision", "admitted"},
        {"rules", json::array()},
        {"proposed_domain", guess},
        {"contract_id", contract_id_of(key)},
        {"reason",
         "Verified ordered integer inputs and a single formula against changed quantities and "
         "opposing instructions."},
    };
}

} // namespace discrete

/* ============================================================================
 * 2. Scalar Relations (moc_scalar_relation.py + moc_teacher_graph.py)
 * ============================================================================ */

namespace scalar {

constexpr const char *EXPR_SCHEMA = "anpm.expression-dag.v1";

json contract_key() {
    return json{{"domain", "basic_math"},
                {"operation", "euclidean_self_dot"},
                {"policy", "scalar-relation-v1"}};
}

json pack_expression(const std::string &expr) {
    if (expr == "n") {
        return json{{"schema", EXPR_SCHEMA},
                    {"nodes", json::array({{{"op", "base"}, {"inputs", json::array()}}})},
                    {"output", 0}};
    }
    std::string op;
    if (expr == "n+n") op = "add";
    else if (expr == "n*n") op = "multiply";
    else if (expr == "n-n") op = "subtract";
    else throw ValueError("Unknown scalar expression: " + expr);
    return json{
        {"schema", EXPR_SCHEMA},
        {"nodes", json::array({{{"op", "base"}, {"inputs", json::array()}},
                               {{"op", op}, {"inputs", json::array({0, 0})}}})},
        {"output", 1},
    };
}

/* Exact port of moc_teacher_graph.execute */
std::pair<std::string, json> execute_dag(const json &graph, const json &bindings) {
    if (!graph.is_object() || graph.value("schema", "") != EXPR_SCHEMA ||
        !graph.contains("nodes") || !graph["nodes"].is_array()) {
        throw ValueError("Unsupported or incomplete numerical graph");
    }
    const auto &nodes = graph["nodes"];
    if (nodes.empty() || nodes.size() > 32 || !is_json_strict_int(graph.at("output")) ||
        graph["output"].get<size_t>() != nodes.size() - 1) {
        throw ValueError("Unsupported or incomplete numerical graph");
    }
    std::vector<Frac> values;
    std::vector<std::string> expressions;
    json stages = json::array();

    for (size_t i = 0; i < nodes.size(); ++i) {
        const auto &node = nodes[i];
        std::string op = node.at("op").get<std::string>();
        const auto &refs = node.at("inputs");
        if (!refs.is_array()) throw ValueError("Invalid operand edge");

        Frac val;
        std::string expr;
        if (op == "add" || op == "subtract" || op == "multiply" || op == "divide") {
            if (refs.size() != 2 || !is_json_strict_int(refs[0]) || !is_json_strict_int(refs[1])) {
                throw ValueError("Invalid operand edge");
            }
            size_t a = refs[0].get<size_t>();
            size_t b = refs[1].get<size_t>();
            if (a >= i || b >= i) throw ValueError("Invalid operand edge");
            std::string sign;
            if (op == "add") {
                val = values[a] + values[b];
                sign = "+";
            } else if (op == "subtract") {
                val = values[a] - values[b];
                sign = "\xe2\x88\x92"; // U+2212 −
            } else if (op == "multiply") {
                val = values[a] * values[b];
                sign = "\xc3\x97"; // U+00D7 ×
            } else {
                val = values[a] / values[b];
                sign = "/";
            }
            expr = "(" + expressions[a] + " " + sign + " " + expressions[b] + ")";
        } else if (refs.empty() &&
                   (op == "base" || op == "rate" ||
                    (op == "constant" && (node.value("value", "") == "1" ||
                                          node.value("value", "") == "100")))) {
            std::string raw =
                (op == "constant") ? node.at("value").get<std::string>() : bindings.at(op).get<std::string>();
            val = parse_frac(raw);
            expr = display_frac(val);
        } else {
            throw ValueError("Unsupported arithmetic node");
        }
        json in_vals = json::array();
        for (const auto &r : refs) in_vals.push_back(display_frac(values[r.get<size_t>()]));
        stages.push_back(json{
            {"name", "node_" + std::to_string(i) + "_" + op},
            {"label", "Evaluate the teacher's scalar graph"},
            {"status", "ok"},
            {"details",
             {{"node", i},
              {"operation", op},
              {"operand_nodes", refs},
              {"input_value", in_vals},
              {"output_value", display_frac(val)},
              {"source", "compiled Inkling equation"}}},
        });
        values.push_back(val);
        expressions.push_back(std::move(expr));
    }

    std::string amount = display_frac(values.back());
    std::string unit = bindings.value("unit", "");
    std::string answer =
        amount + (unit.empty() ? "" : (" " + unit)) + ". " + expressions.back() + " = " + amount + ".";
    return {answer, stages};
}

std::string normalize_notation(std::string_view text) {
    static const std::regex kVec(R"(\\(?:mathbf|vec)\{([a-zA-Z])\})");
    std::string s = std::regex_replace(std::string(text), kVec, "$1");
    s = replace_all(std::move(s), R"(\|)", "\xe2\x80\x96");
    s = replace_all(std::move(s), "||", "\xe2\x80\x96");
    s = replace_all(std::move(s), R"(\cdot)", "\xc2\xb7");
    s = replace_all(std::move(s), "$", "");
    return trim_ws(s);
}

std::optional<std::pair<std::string, Frac>> bind_scalar(std::string_view prompt) {
    if (prompt.empty() || prompt.size() > 420) return std::nullopt;
    std::string source = normalize_notation(prompt);

    const std::string NUM = R"((?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?)";
    const std::string SYM = R"([A-Za-z])";
    const std::string SEP = R"((?:\s*[,;.]\s*|\s+then\s+))";
    const std::string DOT = R"((?:\xc2\xb7|\xe2\x8b\x85))";
    const std::string NORM = R"(\xe2\x80\x96)";

    const std::string TASK =
        R"((?:then\s+)?(?:find|calculate|compute|what\s+is|evaluate)\s+)"
        R"((?:()" + SYM + R"()\s*(?:)" + DOT + R"(\s*()" + SYM + R"()|\s+dot\s+()" + SYM +
        R"()|\s+dotted\s+with\s+itself)|the\s+dot\s+product\s+of\s+()" + SYM +
        R"()\s+(?:with\s+itself|and\s+()" + SYM + R"()))\s*[.?]?)";

    std::array<std::string, 3> sources = {
        R"((?:if\s+|given\s+)?)" + NORM + R"(\s*()" + SYM + R"()\s*)" + NORM + R"(\s*=\s*()" + NUM +
            R"())",
        R"((?:a\s+)?(?:real\s+)?vector\s+()" + SYM +
            R"()\s+has\s+(?:an?\s+)?(?:euclidean\s+)?(?:length|norm|magnitude)(?:\s+of)?\s+()" +
            NUM + R"())",
        R"((?:the\s+)?(?:euclidean\s+)?(?:norm|length|magnitude)\s+of\s+(?:vector\s+)?()" + SYM +
            R"()\s+is\s+()" + NUM + R"())",
    };

    for (const auto &src : sources) {
        std::regex re("^" + src + SEP + TASK + "$", std::regex::icase);
        std::smatch m;
        if (std::regex_match(source, m, re)) {
            // Group 1 = var, Group 2 = n, Groups 3..7 = a, b, c, left, right
            std::string var = m[1].str();
            std::string num_s = m[2].str();
            std::set<std::string> names = {var};
            for (size_t gi = 3; gi <= 7; ++gi) {
                if (m[gi].matched && !m[gi].str().empty()) names.insert(m[gi].str());
            }
            if (names.size() == 1) {
                return std::make_pair(var, parse_frac(num_s));
            }
        }
    }
    return std::nullopt;
}

Frac self_dot(const Frac &norm) { return norm * norm; }

bool source_claim(std::string_view text, const Frac &expected,
                  const std::optional<Frac> &given_norm = std::nullopt,
                  const std::optional<std::string> &symbol = std::nullopt) {
    if (text.size() > 8000) return false;
    static const std::regex kHedge(
        R"(\b(?:maybe|approximately|not enough|could be|instead|either)\b)", std::regex::icase);
    if (std::regex_search(text.begin(), text.end(), kHedge)) return false;

    std::string cleaned = replace_all(normalize_notation(text), "**", "");
    static const std::regex kBoxed(R"(\\boxed\{((?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?)\})");
    cleaned = std::regex_replace(cleaned, kBoxed, "$1");
    static const std::regex kLatexDelim(R"(\\[\[\]()])");
    cleaned = std::regex_replace(cleaned, kLatexDelim, "");

    if (given_norm && symbol) {
        std::string esc_name = discrete::regex_escape(*symbol);
        std::string self_prod = esc_name + R"(\s*(?:\xc2\xb7|\xe2\x8b\x85)\s*)" + esc_name;
        std::string sq_root = R"((?:sqrt|\xe2\x88\x9a)\s*\(\s*)" + self_prod + R"(\s*\))";
        std::string named_norm = R"(\xe2\x80\x96\s*)" + esc_name + R"(\s*\xe2\x80\x96)";
        std::regex assign_re("(?:" + named_norm + "|" + sq_root +
                             R"()\s*=\s*((?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?))");
        std::string rebuilt;
        size_t last = 0;
        for (auto it = std::sregex_iterator(cleaned.begin(), cleaned.end(), assign_re);
             it != std::sregex_iterator(); ++it) {
            size_t pos = static_cast<size_t>(it->position(0));
            size_t len = static_cast<size_t>(it->length(0));
            size_t after = pos + len;
            bool blocked = (after < cleaned.size()) &&
                           (is_ascii_digit(cleaned[after]) || cleaned[after] == '+' ||
                            cleaned[after] == '*' || cleaned[after] == '/' ||
                            cleaned[after] == '^');
            rebuilt.append(cleaned.substr(last, pos - last));
            if (!blocked && parse_frac((*it)[1].str()) == *given_norm) {
                rebuilt.append(" GIVEN_NORM ");
            } else {
                rebuilt.append((*it)[0].str());
            }
            last = after;
        }
        rebuilt.append(cleaned.substr(last));
        cleaned = std::move(rebuilt);
    }

    static const std::regex kClaim(
        R"((?:=|\b(?:answer|result|value)(?:\s+is)?)\s*([-+]?[0-9]{1,18}(?:\.[0-9]{1,12})?))",
        std::regex::icase);
    std::vector<Frac> claims;
    for (auto it = std::sregex_iterator(cleaned.begin(), cleaned.end(), kClaim);
         it != std::sregex_iterator(); ++it) {
        size_t after = static_cast<size_t>(it->position(0) + it->length(0));
        std::string_view tail(cleaned.data() + after, cleaned.size() - after);
        // Condition 1: (?=\s*(?:[.,!;]?(?:\s|$)|$))
        bool cond1 = false;
        if (tail.empty() || is_ascii_space(tail[0])) {
            cond1 = true;
        } else if ((tail[0] == '.' || tail[0] == ',' || tail[0] == '!' || tail[0] == ';') &&
                   (tail.size() == 1 || is_ascii_space(tail[1]))) {
            cond1 = true;
        }
        if (!cond1) continue;
        // Condition 2: (?!\s*[\d+*^=/−-])
        size_t p = 0;
        while (p < tail.size() && is_ascii_space(tail[p])) ++p;
        bool bad_next = false;
        if (p < tail.size()) {
            char c = tail[p];
            if (is_ascii_digit(c) || c == '+' || c == '*' || c == '^' || c == '=' || c == '/' ||
                c == '-') {
                bad_next = true;
            } else if (p + 3 <= tail.size() && tail.substr(p, 3) == "\xe2\x88\x92") {
                bad_next = true;
            }
        }
        if (bad_next) continue;
        claims.push_back(parse_frac((*it)[1].str()));
    }

    static const std::regex kEnd(
        R"((?:=|:\s*|\bis\s+|^)\s*([-+]?[0-9]{1,18}(?:\.[0-9]{1,12})?)\s*[.!]?\s*$)",
        std::regex::icase);
    std::smatch em;
    if (!std::regex_search(cleaned, em, kEnd) || parse_frac(em[1].str()) != expected) {
        return false;
    }
    for (const auto &v : claims) {
        if (v != expected) return false;
    }
    return true;
}

bool independent_receipt(const json &receipt, const json &source,
                         const std::vector<json> &previous) {
    if (!receipt.is_object() || !receipt.contains("id") || !receipt["id"].is_string() ||
        receipt["id"].get<std::string>().empty()) {
        return false;
    }
    std::string rid = receipt["id"].get<std::string>();
    if (rid == source.at("teacher_id").get<std::string>()) return false;
    for (const auto &w : previous) {
        if (w.value("id", "") == rid) return false;
    }
    if (receipt.value("finish_reason", "") != "eos" || !TeacherBridge::valid_meter(receipt)) {
        return false;
    }
    if (receipt.value("teacher_adapter", "") != source.value("teacher_adapter", "native")) {
        return false;
    }
    if (source.contains("teacher_identity") && !source["teacher_identity"].is_null()) {
        if (!receipt.contains("teacher_identity") ||
            receipt["teacher_identity"] != source["teacher_identity"]) {
            return false;
        }
    }
    return true;
}

std::optional<json> teach_scalar(const json &item, const StoreHandle &store,
                                 const TeacherBridge &teacher, const std::string &guess) {
    std::string prompt = item.value("prompt", "");
    auto frame = bind_scalar(prompt);
    if (!frame || item.value("image_present", false) ||
        (guess != "basic_math" && guess != "integer_expression")) {
        return std::nullopt;
    }
    const auto &[symbol, norm] = *frame;
    std::string ans = item.value("teacher_answer", "");
    if (!source_claim(ans, self_dot(norm), norm, symbol)) {
        return json{{"rules", json::array()},
                    {"proposed_domain", guess},
                    {"decision", "withheld"},
                    {"reason", "Source answer lacked a consistent verified scalar result."}};
    }
    std::vector<std::string> choices = {"n", "n+n", "n*n", "n-n", "unknown"};
    std::string question =
        "Choose an expression giving the requested answer for ANY nonnegative value n of the "
        "given Euclidean norm. Reply with just one of " +
        join_words(choices, ", ") + ".\n" + prompt + "\nYour observed answer:\n" + ans;
    std::string expression = teacher.nominate(question, choices);
    if (expression != "n*n") {
        return json{{"rules", json::array()},
                    {"proposed_domain", guess},
                    {"decision", "withheld"},
                    {"reason", "The proposed expression fails the Euclidean norm identity."}};
    }
    json graph = pack_expression(expression);
    std::vector<json> witnesses;
    std::vector<int> changed_vals;
    for (int n : {3, 8, 5}) {
        if (Frac(n) != norm) {
            changed_vals.push_back(n);
            if (changed_vals.size() == 2) break;
        }
    }
    for (int changed : changed_vals) {
        std::string cp =
            "The Euclidean length of vector t is " + std::to_string(changed) + ". Find t \xc2\xb7 t.";
        Frac expected = self_dot(Frac(changed));
        auto cb = bind_scalar(cp);
        if (!cb || cb->first != "t" || cb->second != Frac(changed)) {
            throw ValueError("Changed scalar example did not bind.");
        }
        json receipt = teacher.worked_probe(cp, "number");
        bool ok = independent_receipt(receipt, item, witnesses) &&
                  source_claim(receipt.value("answer", ""), expected, Frac(changed),
                               std::string("t"));
        witnesses.push_back(receipt);
        if (!ok) {
            return json{{"rules", json::array()},
                        {"proposed_domain", guess},
                        {"decision", "withheld"},
                        {"quantity_probes", witnesses},
                        {"reason",
                         "Changed input disagreed with the coordinate witness or lacked complete "
                         "teacher evidence."}};
        }
    }
    json evidence = {
        {"teacher_request_id", item.at("teacher_id")},
        {"teacher_answer_sha256", sha256_hex(ans)},
        {"teacher_equation", expression},
        {"proof", "Real Euclidean norm identity; variables on both sides of the dot coincide."},
        {"teacher_adapter", item.contains("teacher_adapter") ? item["teacher_adapter"] : json(nullptr)},
        {"review_id", item.at("id")},
        {"witnesses", witnesses},
    };
    json contract = contract_key();
    auto prior = store.lookup_execution(contract);
    json prog = json::array();
    for (const auto &n : graph["nodes"]) prog.push_back(n["op"]);
    store.admit(contract, prog, evidence, &graph);
    return json{
        {"rules", json::array()},
        {"proposed_domain", guess},
        {"decision", prior ? "verified" : "admitted"},
        {"contract_id", contract_id_of(contract)},
        {"quantity_probes", witnesses},
        {"reason",
         "The teacher's scalar graph passed source, symbol, norm, and changed-input checks."},
    };
}

} // namespace scalar
} // namespace anpm::rel

/* ============================================================================
 * C ABI Exports: Discrete & Scalar Relations and Teachers
 * ============================================================================ */

extern "C" {

int anpm_discrete_relation_serve(const char *store_path, const char *prompt, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !prompt || !json_out) {
        set_error("Invalid arguments to anpm_discrete_relation_serve");
        return -1;
    }
    try {
        if (!discrete::plausibility(prompt)) return 0;

        struct Reading {
            std::string family;
            json prog;
            std::pair<int64_t, int64_t> pair;
            int64_t result;
        };
        std::vector<Reading> readings;

        auto eval_one = [&](const std::string &family, const json &prog) {
            json vocab = discrete::unpack_vocab(family, prog);
            auto pair = discrete::bind_discrete(family, vocab, prompt);
            if (pair) {
                int64_t res = discrete::evaluate_code(
                    family, hex_to_bytes(prog.at(1).get<std::string>()), pair->first, pair->second);
                readings.push_back({family, prog, *pair, res});
            }
        };

        if (store_path[0] == '{') {
            json spec = json::parse(store_path);
            if (spec.contains("family") && spec.contains("vocab")) {
                std::string fam = spec["family"].get<std::string>();
                eval_one(fam, discrete::pack_vocab(fam, spec["vocab"]));
            } else if (spec.contains("family") && spec.contains("program")) {
                eval_one(spec["family"].get<std::string>(), spec["program"]);
            }
        } else {
            StoreHandle store(store_path);
            for (const auto &[family, _] : discrete::programs()) {
                auto rec = store.lookup_execution(discrete::relation_key(family));
                if (!rec) continue;
                try {
                    eval_one(family, rec->at("program"));
                } catch (const std::exception &) {
                    return 0;
                }
            }
        }

        if (readings.size() != 1) return 0;
        const auto &r = readings[0];
        const auto &pnames = discrete::ports().at(r.family);
        json roles = {{pnames[0], r.pair.first}, {pnames[1], r.pair.second}};
        std::string cid = contract_id_of(discrete::relation_key(r.family));
        json run = {
            {"route", "moc"},
            {"accepted", true},
            {"variant", "learned_integer_relation"},
            {"answer", std::to_string(r.result)},
            {"prompt_rows", 0},
            {"decode_rows", 0},
            {"program", json::array({r.prog[0], r.prog[1]})},
            {"bindings", roles},
            {"contract_id", cid},
            {"admission",
             {{"decision", "hit"},
              {"label", "Bind the complete integer question to the verified inputs"},
              {"status", "ok"},
              {"contract", discrete::relation_key(r.family)},
              {"receipt_contract_id", cid}}},
            {"stages",
             json::array({{{"name", "discrete_equation"},
                           {"label", "Evaluate the ordered integer operations"},
                           {"status", "ok"},
                           {"details",
                            {{"roles", roles},
                             {"postfix", r.prog[1]},
                             {"output", r.result},
                             {"graph_contract_id", cid}}}}})},
        };
        *json_out = dup_string(run.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_discrete_relation_teach(const char *store_path, const char *req_json,
                                 anpm_relations_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!req_json || !json_out) {
        set_error("Invalid arguments to anpm_discrete_relation_teach");
        return -1;
    }
    try {
        json req = json::parse(req_json);
        std::string action = req.value("action", "qualify");

        if (action == "compile_terms") {
            std::map<std::string, std::vector<std::string>> by_role;
            for (auto it = req.at("by_role").begin(); it != req.at("by_role").end(); ++it) {
                by_role[it.key()] = it.value().get<std::vector<std::string>>();
            }
            auto conns = req.value("connectors", std::vector<std::string>{});
            auto pos = req.value("positions", std::vector<std::string>{});
            json vocab = discrete::compile_terms(req.at("family").get<std::string>(), by_role,
                                                 conns, pos);
            *json_out = dup_string(vocab.dump());
            return 1;
        }
        if (action == "bind") {
            auto pair = discrete::bind_discrete(req.at("family").get<std::string>(),
                                                req.at("vocab"),
                                                req.at("prompt").get<std::string>());
            if (!pair) return 0;
            *json_out = dup_string(json::array({pair->first, pair->second}).dump());
            return 1;
        }
        if (action == "evaluate") {
            std::string fam = req.at("family").get<std::string>();
            Bytes code = req.contains("code_hex")
                             ? hex_to_bytes(req["code_hex"].get<std::string>())
                             : discrete::programs().at(fam);
            int64_t val = discrete::evaluate_code(fam, code, req.at("a").get<int64_t>(),
                                                  req.at("b").get<int64_t>());
            *json_out = dup_string(json{{"value", val}}.dump());
            return 1;
        }
        if (action == "pack") {
            *json_out = dup_string(
                discrete::pack_vocab(req.at("family").get<std::string>(), req.at("vocab")).dump());
            return 1;
        }
        if (action == "unpack") {
            *json_out = dup_string(
                discrete::unpack_vocab(req.at("family").get<std::string>(), req.at("program"))
                    .dump());
            return 1;
        }
        if (action == "outcomes") {
            auto m = discrete::family_outcomes(req.at("family").get<std::string>(),
                                               req.at("a").get<int64_t>(),
                                               req.at("b").get<int64_t>());
            *json_out = dup_string(json(m).dump());
            return 1;
        }

        if (!store_path || !*store_path) {
            set_error("store_path required for anpm_discrete_relation_teach");
            return -1;
        }
        json item = req.contains("item") ? req["item"] : req;
        std::string guess = req.value("guess", "prose");
        std::optional<json> tid;
        if (req.contains("teacher_identity") && req["teacher_identity"].is_object()) {
            tid = req["teacher_identity"];
        }
        StoreHandle store(store_path);
        TeacherBridge teacher(teacher_cb, ctx, tid);
        auto res = discrete::qualify_discrete(item, store, teacher, guess);
        if (!res) return 0;
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_scalar_relation_serve(const char *store_path, const char *prompt, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!prompt || !json_out) {
        set_error("Invalid arguments to anpm_scalar_relation_serve");
        return -1;
    }
    try {
        if (prompt[0] == '{') {
            json req = json::parse(prompt);
            std::string action = req.value("action", "");
            if (action == "bind") {
                auto frame = scalar::bind_scalar(req.at("prompt").get<std::string>());
                if (!frame) return 0;
                *json_out = dup_string(json{{"symbol", frame->first},
                                            {"norm", display_frac(frame->second)},
                                            {"numerator", i128_to_string(frame->second.num)},
                                            {"denominator", i128_to_string(frame->second.den)}}
                                           .dump());
                return 1;
            }
            if (action == "source_claim") {
                Frac expected = parse_frac(req.at("expected").is_string()
                                               ? req["expected"].get<std::string>()
                                               : req["expected"].dump());
                std::optional<Frac> gn;
                if (req.contains("given_norm") && !req["given_norm"].is_null()) {
                    gn = parse_frac(req["given_norm"].is_string()
                                        ? req["given_norm"].get<std::string>()
                                        : req["given_norm"].dump());
                }
                std::optional<std::string> sym;
                if (req.contains("symbol") && req["symbol"].is_string()) {
                    sym = req["symbol"].get<std::string>();
                }
                bool ok = scalar::source_claim(req.at("text").get<std::string>(), expected, gn, sym);
                *json_out = dup_string(json{{"ok", ok}}.dump());
                return ok ? 1 : 0;
            }
            set_error("Unknown scalar_relation action: " + action);
            return -1;
        }

        if (!store_path || !*store_path) {
            set_error("store_path required for anpm_scalar_relation_serve");
            return -1;
        }
        auto frame = scalar::bind_scalar(prompt);
        if (!frame) return 0;

        StoreHandle store(store_path);
        json contract = scalar::contract_key();
        auto record = store.lookup_execution(contract);
        if (!record || !record->value("numeric_qualified", false)) return 0;

        json graph = record->contains("graph") && (*record)["graph"].is_object()
                         ? (*record)["graph"]
                         : json::object();
        json canonical = scalar::pack_expression("n*n");
        if (graph.value("schema", std::string()) != canonical["schema"].get<std::string>() ||
            !graph.contains("output") || graph["output"] != canonical["output"] ||
            !graph.contains("nodes") || graph["nodes"] != canonical["nodes"]) {
            return 0;
        }

        json bindings = {
            {"base", display_frac(frame->second)},
            {"unit", ""},
            {"vector", frame->first},
        };
        std::string identity = contract_id_of(contract);
        auto [answer, node_stages] = scalar::execute_dag(graph, bindings);

        json stages = json::array();
        stages.push_back(json{{"name", "bind"},
                              {"label", "Bind the Euclidean norm and both vector operands"},
                              {"status", "ok"},
                              {"details", bindings}});
        for (const auto &st : node_stages) stages.push_back(st);
        stages.push_back(json{{"name", "finish"},
                              {"label", "Return the scalar product"},
                              {"status", "ok"},
                              {"details", {{"answer", answer}}}});

        json run = {
            {"variant", "euclidean_self_dot"},
            {"route", "moc"},
            {"accepted", true},
            {"answer", answer},
            {"bindings", bindings},
            {"program", record->at("program")},
            {"compiled_graph", graph},
            {"contract_id", identity},
            {"admission",
             {{"decision", "hit"},
              {"label", "Load the verified scalar relation"},
              {"status", "ok"},
              {"contract", contract},
              {"receipt_contract_id", identity}}},
            {"stages", stages},
        };
        *json_out = dup_string(run.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_scalar_relation_teach(const char *store_path, const char *req_json,
                               anpm_relations_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !req_json || !json_out) {
        set_error("Invalid arguments to anpm_scalar_relation_teach");
        return -1;
    }
    try {
        json req = json::parse(req_json);
        json item = req.contains("item") ? req["item"] : req;
        std::string guess = req.value("guess", "basic_math");
        std::optional<json> tid;
        if (req.contains("teacher_identity") && req["teacher_identity"].is_object()) {
            tid = req["teacher_identity"];
        }
        StoreHandle store(store_path);
        TeacherBridge teacher(teacher_cb, ctx, tid);
        auto res = scalar::teach_scalar(item, store, teacher, guess);
        if (!res) return 0;
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
