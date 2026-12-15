#pragma once
#include "semantic.hpp"
#include <algorithm>
#include <cctype>
#include <charconv>
#include <set>
#include <string>
namespace anpm::learning {
using J = nlohmann::json;
using std::string;
namespace sem = anpm::semantic;
// The dimension parser is independent of the learned language purpose.
// Bind only unambiguous unit-bearing, unsigned quantities. No implicit clock.
struct Quantity {
    size_t i;
    int64_t value;
    string unit;
    size_t end;
};
struct Measures {
    std::vector<Quantity> rates, times;
    bool invalid = false;
    std::vector<string> words;
    string unit;
    static int64_t positive(const string &t) {
        int64_t value = 0;
        auto [ptr, err] = std::from_chars(t.data(), t.data() + t.size(), value);
        return ptr == t.data() + t.size() && err == std::errc{} && value > 0 && value <= 10000
                   ? value
                   : 0;
    }
    static bool duration(const string &w) {
        return w == "hours" || w == "hour" || w == "hrs" || w == "hr" || w == "h";
    }
    static string distance(const string &w) {
        if (w == "miles" || w == "mile" || w == "mi")
            return "miles";
        if (w == "kilometers" || w == "kilometres" || w == "km")
            return "km";
        return {};
    }
    explicit Measures(const J &tokens) {
        for (const auto &t : tokens) {
            string s = t.at("text");
            for (char &c : s)
                c = std::tolower((unsigned char)c);
            words.push_back(s);
        }
        auto at = [&](size_t n) -> string { return n < words.size() ? words[n] : ""; };
        for (size_t i = 0; i < words.size(); ++i) {
            string word = at(i);
            if (word.find_first_of("0123456789") == string::npos)
                continue;
            auto val = positive(word);
            if (!val || (i && (at(i - 1) == "-" || at(i - 1) == "+" ||
                               at(i - 1) == "." && i >= 2 && positive(at(i - 2))))) {
                invalid = true;
                continue;
            }
            auto u = at(i + 1);
            string length;
            size_t end = i + 1;
            if (u == "mph")
                length = "miles";
            else if (u == "kph" || u == "kmh")
                length = "km";
            else if (!distance(u).empty() && (at(i + 2) == "/" || at(i + 2) == "per") &&
                     duration(at(i + 3))) {
                length = distance(u);
                end = i + 3;
            }
            if (!length.empty()) {
                if (!unit.empty() && unit != length)
                    invalid = true;
                unit = length;
                rates.push_back({i, val, length, end});
            } else if (duration(u))
                times.push_back({i, val, "hour", end});
            else
                invalid = true;
        }
    }
    bool pair() const { return !invalid && rates.size() == 2 && times.size() <= 1; }
    string changed(string p, const J &t, int a, int b, int c) const {
        std::map<size_t, int, std::greater<size_t>> edits = {
            {rates.at(0).i, a}, {rates.at(1).i, b}, {times.at(0).i, c}};
        for (auto [i, value] : edits) {
            size_t at = t[i]["begin"], end = t[i]["end"];
            p.replace(at, end - at, std::to_string(value));
        }
        return p;
    }
};
// Parallel rate clauses can require *two* independent qualifiers. Discover the
// alignment from matching syntax, never from a direction vocabulary. Only the
// teacher's intervention tests can give these words an arithmetic
// interpretation.
inline J parallel_context(const Measures &m, size_t a, size_t b) {
    if (!m.pair() || a < 3 || b <= m.rates[0].end + 2 || a >= m.rates[0].i || b >= m.rates[1].i ||
        m.rates[0].i - a > 3 || m.rates[0].i - a != m.rates[1].i - b)
        return nullptr;
    // Any residual condition after the second rate could change its duration.
    // Allow the proved clause boundary only. No intervening sentence or time shift.
    auto end = m.rates[1].end + 1;
    if (end >= m.words.size() || m.words[end] != "." ||
        std::count(m.words.begin() + end, m.words.end(), ".") != 1 ||
        m.words[a - 2] == m.words[b - 2])
        return nullptr;
    for (auto i : {a, b})
        if (m.words[i].empty() ||
            m.words[i].find_first_not_of("abcdefghijklmnopqrstuvwxyz") != string::npos)
            return nullptr;
    for (size_t k = 1; k <= m.rates[0].i - a; ++k) {
        if (k == 1 && m.words[a - 1] != m.words[b - 1])
            return nullptr;
        if (k < m.rates[0].i - a && m.words[a + k] != m.words[b + k])
            return nullptr;
    }
    // Bind the observed start condition separately. A delayed start, negation,
    // or additional condition requires new evidence even if the bearings match.
    auto part = [&](size_t l, size_t r) {
        return std::vector<string>(m.words.begin() + l, m.words.begin() + r);
    };
    return J{{"start", part(0, a - 2)},
             {"verb", m.words[a - 1]},
             {"connector", part(m.rates[0].end + 1, b - 2)},
             {"to_rate", part(a + 1, m.rates[0].i)}};
}
inline J root_key(const string &tag) {
    return {{"domain", "derived_quantity"}, {"operation", tag}, {"policy", "dimension-proof-v2"}};
}
inline J scale_key() {
    return {{"domain", "unit_arithmetic"},
            {"operation", "scale_rate_by_duration"},
            {"policy", "dimension-proof-v2"}};
}
inline J scale_code() {
    return J::array({"000122"});
}
inline string key_id(const J &key) {
    char s[65];
    if (anpm_contract_id(key.dump().c_str(), s) != 1)
        throw std::runtime_error(anpm_store_last_error());
    return s;
}
inline string tag_for(const string &code, const string &cue, const string &head, const string &unit,
                      const J &paired = nullptr) {
    J fields = {{"code", code}, {"cue", cue}, {"head", head}, {"unit", unit}};
    if (!paired.is_null())
        fields["paired"] = paired;
    auto id = key_id(fields);
    for (auto &c : id)
        c = std::toupper((unsigned char)c);
    return "FN_" + id.substr(0, 24);
}
inline int64_t fold(const string &code, int64_t a, int64_t b) {
    if (code == "000120")
        return a + b;
    if (code == "000123")
        return std::abs(a - b);
    throw sem::Failure{"invalid_dependency", "Unverified binary operation."};
}
bool execute_learned(const sem::StoreHandle &store, const J &model, const string &prompt,
                     const J &prev, J &trace, const J &opts);
} // namespace anpm::learning
