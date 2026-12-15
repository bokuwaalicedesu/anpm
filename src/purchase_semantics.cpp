#include "purchase_internal.hpp"

#include <algorithm>
#include <cctype>
#include <cstdio>
#include <deque>
#include <future>
#include <list>
#include <mutex>
#include <regex>
#include <sys/stat.h>

namespace anpm::purchase_detail {

namespace {

const std::map<std::string, std::string> &relation_categories() {
    static const std::map<std::string, std::string> kCat = {
        {"ACTOR", "a buyer, seller or organization that can make a purchase"},
        {"ACQUIRE", "a verb or expression for actually buying, paying or spending"},
        {"PRICE", "the monetary price of merchandise or the verb for what it costs"},
        {"TOTAL", "the combined amount of all purchased goods or an explicit marker of this sum"},
        {"UNIT", "a single member of a line of goods or its per-individual pricing basis"},
        {"GOAL", "the beginning or verb of a customer request or price question"},
        {"DOCUMENT", "a record, list or transaction covering the purchase"},
        {"JOIN", "connective or verb for combining or including purchased items"},
        {"IDENTITY", "goods completely alike or explicitly priced the same"},
        {"CHANGE", "a price change, qualifier, extra charge, deduction, exclusion or unknown term"},
    };
    return kCat;
}

const std::vector<std::pair<std::string, std::string>> &relation_categories_ordered() {
    static const std::vector<std::pair<std::string, std::string>> kOrdered = {
        {"ACTOR", "a buyer, seller or organization that can make a purchase"},
        {"ACQUIRE", "a verb or expression for actually buying, paying or spending"},
        {"PRICE", "the monetary price of merchandise or the verb for what it costs"},
        {"TOTAL", "the combined amount of all purchased goods or an explicit marker of this sum"},
        {"UNIT", "a single member of a line of goods or its per-individual pricing basis"},
        {"GOAL", "the beginning or verb of a customer request or price question"},
        {"DOCUMENT", "a record, list or transaction covering the purchase"},
        {"JOIN", "connective or verb for combining or including purchased items"},
        {"IDENTITY", "goods completely alike or explicitly priced the same"},
        {"CHANGE", "a price change, qualifier, extra charge, deduction, exclusion or unknown term"},
    };
    return kOrdered;
}

const std::vector<std::pair<std::string, std::string>> &relation_consequences_ordered() {
    static const std::vector<std::pair<std::string, std::string>> kCons = {
        {"UNIT", "Allocate per individual"},
        {"ACTOR", "Name the purchaser or merchant"},
        {"ACQUIRE", "Describe purchase or payment"},
        {"DOCUMENT", "Refer to the transaction or its record"},
        {"GOAL", "Request an answer"},
        {"PRICE", "Identify price or cost"},
        {"CHANGE", "Needs another amount or condition"},
        {"TOTAL", "Combine all goods in the amount"},
        {"JOIN", "Link together goods or facts"},
        {"IDENTITY", "Establish identical goods"},
        {"OTHER", "Something else or uncertain"},
    };
    return kCons;
}

const std::unordered_set<std::string> &actor_banned_words() {
    static const std::unordered_set<std::string> kBanned = {
        // POLARITY
        "not", "no", "nor", "neither", "never", "without", "cannot", "whether",
        "if", "unless", "except", "but", "only", "instead", "otherwise", "until",
        "provided", "despite",
        // UNIVERSAL
        "every", "each", "all",
        // MODALS
        "can", "could", "may", "might", "must", "would", "shall", "should", "will"};
    return kBanned;
}

const std::unordered_set<std::string> &single_actor_excluded() {
    static const std::unordered_set<std::string> kExcl = {
        "nobody", "everybody", "everyone", "nothing", "someone", "neither",
        "both", "none", "anybody", "anyone", "only", "unless"};
    return kExcl;
}

bool is_word_cp_local(char32_t c) {
    return is_unicode_alnum_cp(c) || c == '_';
}

bool match_ci_u32(const std::u32string &u, size_t pos, const char *lit) {
    size_t i = 0;
    while (lit[i] != '\0') {
        if (pos + i >= u.size()) return false;
        char32_t a = u[pos + i];
        if (a >= 'A' && a <= 'Z') a += 32;
        if (a != static_cast<char32_t>(static_cast<unsigned char>(lit[i]))) return false;
        ++i;
    }
    return true;
}

} // namespace

/* ============================================================================
 * moc_purchase_semantics.py — PurchaseVocabulary & propose
 * ============================================================================ */

PurchaseVocabulary::PurchaseVocabulary(const json &model) {
    if (!model.contains("semantics") || !model["semantics"].is_object())
        throw std::invalid_argument("Invalid purchase semantics");
    const json &signed_sem = model["semantics"];
    if (!signed_sem.contains("evidence") || !signed_sem["evidence"].is_string() ||
        !signed_sem.contains("context_evidence") || !signed_sem["context_evidence"].is_string() ||
        !signed_sem.contains("version") || !signed_sem["version"].is_string() ||
        !signed_sem.contains("lexicon") || !signed_sem["lexicon"].is_array()) {
        throw std::invalid_argument("Invalid purchase semantics");
    }
    proofs = {signed_sem["evidence"].get<std::string>(),
              signed_sem["context_evidence"].get<std::string>()};
    if (signed_sem.contains("slot_evidence")) {
        if (!signed_sem["slot_evidence"].is_string())
            throw std::invalid_argument("Invalid purchase semantics");
        proofs.push_back(signed_sem["slot_evidence"].get<std::string>());
    }
    if (signed_sem["version"].get<std::string>() != kRelationTeacherVersion ||
        signed_sem["lexicon"].size() > 512) {
        throw std::invalid_argument("Invalid purchase semantics");
    }
    for (const auto &p : proofs) {
        if (!is_hex64(p)) throw std::invalid_argument("Invalid purchase semantics");
    }
    if (model.contains("actors_nouns") && model["actors_nouns"].is_array()) {
        for (const auto &a : model["actors_nouns"]) {
            if (a.is_string()) actors.insert(a.get<std::string>());
        }
    }
    static const std::regex kLexRe(R"(^[a-z]+(?:[ -][a-z]+){0,3}$)");
    static const std::regex kSlotRe(R"(^[a-z]+(?: [a-z]+){0,3}$)");
    for (const auto &entry : signed_sem["lexicon"]) {
        if (!entry.is_array() || entry.size() != 2 || !entry[0].is_string() || !entry[1].is_string())
            throw std::invalid_argument("Invalid teacher term");
        std::string text = entry[0].get<std::string>();
        std::string tag = entry[1].get<std::string>();
        if (!relation_categories().count(tag) || !std::regex_match(text, kLexRe))
            throw std::invalid_argument("Invalid teacher term");
        std::vector<std::string> seq;
        for (const auto &w : split_ws(text)) seq.push_back(lf_lemma(w));
        if (tag == "ACTOR") actors.insert(text);
        if (tag == "GOAL" && !seq.empty()) openers.insert(seq[0]);
        terms[seq].insert(tag);
    }
    if (signed_sem.contains("slots")) {
        if (!signed_sem["slots"].is_array() || signed_sem["slots"].size() > 128)
            throw std::invalid_argument("Invalid purchase predicates");
        static const std::unordered_set<std::string> kValidSlotTags = {
            "ACTOR", "PLACE", "PRICE", "COMMAND", "TOTAL", "UNIT"};
        bool nom_scope = model.value("nominal_total_scope", false);
        for (const auto &entry : signed_sem["slots"]) {
            if (!entry.is_array() || entry.size() != 2 || !entry[0].is_string() ||
                !entry[1].is_string())
                throw std::invalid_argument("Invalid purchase predicate");
            std::string term = entry[0].get<std::string>();
            std::string tag = entry[1].get<std::string>();
            if (!kValidSlotTags.count(tag))
                throw std::invalid_argument("Invalid purchase predicate type");
            if (!std::regex_match(term, kSlotRe))
                throw std::invalid_argument("Invalid purchase predicate");
            auto raw_words = split_ws(term);
            std::vector<std::string> words;
            bool all_func = true;
            for (const auto &t : raw_words) {
                words.push_back(lf_lemma(t));
                if (!lf_function().count(t)) all_func = false;
            }
            if (tag == "ACTOR") {
                actors.insert(term);
            } else if (tag == "PLACE") {
                places.insert(term);
            } else if (tag == "UNIT") {
                unit_suffixes.insert(words);
            } else if (!all_func) {
                slots[words] = tag;
                if (nom_scope && tag == "TOTAL" && words.size() >= 4 && words[0] == "for" &&
                    fc_articles().count(raw_words[1])) {
                    // Note: Python checks `words[1] in ARTICLES` where words is lemmatized!
                    // Wait: lf_lemma("the") == "the" (in ARTICLES), lf_lemma("a") == "@indef" (NOT in ARTICLES)!
                    // Let's match Python line 79 EXACTLY: `words[1] in ARTICLES`!
                    if (fc_articles().count(words[1])) {
                        nominal_totals.insert(
                            std::vector<std::string>(raw_words.begin() + 1, raw_words.end()));
                    }
                }
                if (tag == "COMMAND" && !words.empty()) openers.insert(words[0]);
            }
        }
    }
    const auto &sentences = model.at("sentences");
    for (const auto &row : sentences) {
        auto seq = row[2].get<std::vector<std::string>>();
        auto frame = fc_facts(seq);
        if (!frame) continue;
        std::string mode;
        if (*frame == std::set<std::string>{"goal"}) {
            mode = "goal";
        } else if (frame->count("unit") && !frame->count("total")) {
            mode = "unit";
        } else if (frame->count("total") && !frame->count("unit")) {
            mode = "total";
        } else {
            bool all_inv = true;
            for (const auto &t : *frame) {
                if (!t.starts_with("inventory")) {
                    all_inv = false;
                    break;
                }
            }
            if (all_inv) mode = "basket";
        }
        if (mode.empty()) continue;
        for (size_t i = 0; i < seq.size(); ++i) {
            if (is_unicode_alpha_str(seq[i])) witnesses[mode].insert(lf_lemma(seq[i]));
            if (seq[i].starts_with("@Q") && i + 2 < seq.size() && seq[i + 2].starts_with("@I")) {
                same.insert(seq[i + 1]);
            }
        }
        if (mode == "goal" && !seq.empty()) {
            openers.insert(lf_lemma(seq[0]));
            if (seq.size() >= 2) {
                std::vector<std::string> start = {lf_lemma(seq[0]), lf_lemma(seq[1])};
                auto tit = terms.find(start);
                if (tit != terms.end() && tit->second.count("GOAL")) amount_questions.insert(start);
            }
        }
        if (mode == "total" && seq.size() > 3 && seq[2] == "$" && seq[3] == "@T") {
            if (seq[0].starts_with("@S")) {
                std::string p = lf_lemma(seq[1]);
                payment.insert(p);
                terms[{p}].insert("ACQUIRE");
            }
        }
        if (mode == "total") {
            for (size_t i = 2; i + 1 < seq.size(); ++i) {
                if (seq[i] == "$" && seq[i + 1] == "@T" && seq[i - 1] == "to" &&
                    is_unicode_alpha_str(seq[i - 2])) {
                    terms[{lf_lemma(seq[i - 2]), "to"}].insert("TOTAL");
                }
            }
        }
    }
    if (model.contains("verified_price_terms") && model["verified_price_terms"].is_object()) {
        const auto &ev = model["verified_price_terms"];
        if (ev.contains("selectors") && ev["selectors"].is_array()) {
            for (const auto &entry : ev["selectors"]) {
                std::vector<std::string> ind;
                for (const auto &x : split_ws(entry.value("individual", "")))
                    ind.push_back(lf_lemma(x));
                if (!ind.empty()) terms[ind].insert("UNIT");
                collective.insert(entry.value("collective", ""));
            }
        }
    }
    for (const auto &word : fc_boundary()) {
        if (lf_logic().count(word)) continue;
        int examples = 0;
        for (const auto &[k, v] : terms) {
            if (!k.empty() && k[0] == word && v.count("UNIT")) ++examples;
        }
        if (examples >= 2 && witnesses["goal"].count(lf_lemma(word))) {
            terms[{word}].insert("UNIT");
        }
    }
    for (const auto &[k, tags] : terms) {
        if (k.size() == 1 && tags.count("UNIT")) units.insert(k[0]);
    }
    for (const auto &row : sentences) {
        auto seq = row[2].get<std::vector<std::string>>();
        std::vector<std::string> keys;
        keys.reserve(seq.size());
        for (const auto &w : seq) keys.push_back(lf_lemma(w));
        for (size_t i = 0; i < keys.size(); ++i) {
            const auto &key = keys[i];
            if (!units.count(key)) continue;
            if (i > 0 && seq[i - 1] == "@P" && !fc_boundary().count(key)) {
                unit_suffixes.insert({key});
            }
            if (i + 1 < seq.size()) {
                if (seq[i + 1] == "@D" || seq[i + 1] == "@C") unit_prefixes.insert(key);
                auto tit = terms.find({keys[i + 1]});
                if (tit != terms.end() && tit->second.count("PRICE")) unit_properties.insert(key);
            }
        }
    }
    joins.insert(fc_coord().begin(), fc_coord().end());
    for (const auto &word : witnesses["total"]) {
        auto tit = terms.find({word});
        if (tit != terms.end() && tit->second.count("JOIN")) joins.insert(word);
    }
    closed.insert(lf_function().begin(), lf_function().end());
    banned.insert(lf_logic().begin(), lf_logic().end());
    for (const auto &w : fc_boundary()) {
        if (!units.count(w)) banned.insert(w);
    }
    for (const char *w : {"may", "might", "must", "should", "roughly", "nearly", "perhaps", "different"}) {
        banned.insert(w);
    }
}

bool PurchaseVocabulary::individual(const std::vector<std::string> &seq, const std::string &ref,
                                    bool singleton) const {
    auto it = std::find(seq.begin(), seq.end(), ref);
    if (it == seq.end()) return false;
    size_t idx = static_cast<size_t>(it - seq.begin());
    std::vector<std::string> words;
    words.reserve(seq.size());
    for (const auto &w : seq) words.push_back(lf_lemma(w));
    std::set<size_t> linked;
    if (idx > 0 && unit_prefixes.count(words[idx - 1])) linked.insert(idx - 1);
    for (size_t i = 0; i + 1 < words.size(); ++i) {
        if (unit_properties.count(words[i])) {
            auto tit = terms.find({words[i + 1]});
            if (tit != terms.end() && tit->second.count("PRICE")) linked.insert(i);
        }
    }
    std::set<size_t> anchors = {idx};
    auto pit = std::find(seq.begin(), seq.end(), "@P");
    if (pit != seq.end()) anchors.insert(static_cast<size_t>(pit - seq.begin()));
    if (idx + 1 < seq.size()) {
        auto tit = terms.find({words[idx + 1]});
        if (words[idx + 1] == "@be" || (tit != terms.end() && tit->second.count("PRICE"))) {
            anchors.insert(idx + 1);
        }
    }
    for (size_t place : anchors) {
        size_t begin = place + 1;
        for (const auto &suffix : unit_suffixes) {
            size_t stop = begin + suffix.size();
            if (stop > words.size()) continue;
            if (!std::equal(suffix.begin(), suffix.end(), words.begin() + static_cast<ptrdiff_t>(begin)))
                continue;
            bool stop_ok = (stop == seq.size()) || seq[stop] == "@P" || closed.count(seq[stop]) > 0;
            if (!stop_ok) {
                auto tit = terms.find({words[stop]});
                if (tit != terms.end() && tit->second.count("PRICE")) stop_ok = true;
            }
            if (stop_ok) {
                for (size_t k = begin; k < stop; ++k) linked.insert(k);
            }
        }
    }
    for (size_t i = 0; i < words.size(); ++i) {
        if (units.count(words[i]) && !linked.count(i)) return false;
    }
    return !linked.empty() || singleton || (idx > 0 && (seq[idx - 1] == "a" || seq[idx - 1] == "an"));
}

std::optional<std::set<std::string>> PurchaseVocabulary::parse(const std::vector<std::string> &seq,
                                                               const std::string &mode) const {
    static const std::map<std::string, std::set<std::string>> kPermitted = {
        {"unit", {"UNIT", "PRICE", "ACQUIRE"}},
        {"goal", {"UNIT", "PRICE", "GOAL", "ACQUIRE"}},
        {"total", {"PRICE", "ACQUIRE", "DOCUMENT", "TOTAL", "JOIN"}},
        {"basket", {"ACQUIRE", "DOCUMENT", "JOIN"}},
    };
    const auto &permitted = kPermitted.at(mode);
    std::set<std::string> observed;
    std::vector<std::string> keys;
    keys.reserve(seq.size());
    for (const auto &w : seq) keys.push_back(lf_lemma(w));
    std::set<size_t> licensed;
    for (size_t i = 0; i < seq.size(); ++i) {
        size_t jmax = std::min(seq.size(), i + 4);
        for (size_t j = i + 1; j <= jmax; ++j) {
            std::vector<std::string> phrase(keys.begin() + static_cast<ptrdiff_t>(i),
                                            keys.begin() + static_cast<ptrdiff_t>(j));
            std::string tag;
            auto sit = slots.find(phrase);
            if (sit != slots.end()) tag = sit->second;
            if (tag == "COMMAND" && i == 0) tag = "GOAL";
            if (unit_suffixes.count(phrase)) tag = "UNIT";
            if (!tag.empty() && permitted.count(tag)) {
                observed.insert(tag);
                for (size_t k = i; k < j; ++k) licensed.insert(k);
            }
        }
    }
    auto wit_mode = witnesses.find(mode);
    auto in_wit = [&](const std::string &k) {
        return wit_mode != witnesses.end() && wit_mode->second.count(k) > 0;
    };
    for (size_t i = 0; i < seq.size(); ++i) {
        const std::string &word = seq[i];
        if (!word.empty() && word[0] == '@') continue;
        if (banned.count(word) ||
            (mode != "goal" && (word == "can" || word == "could" || word == "would")))
            return std::nullopt;
        std::set<std::string> singleton;
        if (auto tit = terms.find({keys[i]}); tit != terms.end()) singleton = tit->second;
        if (((mode == "unit" || mode == "goal") &&
             (singleton.count("TOTAL") || collective.count(word))) ||
            ((mode == "total" || mode == "basket") && singleton.count("UNIT"))) {
            return std::nullopt;
        }
        if (singleton.count("ACQUIRE")) {
            if ((mode == "unit" && !in_wit(keys[i])) || (mode == "total" && !in_wit(keys[i])))
                return std::nullopt;
        }
        std::set<std::string> hits = singleton;
        size_t bmin = (i > 3) ? (i - 3) : 0;
        for (size_t begin = bmin; begin <= i; ++begin) {
            size_t emax = std::min(seq.size(), begin + 4);
            for (size_t end = i + 1; end <= emax; ++end) {
                std::vector<std::string> term(keys.begin() + static_cast<ptrdiff_t>(begin),
                                              keys.begin() + static_cast<ptrdiff_t>(end));
                auto tit = terms.find(term);
                if (tit != terms.end() && !tit->second.empty()) {
                    bool ok = tit->second.count("CHANGE") > 0;
                    if (!ok) {
                        ok = true;
                        for (const auto &k : term) {
                            if (!in_wit(k) && !terms.count({k})) {
                                ok = false;
                                break;
                            }
                        }
                    }
                    if (ok) hits.insert(tit->second.begin(), tit->second.end());
                }
            }
        }
        if (hits.count("CHANGE")) return std::nullopt;
        if ((mode == "unit" || mode == "goal") && singleton.count("JOIN")) return std::nullopt;
        if (mode == "total" && singleton.count("JOIN") && !in_wit(keys[i])) return std::nullopt;
        bool has_perm_hit = false;
        for (const auto &h : hits) {
            if (permitted.count(h)) {
                has_perm_hit = true;
                observed.insert(h);
            }
        }
        if (!(licensed.count(i) || closed.count(word) || has_perm_hit || in_wit(keys[i])))
            return std::nullopt;
    }
    return observed;
}

namespace {

std::vector<Token> sem_reduced(const std::vector<Token> &ts,
                               const std::map<std::string, json> &fields) {
    std::map<int, std::pair<int, std::string>> markers;
    for (const char *k : {"T", "P", "C", "D"}) {
        const auto &f = fields.at(k);
        markers[f["start"].get<int>()] = {f["end"].get<int>(), std::string("@") + k};
    }
    for (const char *n : {"0", "1"}) {
        const auto &q = fields.at(std::string("Q") + n);
        const auto &name = fields.at(std::string("I") + n);
        bool is_c = (name == fields.at("C"));
        markers[q["start"].get<int>()] = {name["end"].get<int>(), is_c ? "@K" : "@L"};
    }
    std::vector<Token> result;
    int stop = -1;
    for (const auto &t : ts) {
        if (t.start < stop) continue;
        auto it = markers.find(t.start);
        if (it != markers.end()) {
            stop = it->second.first;
            result.push_back({it->second.second, t.start, stop});
        } else {
            result.push_back(t);
        }
    }
    return result;
}

bool sem_proposition(const PurchaseVocabulary &v, const std::vector<std::string> &seq_in,
                     int64_t owner_count, const std::string &goal) {
    std::vector<std::string> seq = seq_in;
    if (seq.empty()) return false;
    auto has = [&](const std::string &tok) {
        return std::find(seq.begin(), seq.end(), tok) != seq.end();
    };
    int lines = static_cast<int>(std::count(seq.begin(), seq.end(), "@L") +
                                 std::count(seq.begin(), seq.end(), "@K"));
    if (has("@P") && has("@K") && has("@L")) {
        size_t start = static_cast<size_t>(std::find(seq.begin(), seq.end(), "@K") - seq.begin());
        size_t price = static_cast<size_t>(std::find(seq.begin(), seq.end(), "@P") - seq.begin());
        if (start >= price) return false;
        for (size_t k = start; k < price; ++k) {
            if (seq[k] == "@L" || seq[k] == "@T") return false;
        }
        for (size_t stop = price + 1; stop <= seq.size(); ++stop) {
            if (stop < seq.size() && !v.joins.count(seq[stop]) && seq[stop] != "for" &&
                seq[stop] != "with" && seq[stop] != "at")
                continue;
            std::vector<std::string> head(seq.begin() + static_cast<ptrdiff_t>(start),
                                          seq.begin() + static_cast<ptrdiff_t>(stop));
            if (std::find(head.begin(), head.end(), "@L") != head.end() ||
                std::find(head.begin(), head.end(), "@T") != head.end())
                break;
            std::vector<std::string> tail(seq.begin(), seq.begin() + static_cast<ptrdiff_t>(start));
            tail.push_back("@L");
            tail.insert(tail.end(), seq.begin() + static_cast<ptrdiff_t>(stop), seq.end());
            if (sem_proposition(v, head, owner_count, goal) &&
                sem_proposition(v, tail, owner_count, goal))
                return true;
        }
        return false;
    }
    if (has("@P")) {
        if (has("@T") || has("@D") || (!has("@C") && !has("@K")) || has("@L")) return false;
        auto tags = v.parse(seq, "unit");
        std::string ref = has("@K") ? "@K" : "@C";
        return tags.has_value() && v.individual(seq, ref, owner_count == 1);
    }
    if (has("@C") || has("@K")) return false;
    if (has("@D")) {
        bool nominal = false;
        if (seq.back() == "@query") {
            auto tit = v.terms.find({lf_lemma(seq[0])});
            if (tit != v.terms.end() && tit->second.count("PRICE")) nominal = true;
        }
        if (has("@T") || lines > 0 || !(nominal || v.openers.count(lf_lemma(seq[0])))) return false;
        if (seq.back() == "@query") seq.pop_back();
        if (seq.empty()) return false;
        auto tags = v.parse(seq, "goal");
        if (!tags.has_value()) return false;
        if (has("and") || has("or")) return false;
        bool monetary = tags->count("PRICE") > 0;
        if (!monetary) {
            for (const auto &w : seq) {
                if (v.payment.count(lf_lemma(w))) {
                    monetary = true;
                    break;
                }
            }
        }
        if (!monetary) {
            for (size_t i = 0; i + 1 < seq.size(); ++i) {
                if (v.amount_questions.count({lf_lemma(seq[i]), lf_lemma(seq[i + 1])})) {
                    monetary = true;
                    break;
                }
            }
        }
        size_t index = static_cast<size_t>(std::find(seq.begin(), seq.end(), "@D") - seq.begin());
        bool singular = (index > 0 && (seq[index - 1] == "a" || seq[index - 1] == "an" ||
                                       seq[index - 1] == "the") &&
                         pr_stem(goal) == goal);
        return monetary && v.individual(seq, "@D", singular);
    }
    if (has("@T")) {
        if (seq.size() >= 5 && seq.back() == "@T" && fc_copula().count(seq[seq.size() - 2])) {
            std::vector<std::string> prefix(seq.begin(), seq.end() - 2);
            if (v.nominal_totals.count(prefix)) return true;
        }
        auto tags = v.parse(seq, "total");
        if (!tags.has_value() || lines == 1) return false;
        if (lines == 2) {
            return tags->count("ACQUIRE") || tags->count("PRICE") || tags->count("TOTAL") ||
                   tags->count("DOCUMENT") || has("for");
        }
        bool paid = false;
        for (const auto &w : seq) {
            if (v.payment.count(lf_lemma(w))) {
                paid = true;
                break;
            }
        }
        bool has_coll = false;
        for (const auto &w : seq) {
            if (v.collective.count(w)) {
                has_coll = true;
                break;
            }
        }
        return tags->count("TOTAL") || tags->count("DOCUMENT") ||
               ((tags->count("PRICE") || paid) && (tags->count("JOIN") || has_coll));
    }
    return lines > 0 && v.parse(seq, "basket").has_value();
}

bool sem_clauses(const PurchaseReader &reader, const PurchaseVocabulary &v,
                 const std::vector<Token> &atoms, std::string_view prompt,
                 int64_t owner_count, const std::string &goal,
                 std::map<std::string, json> &subjects) {
    std::set<std::string> actors_seen, places_seen;
    auto offsets = utf8_cp_offsets(prompt);
    for (const auto &[part_in, question] : pr_chunks(atoms)) {
        std::vector<Token> part = part_in;
        auto words = pr_normalized(part);
        auto has = [&](const std::string &tok) {
            return std::find(words.begin(), words.end(), tok) != words.end();
        };
        if (question && !has("@D")) return false;
        if (reader.chart() && !words.empty() &&
            reader.chart()->price_conditions().count(words[0]) && has("@P") && has("@D") &&
            !has("@T") && has(",")) {
            part.erase(part.begin());
            words.erase(words.begin());
        }
        if (!words.empty() && (words[0] == "at" || words[0] == "in") && !has("@D")) {
            size_t begin = (words.size() > 1 && fc_articles().count(words[1])) ? 2 : 1;
            size_t hi = std::min(words.size(), begin + 5);
            if (hi > begin + 1) {
                for (size_t stop = hi - 1; stop >= begin + 1; --stop) {
                    std::vector<std::string> seg(words.begin() + static_cast<ptrdiff_t>(begin),
                                                 words.begin() + static_cast<ptrdiff_t>(stop));
                    std::string place = join_vec(seg, " ");
                    if (v.places.count(place) || v.actors.count(place)) {
                        places_seen.insert(place);
                        if (places_seen.size() > 1) return false;
                        size_t next_stop = stop + (words[stop] == "," ? 1 : 0);
                        words.erase(words.begin(), words.begin() + static_cast<ptrdiff_t>(next_stop));
                        part.erase(part.begin(), part.begin() + static_cast<ptrdiff_t>(next_stop));
                        break;
                    }
                }
            }
        }
        if (words.empty()) return false;
        size_t lim = std::min<size_t>(words.size(), 5);
        for (size_t i = 1; i < lim; ++i) {
            auto tit = v.terms.find({lf_lemma(words[i])});
            if (tit == v.terms.end()) continue;
            bool is_acq = tit->second.count("ACQUIRE") > 0;
            bool is_price = tit->second.count("PRICE") > 0;
            if (!is_acq && !is_price) continue;
            size_t a_start = fc_articles().count(words[0]) ? 1 : 0;
            std::string actor = join_vec(
                std::vector<std::string>(words.begin() + static_cast<ptrdiff_t>(a_start),
                                         words.begin() + static_cast<ptrdiff_t>(i)),
                " ");
            std::vector<Token> sub_part(part.begin(), part.begin() + static_cast<ptrdiff_t>(i));
            bool accepted =
                v.actors.count(actor) > 0 || (is_acq && reader.accept_actor(sub_part, prompt));
            std::optional<json> typed;
            if (!accepted && reader.buyer_types() && is_acq) {
                std::vector<std::string> tail(words.begin() + static_cast<ptrdiff_t>(i), words.end());
                typed = reader.buyer_types()->recognize(sub_part, tail, prompt);
            }
            if (accepted || typed.has_value()) {
                if (typed.has_value()) {
                    json f = pr_fragment(sub_part, prompt, offsets);
                    f["buyer_type"] = *typed;
                    subjects["Sbuyer"] = std::move(f);
                }
                actors_seen.insert(actor);
                words.erase(words.begin(), words.begin() + static_cast<ptrdiff_t>(i));
                break;
            }
        }
        if (actors_seen.size() > 1) return false;
        if (question) words.push_back("@query");
        if (sem_proposition(v, words, owner_count, goal)) continue;
        std::set<size_t> visited = {0};
        for (size_t i = 0; i < words.size(); ++i) {
            if (!visited.count(i)) continue;
            for (size_t j = i + 1; j <= words.size(); ++j) {
                if (j < words.size() && !fc_coord().count(words[j]) && words[j] != "with") continue;
                std::vector<std::string> sub(words.begin() + static_cast<ptrdiff_t>(i),
                                             words.begin() + static_cast<ptrdiff_t>(j));
                if (sem_proposition(v, sub, owner_count, goal)) {
                    size_t end = j;
                    while (end < words.size() && (fc_coord().count(words[end]) || words[end] == "with"))
                        ++end;
                    visited.insert(end);
                }
            }
        }
        if (!visited.count(words.size())) return false;
    }
    return true;
}

} // namespace

std::vector<SentenceParse> semantics_propose(const PurchaseReader &reader,
                                             const PurchaseVocabulary &vocabulary,
                                             std::string_view prompt) {
    auto ts = pr_tokens(prompt);
    auto offsets = utf8_cp_offsets(prompt);
    std::vector<json> monetary, quantities;
    for (const auto &[kind, span] : reader.measures(prompt)) {
        if (kind == "money") monetary.push_back(span);
        else quantities.push_back(span);
    }
    if (monetary.size() != 2 || quantities.size() < 2 || quantities.size() > 4) return {};
    auto all_chunks = pr_chunks(ts);
    if (all_chunks.empty()) return {};
    const auto &final_part = all_chunks.back().first;
    int final_start = final_part[0].start;
    for (size_t i = 1; i < final_part.size(); ++i) {
        if (fc_coord().count(final_part[i - 1].text) &&
            vocabulary.openers.count(lf_lemma(final_part[i].text))) {
            final_start = final_part[i].start;
            break;
        }
    }
    std::vector<json> mentions;
    for (size_t i = 0; i < ts.size(); ++i) {
        size_t jmax = std::min(ts.size(), i + 5);
        for (size_t j = i + 1; j <= jmax; ++j) {
            std::vector<Token> sub(ts.begin() + static_cast<ptrdiff_t>(i),
                                   ts.begin() + static_cast<ptrdiff_t>(j));
            if (reader.accept_item(sub)) mentions.push_back(pr_fragment(sub, prompt, offsets));
        }
    }
    std::map<int, std::vector<std::pair<json, std::vector<json>>>> named;
    for (const auto &q : quantities) {
        if (q["start"].get<int>() >= final_start) continue;
        int q_end = q["end"].get<int>();
        size_t i = ts.size();
        for (size_t k = 0; k < ts.size(); ++k) {
            if (ts[k].start >= q_end) {
                i = k;
                break;
            }
        }
        if (i < ts.size() && vocabulary.same.count(ts[i].text)) ++i;
        size_t jmax = std::min(ts.size(), i + 5);
        for (size_t j = i + 1; j <= jmax; ++j) {
            std::vector<Token> sub(ts.begin() + static_cast<ptrdiff_t>(i),
                                   ts.begin() + static_cast<ptrdiff_t>(j));
            if (reader.accept_item(sub)) {
                json item = pr_fragment(sub, prompt, offsets);
                std::vector<json> refs;
                for (const auto &m : mentions) {
                    if (reader.compatible_item(item["text"].get<std::string>(),
                                               m["text"].get<std::string>()))
                        refs.push_back(m);
                }
                named[q["start"].get<int>()].emplace_back(std::move(item), std::move(refs));
            }
        }
    }
    std::vector<SentenceParse> candidates;
    for (size_t ia = 0; ia < quantities.size(); ++ia) {
        for (size_t ib = ia + 1; ib < quantities.size(); ++ib) {
            bool others_one = true;
            for (size_t ic = 0; ic < quantities.size(); ++ic) {
                if (ic != ia && ic != ib && quantities[ic]["value"].get<int64_t>() != 1) {
                    others_one = false;
                    break;
                }
            }
            if (!others_one) continue;
            for (const auto &[priced, asked] :
                 std::vector<std::pair<json, json>>{{quantities[ia], quantities[ib]},
                                                    {quantities[ib], quantities[ia]}}) {
                auto nit_p = named.find(priced["start"].get<int>());
                auto nit_a = named.find(asked["start"].get<int>());
                if (nit_p == named.end() || nit_a == named.end()) continue;
                for (const auto &[known, owners] : nit_p->second) {
                    for (const auto &[unknown, targets] : nit_a->second) {
                        if (reader.compatible_item(known["text"].get<std::string>(),
                                                   unknown["text"].get<std::string>()))
                            continue;
                        for (const auto &c : owners) {
                            for (const auto &d : targets) {
                                if (d["start"].get<int>() < final_start ||
                                    c["end"].get<int>() > d["start"].get<int>())
                                    continue;
                                for (const auto &[p, t] :
                                     std::vector<std::pair<json, json>>{{monetary[0], monetary[1]},
                                                                        {monetary[1], monetary[0]}}) {
                                    std::map<std::string, json> fields = {
                                        {"Q0", priced}, {"I0", known},   {"Q1", asked},
                                        {"I1", unknown}, {"C", c},        {"D", d},
                                        {"P", p},        {"T", t},
                                    };
                                    std::vector<std::pair<int, int>> spans;
                                    for (const auto &[key, s] : fields) {
                                        if (key == "C" && c == known) continue;
                                        spans.emplace_back(s["start"].get<int>(),
                                                           s["end"].get<int>());
                                    }
                                    std::sort(spans.begin(), spans.end());
                                    bool overlap = false;
                                    for (size_t k = 0; k + 1 < spans.size(); ++k) {
                                        if (spans[k].second > spans[k + 1].first) {
                                            overlap = true;
                                            break;
                                        }
                                    }
                                    if (overlap) continue;
                                    auto atoms = sem_reduced(ts, fields);
                                    std::map<std::string, json> subjects;
                                    if (sem_clauses(reader, vocabulary, atoms, prompt,
                                                    priced["value"].get<int64_t>(),
                                                    ascii_lower(d["text"].get<std::string>()),
                                                    subjects)) {
                                        SentenceParse sp;
                                        sp.fields = std::move(fields);
                                        for (auto &[sk, sv] : subjects) sp.fields[sk] = std::move(sv);
                                        sp.proofs = vocabulary.proofs;
                                        candidates.push_back(std::move(sp));
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    if (candidates.size() != 1) return {};
    return candidates;
}

/* ============================================================================
 * moc_purchase_relationships.py
 * ============================================================================ */

std::vector<std::pair<int, int>> rel_usd_finditer(std::string_view text) {
    // Matches USD regex:
    // (?<![\w.+-])(?:\$\s*\d+(?:\.\d{1,2})?(?!\d|[.,]\d)|\d+(?:\.\d{1,2})?\s+dollars?\b|\d+\s*(?:cents?\b|¢))
    auto u = utf8_to_u32(text);
    const size_t n = u.size();
    std::vector<std::pair<int, int>> out;
    size_t i = 0;
    while (i < n) {
        bool left_ok = (i == 0) ||
                       (!is_word_cp_local(u[i - 1]) && u[i - 1] != '.' && u[i - 1] != '+' &&
                        u[i - 1] != '-');
        if (!left_ok) {
            ++i;
            continue;
        }
        if (u[i] == '$') {
            size_t j = i + 1;
            while (j < n && is_unicode_space_cp(u[j])) ++j;
            size_t d0 = j;
            while (j < n && u[j] >= '0' && u[j] <= '9') ++j;
            if (j > d0) {
                if (j + 1 < n && u[j] == '.' && u[j + 1] >= '0' && u[j + 1] <= '9') {
                    size_t fstart = j + 1;
                    size_t fend = fstart;
                    while (fend < n && fend < fstart + 2 && u[fend] >= '0' && u[fend] <= '9')
                        ++fend;
                    j = fend;
                }
                bool bad_after =
                    (j < n && u[j] >= '0' && u[j] <= '9') ||
                    (j + 1 < n && (u[j] == '.' || u[j] == ',') && u[j + 1] >= '0' && u[j + 1] <= '9');
                if (!bad_after) {
                    out.emplace_back(static_cast<int>(i), static_cast<int>(j));
                    i = j;
                    continue;
                }
            }
            ++i;
            continue;
        }
        if (u[i] >= '0' && u[i] <= '9') {
            size_t j = i;
            while (j < n && u[j] >= '0' && u[j] <= '9') ++j;
            size_t int_end = j;
            bool has_dec = false;
            if (j + 1 < n && u[j] == '.' && u[j + 1] >= '0' && u[j + 1] <= '9') {
                size_t fend = j + 1;
                while (fend < n && fend < j + 3 && u[fend] >= '0' && u[fend] <= '9') ++fend;
                if (!(fend < n && u[fend] >= '0' && u[fend] <= '9')) {
                    j = fend;
                    has_dec = true;
                }
            }
            // Branch 2: \d+(?:\.\d{1,2})?\s+dollars?\b
            {
                size_t k = j;
                while (k < n && is_unicode_space_cp(u[k])) ++k;
                if (k > j && match_ci_u32(u, k, "dollar")) {
                    size_t end = k + 6;
                    if (end < n && (u[end] == 's' || u[end] == 'S')) ++end;
                    if (end == n || !is_word_cp_local(u[end])) {
                        out.emplace_back(static_cast<int>(i), static_cast<int>(end));
                        i = end;
                        continue;
                    }
                }
            }
            // Branch 3: \d+\s*(?:cents?\b|¢)
            if (!has_dec) {
                size_t k = int_end;
                while (k < n && is_unicode_space_cp(u[k])) ++k;
                if (k < n && u[k] == 0x00A2) {
                    out.emplace_back(static_cast<int>(i), static_cast<int>(k + 1));
                    i = k + 1;
                    continue;
                }
                if (match_ci_u32(u, k, "cent")) {
                    size_t end = k + 4;
                    if (end < n && (u[end] == 's' || u[end] == 'S')) ++end;
                    if (end == n || !is_word_cp_local(u[end])) {
                        out.emplace_back(static_cast<int>(i), static_cast<int>(end));
                        i = end;
                        continue;
                    }
                }
            }
            ++i;
            continue;
        }
        ++i;
    }
    return out;
}

std::string rel_usd_mask(std::string_view text, char fill) {
    auto u = utf8_to_u32(text);
    for (const auto &[a, b] : rel_usd_finditer(text)) {
        for (int k = a; k < b; ++k) u[static_cast<size_t>(k)] = static_cast<char32_t>(fill);
    }
    return u32_to_utf8(u);
}

json rel_currency(const json &span_in, const std::optional<std::string> &source) {
    json span = span_in;
    if (source.has_value()) {
        int s_start = span.at("start").get<int>();
        int s_end = span.at("end").get<int>();
        std::vector<std::pair<int, int>> matching;
        for (const auto &[a, b] : rel_usd_finditer(*source)) {
            if (a <= s_start && s_end <= b) matching.emplace_back(a, b);
        }
        if (matching.size() != 1)
            throw std::invalid_argument("No explicit monetary denomination at this occurrence.");
        auto [a, b] = matching[0];
        span["start"] = a;
        span["end"] = b;
        span["text"] = cp_slice(*source, a, b);
    }
    std::string text = span.at("text").get<std::string>();
    static const std::regex kDolRe(R"(^(\d+(?:\.\d{1,2})?)\s+dollars?$)", std::regex::icase);
    std::smatch m;
    if (std::regex_match(text, m, kDolRe)) {
        span["value"] = m[1].str();
        span["unit"] = "dollar";
        span["unit_scale"] = 1;
        return span;
    }
    // Check cents or ¢
    {
        auto u = utf8_to_u32(text);
        size_t j = 0;
        while (j < u.size() && u[j] >= '0' && u[j] <= '9') ++j;
        if (j > 0) {
            size_t k = j;
            while (k < u.size() && is_unicode_space_cp(u[k])) ++k;
            bool is_cent = (k + 1 == u.size() && u[k] == 0x00A2);
            if (!is_cent && match_ci_u32(u, k, "cent")) {
                size_t end = k + 4;
                if (end == u.size() || (end + 1 == u.size() && (u[end] == 's' || u[end] == 'S')))
                    is_cent = true;
            }
            if (is_cent) {
                int64_t amount = std::stoll(u32_to_utf8(std::u32string_view(u.data(), j)));
                char buf[64];
                std::snprintf(buf, sizeof(buf), "%lld.%02lld",
                              static_cast<long long>(amount / 100),
                              static_cast<long long>(amount % 100));
                span["value"] = std::string(buf);
                span["unit"] = "cent";
                span["unit_scale"] = 100;
                return span;
            }
        }
    }
    static const std::regex kPlainRe(R"(^\$?\s*\d+(?:\.\d{1,2})?$)");
    if (std::regex_match(text, kPlainRe)) {
        span["value"] = trim_ws(lstrip_chars(text, "$"));
        return span;
    }
    throw std::invalid_argument("An amount must have an exact nonnegative cent value.");
}

std::string rel_changed_amount(const json &span, std::string_view value) {
    std::string unit = span.value("unit", "");
    std::string text = span.at("text").get<std::string>();
    if (unit == "dollar") {
        static const std::regex kLead(R"(^\d+(?:\.\d{1,2})?)");
        return std::regex_replace(text, kLead, std::string(value));
    }
    if (unit != "cent") {
        return ((!text.empty() && text[0] == '$') ? "$" : "") + std::string(value);
    }
    Rat cents = Rat(100) * Rat::parse(value);
    if (!cents.is_int())
        throw std::invalid_argument("A changed minor-unit amount has fractional cents.");
    static const std::regex kLeadInt(R"(^\d+)");
    return std::regex_replace(text, kLeadInt, std::to_string(cents.to_int64()));
}

json rel_scoped_quantities(const fs::path &folder, const json &obs, const TeacherClient &tc) {
    std::string q = obs.at("prompt").get<std::string>();
    std::string masked = rel_usd_mask(q, ' ');
    auto count_spans = choice_number_spans(masked);
    std::vector<std::string> owner_names;
    std::set<std::string> seen_names;
    for (auto it = obs.at("items").begin(); it != obs.at("items").end(); ++it) {
        if (it.value().is_string()) {
            std::string s = it.value().get<std::string>();
            if (!trim_ws(s).empty() && seen_names.insert(s).second) owner_names.push_back(s);
        }
    }
    json repaired = obs;
    repaired["quotes"] = obs.at("quotes");
    repaired["items"] = obs.at("items");
    repaired["receipts"] = obs.at("receipts");
    std::set<int> used;
    auto offsets = utf8_cp_offsets(q);

    for (const auto &[role, item] :
         std::vector<std::pair<std::string, std::string>>{{"known_quantity", "known_count_item"},
                                                          {"unknown_quantity", "target_count_item"}}) {
        std::map<std::string, std::pair<int, std::string>> candidates;
        std::string port_cf = utf8_casefold(obs.at("ports").at(role).get<std::string>());
        for (size_t i = 0; i < count_spans.size(); ++i) {
            const auto &n = count_spans[i];
            if (utf8_casefold(n.text) != port_cf) continue;
            auto sent = rt_sentence(q, json{{"start", n.start}, {"end", n.end}, {"text", n.text}});
            if (!sent.has_value()) continue;
            int end = (*sent)["end"].get<int>();
            if (i + 1 < count_spans.size()) end = std::min(end, count_spans[i + 1].start);
            json area = rt_location(q, n.end, end);
            for (const auto &phrase : owner_names) {
                auto hit = rt_noun(q, phrase, area);
                if (!hit.has_value() || (*hit)["start"].get<int>() - n.end > 28) continue;
                std::string quote = cp_slice(q, offsets, n.start, (*hit)["end"].get<int>());
                if (rt_quoted(q, quote).has_value() && rel_usd_finditer(quote).empty()) {
                    candidates[quote] = {n.start, (*hit)["text"].get<std::string>()};
                }
            }
        }
        if (candidates.empty()) return obs;
        std::string task = (role == "known_quantity")
                               ? "Which inventory declaration corresponds to the product whose "
                                 "individual price is already stated?"
                               : "Which inventory declaration corresponds to the product whose "
                                 "individual price the user requests?";
        std::vector<std::string> enum_vals;
        for (const auto &[k, _] : candidates) enum_vals.push_back(k);
        enum_vals.push_back("OTHER");
        auto [uid, reply] = tc.guard_call(
            folder, "literal-inventory-" + role,
            task + " Select the complete original number-plus-product phrase. Choose OTHER if none "
                   "is clear or two are possible.",
            q, schema_obj({{"declaration", schema_enum(enum_vals)}}));
        std::string chosen = reply.value("declaration", "");
        if (!candidates.count(chosen)) {
            std::string mention =
                (role == "known_quantity") ? "known_price_item" : "target_goal_item";
            std::string anchor = obs.at("items").at(mention).get<std::string>();
            std::vector<std::string> options;
            for (const auto &[word, pr] : candidates) {
                if (rt_keys(pr.second) == rt_keys(anchor) || rel_inflection(pr.second, anchor))
                    options.push_back(word);
            }
            if (options.size() != 1) return obs;
            chosen = options[0];
            auto [index, name] = candidates[chosen];
            int width = utf8_cp_len(obs.at("ports").at(role).get<std::string>());
            std::string marked = cp_slice(q, offsets, 0, index) + "[" +
                                 cp_slice(q, offsets, index, index + width) + "]" +
                                 cp_slice(q, offsets, index + width, utf8_cp_len(q));
            auto [subid, picked] = tc.guard_call(
                folder, "inventory-owner-" + role,
                "Identify the item counted by the bracketed numeral in this complete source. The "
                "other amounts can refer to different items. Select an offered literal item name "
                "only if this particular occurrence directly counts it. Select OTHER for a "
                "different or ambiguous owner.",
                marked, schema_obj({{"owner", schema_enum({name, "OTHER"})}}));
            if (picked.value("owner", "") != name) return obs;
            repaired["receipts"].push_back(subid);
        }
        auto [index, name] = candidates[chosen];
        if (used.count(index)) return obs;
        used.insert(index);
        repaired["quotes"][role] = chosen;
        repaired["items"][item] = name;
        repaired["receipts"].push_back(uid);
    }
    save_json_atomic(folder / "inventory-repair.json",
                     json{{"original", obs}, {"revised", repaired}});
    return repaired;
}

std::optional<std::pair<json, json>> rel_package_link(std::string_view q, const json &count,
                                                      const json &price_clause) {
    std::string ctext = count.at("text").get<std::string>();
    static const std::regex kOfRe(R"(\s+of\s+)", std::regex::icase);
    std::smatch m;
    if (!std::regex_search(ctext, m, kOfRe)) return std::nullopt;
    if (count["start"].get<int>() >= price_clause["start"].get<int>() &&
        count["end"].get<int>() <= price_clause["end"].get<int>())
        return std::nullopt;
    std::string part0 = ctext.substr(0, static_cast<size_t>(m.position()));
    std::string part1 = ctext.substr(static_cast<size_t>(m.position() + m.length()));
    auto unit = rt_noun(q, part0, price_clause);
    auto contents = rt_noun(q, part1, price_clause);
    if (!unit.has_value() || !contents.has_value()) return std::nullopt;
    if (!((*unit)["end"].get<int>() <= (*contents)["start"].get<int>() ||
          (*contents)["end"].get<int>() <= (*unit)["start"].get<int>()))
        return std::nullopt;
    json rel = {
        {"kind", "known"},
        {"source", ctext},
        {"target", (*contents)["text"]},
        {"relation", "container_content"},
        {"container", *unit},
    };
    return std::make_pair(*contents, std::move(rel));
}

bool rel_inflection(std::string_view src, std::string_view dst) {
    std::string s = utf8_casefold(src);
    std::string t = utf8_casefold(dst);
    if (!is_unicode_alpha_str(s) || !is_unicode_alpha_str(t) || s == t) return false;
    auto us = utf8_to_u32(s);
    auto ut = utf8_to_u32(t);
    size_t pref = 0;
    while (pref < us.size() && pref < ut.size() && us[pref] == ut[pref]) ++pref;
    ptrdiff_t diff = static_cast<ptrdiff_t>(us.size()) - static_cast<ptrdiff_t>(ut.size());
    return pref >= 3 && std::abs(diff) <= 4;
}

std::vector<std::string> rel_labels(const json &ref) {
    std::string kind = ref.at("kind").get<std::string>();
    std::string rel = ref.at("relation").get<std::string>();
    std::vector<std::string> names;
    if (rel == "unique_head") names = {"full-referent", "conflicting-heads", "modified-declaration"};
    else if (rel == "inflection") names = {"singular", "plural"};
    else if (rel == "container_content")
        names = {"change-container", "change-content", "container-mismatch", "content-mismatch"};
    else throw std::invalid_argument("Unknown purchase co-reference.");
    std::vector<std::string> out;
    for (const auto &n : names) out.push_back(kind + "-" + n);
    return out;
}

std::vector<json> rel_check_inflection(const fs::path &folder, const json &ref,
                                       const TeacherClient &tc) {
    std::string a = utf8_casefold(ref.at("source").get<std::string>());
    std::string b = utf8_casefold(ref.at("target").get<std::string>());
    auto lbls = rel_labels(ref);
    std::vector<std::tuple<std::string, std::string, std::string, std::string>> specs = {
        {lbls[0], a, b, "singular"}, {lbls[1], b, a, "plural"}};
    std::vector<json> checks;
    for (const auto &[label, source, desired, form] : specs) {
        auto [uid, reply] = tc.guard_call(
            folder, label,
            "Give just the ordinary English " + form +
                " of this product noun, preserving its meaning. Return NONE if it is uncertain.",
            source, schema_obj({{"word", schema_string()}}));
        checks.push_back(json{
            {"label", label},
            {"id", uid},
            {"expected", desired},
            {"actual", trim_ws(utf8_casefold(reply.value("word", "")))},
            {"prompt", source},
        });
    }
    return checks;
}

std::vector<json> rel_check_package(const fs::path &folder, const json &row, const json &ref,
                                    const TeacherClient &tc) {
    std::string q = row.at("prompt").get<std::string>();
    const json &group = row.at("items").at("known");
    const json &count = group.at("quantity");
    std::string ctext = count.at("text").get<std::string>();
    static const std::regex kOfRe(R"(\s+of\s+)", std::regex::icase);
    std::smatch m;
    if (!std::regex_search(ctext, m, kOfRe))
        throw std::invalid_argument("Container quantity lacks 'of' separator.");
    auto coff = utf8_cp_offsets(ctext);
    int m_start_cp = byte_to_cp(coff, static_cast<size_t>(m.position()));
    int m_end_cp = byte_to_cp(coff, static_cast<size_t>(m.position() + m.length()));
    int cstart = count.at("start").get<int>();
    json measure = rt_location(q, cstart, cstart + m_start_cp);
    json goods = rt_location(q, cstart + m_end_cp, count.at("end").get<int>());

    auto [producer, changes] = tc.guard_call(
        folder, "replacement-package",
        "Propose a DIFFERENT unit of measure which lacks a known size conversion to the package "
        "in this problem. Give its English singular and plural. Also choose a different substance "
        "that can come in such a package. Return simple nouns with no amount, explanation or "
        "purchase description.",
        q, schema_obj({{"unit", schema_string()}, {"units", schema_string()}, {"content", schema_string()}}));

    std::string q_cf = utf8_casefold(q);
    static const std::regex kWordRe(R"(^[a-z]{2,22}$)");
    auto valid = [&](const json &terms) {
        std::set<std::string> uniq;
        for (const char *k : {"unit", "units", "content"}) {
            std::string s = trim_ws(utf8_casefold(terms.value(k, "")));
            if (!std::regex_match(s, kWordRe) || q_cf.find(s) != std::string::npos) return false;
            uniq.insert(s);
        }
        return uniq.size() == 3;
    };
    if (!valid(changes)) {
        auto [p2, c2] = tc.guard_call(
            folder, "independent-package",
            "Give a spelled-out metric unit of volume, its English plural and a common liquid. "
            "Each answer must contain exactly one word. Use ordinary nouns.",
            "Provide the three nouns.",
            schema_obj({{"unit", schema_string()}, {"units", schema_string()}, {"content", schema_string()}}));
        producer = p2;
        changes = c2;
    }
    if (!valid(changes))
        throw std::invalid_argument("No independent alternative measure and product key.");
    std::string u = trim_ws(changes.at("unit").get<std::string>());
    std::string us = trim_ws(changes.at("units").get<std::string>());
    std::string product = trim_ws(changes.at("content").get<std::string>());
    std::string up_text = group.at("unit_price").at("text").get<std::string>();
    if (!up_text.empty() && up_text[0] >= 'A' && up_text[0] <= 'Z')
        product = capitalize_first(product);

    std::vector<std::vector<std::pair<json, std::string>>> probes = {
        {{measure, ascii_lower(us)}, {ref.at("container"), ascii_lower(u)}},
        {{goods, ascii_lower(product)}, {group.at("unit_price"), product}},
        {{ref.at("container"), ascii_lower(u)}},
        {{group.at("unit_price"), product}},
    };
    auto lbls = rel_labels(ref);
    std::vector<json> checks;
    for (size_t i = 0; i < 4; ++i) {
        std::string prompt = rt_rebuild(q, probes[i]);
        json dissent = json::array();
        json expected, actual;
        std::string uid;
        if (i < 2) {
            auto [id_opt, res_opt] = receipt_money(folder, lbls[i], prompt, tc);
            uid = id_opt.value_or("");
            actual = res_opt.has_value() ? json(*res_opt) : json(nullptr);
            expected = row.at("cents");
        } else {
            std::string c0 = (i == 2) ? u : product;
            std::string c1 =
                (i == 2) ? ref.at("container").at("text").get<std::string>() : goods.at("text").get<std::string>();
            std::string inspect = (i == 2) ? "Which singular unit is the quoted price per?"
                                           : "Which material is the quoted price for?";
            auto [id1, field] = tc.guard_call(
                folder, lbls[i], inspect + " Use only the actual rate statement.", prompt,
                schema_obj({{"rated", schema_enum({c0, c1, "UNCLEAR"})}}));
            uid = id1;
            std::string res_s = field.value("rated", "");
            expected = c0;
            actual = res_s;
            if (res_s != c0) {
                dissent.push_back(json{{"id", uid}, {"rated", res_s}});
                const json &clause = row.at("clauses").at("known_unit_price");
                const auto &[span, term] = probes[i][0];
                int c_start = clause.at("start").get<int>();
                int left = span.at("start").get<int>() - c_start;
                int right = span.at("end").get<int>() - c_start;
                std::string ctxt = clause.at("text").get<std::string>();
                auto coff2 = utf8_cp_offsets(ctxt);
                std::string literal = cp_slice(ctxt, coff2, 0, left) + term +
                                      cp_slice(ctxt, coff2, right, utf8_cp_len(ctxt));
                auto [id2, f2] = tc.guard_call(
                    folder, lbls[i] + "-local",
                    inspect + " Quote the exact single noun from this statement. No other words.",
                    literal, schema_obj({{"noun", schema_string()}}));
                uid = id2;
                std::string answer = trim_ws(utf8_casefold(f2.value("noun", "")));
                if (answer == utf8_casefold(c0) &&
                    utf8_casefold(literal).find(answer) != std::string::npos) {
                    actual = c0;
                } else {
                    actual = answer;
                }
            }
        }
        checks.push_back(json{
            {"label", lbls[i]},
            {"id", uid},
            {"prompt", prompt},
            {"expected", expected},
            {"actual", actual},
            {"author", producer},
            {"role_conflict", i >= 2},
            {"whole_question_dissent", dissent},
        });
    }
    return checks;
}

/* ============================================================================
 * moc_purchase_roles.py
 * ============================================================================ */

namespace {

constexpr const char *kPhysicalPorts[4] = {
    "known_quantity", "unknown_quantity", "known_unit_price", "total"};
constexpr const char *kLogicalPorts[4] = {
    "total", "known_quantity", "known_unit_price", "unknown_quantity"};

struct GraphInfo {
    Bytes code;
    std::vector<std::string> operand_order;
};

struct ExprNode {
    std::string op; // "" if leaf var
    int var = -1;
    std::shared_ptr<ExprNode> left, right;
};

std::optional<GraphInfo> graph_contents(std::string_view payload) {
    if (!is_ascii_str(payload) || payload.size() > 36000) return std::nullopt;
    try {
        auto comp = b85_decode(payload);
        auto raw = zlib_decompress_exact(comp.data(), comp.size(), 24576);
        json frame = json::parse(raw.begin(), raw.end());
        if (!frame.is_object() || !frame.contains("program") || !frame["program"].is_string() ||
            frame["program"].get<std::string>().size() != 14)
            return std::nullopt;
        Bytes code;
        if (!from_hex(frame["program"].get<std::string>(), code)) return std::nullopt;
        static constexpr const char *kFuncs[4] = {"add", "subtract", "multiply", "divide"};
        std::vector<std::shared_ptr<ExprNode>> stk;
        for (uint8_t v : code) {
            if (v < 4) {
                auto nd = std::make_shared<ExprNode>();
                nd->var = v;
                stk.push_back(nd);
            } else if (v >= 32 && v < 36 && stk.size() >= 2) {
                auto b = stk.back();
                stk.pop_back();
                auto a = stk.back();
                stk.pop_back();
                auto nd = std::make_shared<ExprNode>();
                nd->op = kFuncs[v - 32];
                nd->left = std::move(a);
                nd->right = std::move(b);
                stk.push_back(nd);
            } else {
                return std::nullopt;
            }
        }
        if (stk.size() != 1) return std::nullopt;
        auto root = stk[0];
        if (!frame.contains("known") || !frame["known"].is_number_integer() ||
            !frame.contains("asked") || !frame["asked"].is_number_integer())
            return std::nullopt;
        int k = frame["known"].get<int>();
        int asked = frame["asked"].get<int>();
        if (root->op != "divide" || !root->left || !root->right || root->right->var < 0)
            return std::nullopt;
        int u = root->right->var;
        auto sub = root->left;
        if (sub->op != "subtract" || !sub->left || !sub->right || sub->left->var < 0)
            return std::nullopt;
        int t = sub->left->var;
        auto mul = sub->right;
        if (mul->op != "multiply" || !mul->left || !mul->right || mul->left->var < 0 ||
            mul->right->var < 0)
            return std::nullopt;
        int x = mul->left->var, y = mul->right->var;
        if (asked != u || (k != x && k != y)) return std::nullopt;
        int p = (x == k) ? y : x;
        std::set<int> all = {k, u, p, t};
        if (all != std::set<int>{0, 1, 2, 3}) return std::nullopt;
        std::vector<std::string> order(4);
        order[static_cast<size_t>(k)] = kPhysicalPorts[0];
        order[static_cast<size_t>(u)] = kPhysicalPorts[1];
        order[static_cast<size_t>(p)] = kPhysicalPorts[2];
        order[static_cast<size_t>(t)] = kPhysicalPorts[3];
        return GraphInfo{std::move(code), std::move(order)};
    } catch (...) {
        return std::nullopt;
    }
}

std::optional<GraphInfo> check_graph(anpm_store *store, const json &key_) {
    auto rec = store_lookup_execution(store, key_);
    if (!rec.has_value() || !rec->is_object()) return std::nullopt;
    if (!rec->contains("program") || !(*rec)["program"].is_array() || (*rec)["program"].size() != 2)
        return std::nullopt;
    const auto &prog = (*rec)["program"];
    if (!prog[0].is_string() || prog[0].get<std::string>() != kReceiptEquationVersion ||
        !prog[1].is_string())
        return std::nullopt;
    return graph_contents(prog[1].get<std::string>());
}

std::pair<std::vector<std::string>, std::vector<std::vector<std::string>>> bridges(
    const std::vector<std::string> &seq) {
    std::vector<std::string> pattern;
    std::vector<std::vector<std::string>> gaps(1);
    for (const auto &atom : seq) {
        if (!atom.empty() && atom[0] == '@') {
            pattern.push_back(atom);
            gaps.emplace_back();
        } else {
            gaps.back().push_back(atom);
        }
    }
    return {std::move(pattern), std::move(gaps)};
}

std::string apply_cp_changes(std::string_view prompt,
                             std::vector<std::tuple<int, int, std::string>> changes) {
    std::sort(changes.begin(), changes.end(),
              [](const auto &a, const auto &b) { return std::get<0>(a) > std::get<0>(b); });
    std::string out(prompt);
    for (const auto &[a, b, text] : changes) {
        auto offsets = utf8_cp_offsets(out);
        out = out.substr(0, offsets[a]) + text + out.substr(offsets[b]);
    }
    return out;
}

std::pair<std::vector<std::pair<bool, std::vector<std::string>>>, std::vector<json>>
source_templates(const json &row, json &learned) {
    if (!row.is_object() || !row.contains("qualified") || !row["qualified"].is_boolean() ||
        !row["qualified"].get<bool>() || row.value("scope", "") != "two_line_no_adjustments" ||
        row.value("goal", "") != "unknown_unit_price") {
        throw std::invalid_argument("Unqualified teaching source.");
    }
    std::string q = row.at("prompt").get<std::string>();
    if (row.value("source_id", "") != sha256_hex(q) ||
        row.value("teacher_id", "").empty() || !row.contains("evidence") ||
        !row["evidence"].is_array() || row["evidence"].empty()) {
        throw std::invalid_argument("Missing teaching provenance.");
    }
    std::vector<json> relations;
    auto currency = units_denominations(row);
    std::set<std::string> amount_markers;
    if (!currency.empty()) learned["denominations"] = currency;

    std::vector<std::tuple<int, int, std::string>> roles;
    auto q_u32 = utf8_to_u32(q);
    auto offsets = utf8_cp_offsets(q);

    static const std::vector<std::pair<std::string, std::string>> kScalars = {
        {"T", "total"}, {"K", "known_quantity"}, {"P", "known_unit_price"}, {"U", "unknown_quantity"}};
    for (const auto &[marker, name] : kScalars) {
        const json &field = row.at("ports").at(name);
        auto [a, b] = pr_check_span(q, field);
        if ((marker == "P" || marker == "T") && field.contains("unit_scale") &&
            !field.at("text").get<std::string>().starts_with("$")) {
            amount_markers.insert("@" + marker);
        }
        while (a < b && (q_u32[static_cast<size_t>(a)] == '$' ||
                         is_unicode_space_cp(q_u32[static_cast<size_t>(a)]))) {
            ++a;
        }
        if (a >= b) throw std::invalid_argument("Empty amount.");
        roles.emplace_back(a, b, "@" + marker);
    }
    static const std::vector<std::tuple<std::string, std::string, std::string>> kMentions = {
        {"A", "known", "quantity"},
        {"B", "unknown", "quantity"},
        {"C", "known", "unit_price"},
        {"D", "unknown", "goal"}};
    for (const auto &[marker, kind, where] : kMentions) {
        auto [a, b] = pr_check_span(q, row.at("items").at(kind).at(where));
        roles.emplace_back(a, b, "@" + marker);
    }
    for (const auto &[kind, where] :
         std::vector<std::pair<std::string, std::string>>{{"known", "unit_price"}, {"unknown", "goal"}}) {
        const json &pair = row.at("items").at(kind);
        std::string term = pair.at("quantity").at("text").get<std::string>();
        std::string reference = pair.at(where).at("text").get<std::string>();
        auto relationship = units_signed_reference(row, kind, term, reference);
        if (relationship.has_value()) {
            if (relationship->contains("container")) {
                auto [a, b] = pr_check_span(q, (*relationship)["container"]);
                roles.emplace_back(a, b, "@E");
                learned["container_links"] = json::array({(*relationship)["link"]});
            }
            if (relationship->contains("inflection")) {
                auto inf = (*relationship)["inflection"];
                learned["item_inflections"][inf[0].get<std::string>()] = inf[1].get<std::string>();
            }
            continue;
        }
        auto val = pr_item_relation(term, reference);
        if (!val.has_value()) val = pr_signed_head(row, kind, term, reference);
        if (val.has_value()) relations.push_back(*val);
        if (!pr_same_name(term, reference, json(relations))) {
            throw std::invalid_argument(
                "Item mentions disagree or have no licensed nominal relation.");
        }
    }
    if (row.contains("actors") && row["actors"].is_array()) {
        for (const auto &actor : row["actors"]) {
            if (!actor.is_object()) continue;
            std::string kind = actor.value("kind", "");
            if (kind != "buyer" && kind != "seller") continue;
            std::set<std::string> wits;
            if (actor.contains("witnesses") && actor["witnesses"].is_array()) {
                for (const auto &w : actor["witnesses"]) {
                    if (w.is_string()) wits.insert(w.get<std::string>());
                }
            }
            if (wits.size() < 2) continue;
            auto [a, b] = pr_check_span(q, actor);
            auto ats = pr_tokens(actor.at("text").get<std::string>());
            if (ats.empty() || ats.size() > 3) continue;
            roles.emplace_back(a, b, "@S" + kind);
        }
    }
    std::sort(roles.begin(), roles.end());
    std::vector<std::tuple<int, int, std::string>> assembled;
    for (const auto &[a, b, m] : roles) {
        if (!assembled.empty() && std::get<0>(assembled.back()) == a &&
            std::get<1>(assembled.back()) == b) {
            std::string cur = std::get<2>(assembled.back());
            std::set<std::string> pr = {m, cur};
            if (pr == std::set<std::string>{"@A", "@C"}) {
                std::get<2>(assembled.back()) = "@AC";
            } else if (pr == std::set<std::string>{"@B", "@D"}) {
                std::get<2>(assembled.back()) = "@BD";
            } else {
                throw std::invalid_argument("Contradictory roles on one span.");
            }
        } else {
            assembled.emplace_back(a, b, m);
        }
    }
    for (size_t i = 0; i + 1 < assembled.size(); ++i) {
        if (std::get<0>(assembled[i + 1]) < std::get<1>(assembled[i]))
            throw std::invalid_argument("Overlapping fields.");
    }
    int at = 0;
    std::vector<Token> tagged;
    for (const auto &[a, b, m] : assembled) {
        for (auto &t : pr_tokens(cp_slice(q, offsets, at, a))) tagged.push_back(std::move(t));
        if (amount_markers.count(m)) tagged.push_back({"$", 0, 0});
        tagged.push_back({m, 0, 0});
        at = b;
    }
    for (auto &t : pr_tokens(cp_slice(q, offsets, at, static_cast<int>(q_u32.size()))))
        tagged.push_back(std::move(t));

    std::vector<std::pair<bool, std::vector<std::string>>> parts;
    for (const auto &[ts, question] : pr_chunks(tagged)) {
        auto seq = pr_normalized(ts);
        bool has_at = false;
        for (const auto &x : seq) {
            if (!x.empty() && x[0] == '@') {
                has_at = true;
                break;
            }
        }
        if (!has_at) throw std::invalid_argument("Unsupported independent background statement.");
        std::map<int, int> local;
        std::vector<std::string> canon;
        for (std::string w : seq) {
            int side = -1;
            if (w == "@A" || w == "@K" || w == "@AC") side = 0;
            else if (w == "@B" || w == "@U" || w == "@BD") side = 1;
            if (side >= 0) {
                auto it = local.find(side);
                int idx = 0;
                if (it == local.end()) {
                    idx = static_cast<int>(local.size());
                    local[side] = idx;
                } else {
                    idx = it->second;
                }
                std::string alias = (w == "@AC") ? "C" : (w == "@BD" ? "D" : "");
                w = ((w == "@K" || w == "@U") ? "@Q" : "@I") + std::to_string(idx) + alias;
            }
            canon.push_back(std::move(w));
        }
        for (size_t idx = 0; idx < local.size(); ++idx) {
            std::string qm = "@Q" + std::to_string(idx);
            std::string im = "@I" + std::to_string(idx);
            bool has_q = std::find(canon.begin(), canon.end(), qm) != canon.end();
            bool has_i = false;
            for (const auto &x : canon) {
                if (x.starts_with(im)) {
                    has_i = true;
                    break;
                }
            }
            if (has_q != has_i)
                throw std::invalid_argument("Quantity and item occupy separate sentences.");
        }
        parts.emplace_back(question, std::move(canon));
    }
    return {std::move(parts), std::move(relations)};
}

} // namespace

PurchaseReader::PurchaseReader(const json &model) : model_(model) {
    using GroupKey = std::pair<bool, std::vector<std::string>>;
    std::map<GroupKey, std::vector<std::pair<std::string, std::vector<std::vector<std::string>>>>>
        groups;
    std::vector<GroupKey> group_order;
    for (const auto &row : model_.at("sentences")) {
        std::string sid = row[0].get<std::string>();
        bool question = row[1].get<bool>();
        auto seq = row[2].get<std::vector<std::string>>();
        auto [fields, segments] = bridges(seq);
        GroupKey gk = {question, fields};
        if (!groups.count(gk)) group_order.push_back(gk);
        groups[gk].emplace_back(sid, segments);
        for (const auto &gap : segments) {
            for (const auto &tok : gap) grammar_.insert(tok);
        }
    }
    for (const auto &gk : group_order) {
        const auto &[question, fields] = gk;
        const auto &items = groups.at(gk);
        PatternGroup pg;
        pg.fields = fields;
        pg.choices.resize(fields.size() + 1);
        std::vector<std::vector<std::pair<std::vector<std::string>, std::string>>> orig_order(
            fields.size() + 1);
        for (const auto &[sid, gaps] : items) {
            for (size_t i = 0; i < gaps.size(); ++i) {
                if (!pg.choices[i].count(gaps[i])) {
                    pg.choices[i][gaps[i]] = {sid};
                    orig_order[i].emplace_back(gaps[i], sid);
                }
            }
        }
        for (size_t gi = 0; gi < pg.choices.size(); ++gi) {
            const auto &original = orig_order[gi];
            if (original.size() > 48) continue;
            for (size_t j = 0; j < original.size(); ++j) {
                const auto &[left, lid] = original[j];
                for (size_t k = j + 1; k < original.size(); ++k) {
                    const auto &[right, rid] = original[k];
                    if (lid == rid || left.empty() || right.empty()) continue;
                    for (const auto &blk : sequence_matching_blocks(left, right)) {
                        if (blk.size < 1 || blk.a == 0 || blk.b == 0 ||
                            blk.a + blk.size >= left.size() || blk.b + blk.size >= right.size())
                            continue;
                        std::vector<std::string> one(
                            left.begin(), left.begin() + static_cast<ptrdiff_t>(blk.a + blk.size));
                        one.insert(one.end(),
                                   right.begin() + static_cast<ptrdiff_t>(blk.b + blk.size),
                                   right.end());
                        std::vector<std::string> two(
                            right.begin(),
                            right.begin() + static_cast<ptrdiff_t>(blk.b + blk.size));
                        two.insert(two.end(),
                                   left.begin() + static_cast<ptrdiff_t>(blk.a + blk.size),
                                   left.end());
                        pg.choices[gi].try_emplace(std::move(one), std::vector<std::string>{lid, rid});
                        pg.choices[gi].try_emplace(std::move(two), std::vector<std::string>{lid, rid});
                    }
                }
            }
        }
        patterns_[question].push_back(std::move(pg));
    }
    relations_ = model_.contains("relations") ? model_["relations"] : json::array();
    if (!from_hex(model_.at("code").get<std::string>(), code_))
        throw std::invalid_argument("Invalid hex code in purchase model");
    operand_order_ = model_.at("operand_order").get<std::vector<std::string>>();
    if (model_.contains("denominations") && model_["denominations"].is_object()) {
        for (auto it = model_["denominations"].begin(); it != model_["denominations"].end(); ++it) {
            denominations_[it.key()] = it.value().get<int>();
        }
    }
    if (model_.contains("actors_exact") && model_["actors_exact"].is_array()) {
        for (const auto &raw : model_["actors_exact"]) {
            actor_mentions_.insert(pr_normalized(pr_tokens(raw.get<std::string>())));
        }
    }
    if (model_.contains("actors_nouns") && model_["actors_nouns"].is_array()) {
        for (const auto &a : model_["actors_nouns"]) actors_nouns_.insert(a.get<std::string>());
    }
    if (model_.contains("container_links") && model_["container_links"].is_array()) {
        for (const auto &link : model_["container_links"]) {
            container_links_.push_back(link.get<std::vector<std::string>>());
        }
    }
    if (model_.contains("buyer_types") && model_["buyer_types"].is_object() &&
        !model_["buyer_types"].empty()) {
        buyer_types_ = std::make_unique<BuyerTypes>(model_);
    }
    if (model_.contains("semantics") && model_["semantics"].is_object() &&
        !model_["semantics"].empty()) {
        semantics_ = std::make_unique<PurchaseVocabulary>(model_);
    }
    if (model_.value("fact_chart", false)) {
        chart_ = std::make_unique<FactChart>(model_);
    }
}

PurchaseReader::~PurchaseReader() = default;

std::vector<Token> PurchaseReader::tokenize(std::string_view prompt) const {
    return units_normalize_money(pr_tokens(prompt), prompt, denominations_);
}

std::vector<std::pair<std::string, json>> PurchaseReader::measures(std::string_view prompt) const {
    return units_measures(tokenize(prompt), prompt);
}

bool PurchaseReader::compatible_item(std::string_view name, std::string_view reference,
                                     const std::optional<std::string> &container) const {
    return units_matches(name, reference, container, model_);
}

bool PurchaseReader::accept_item(const std::vector<Token> &ts) const {
    if (ts.empty() || ts.size() > 5) return false;
    auto words = pr_normalized(ts);
    const auto &num_words = grounding_words_0_99();
    for (const auto &v : words) {
        if (!is_ascii_str(v) || !is_ascii_alpha(v) || v.size() > 40 || num_words.count(v))
            return false;
    }
    std::map<size_t, std::string> fixed;
    if (relations_.is_array()) {
        for (const auto &rel : relations_) {
            if (static_cast<size_t>(rel[0].get<int>()) == words.size()) {
                for (auto it = rel[2].begin(); it != rel[2].end(); ++it) {
                    fixed[static_cast<size_t>(std::stoi(it.key()))] = it.value().get<std::string>();
                }
            }
        }
    }
    for (const auto &link : container_links_) {
        if (link.empty() || words.size() <= link.size() + 1) continue;
        for (size_t i = 1; i < words.size() - link.size(); ++i) {
            if (std::equal(link.begin(), link.end(), words.begin() + static_cast<ptrdiff_t>(i))) {
                for (size_t j = 0; j < link.size(); ++j) fixed[i + j] = link[j];
            }
        }
    }
    for (size_t i = 0; i < words.size(); ++i) {
        if (grammar_.count(words[i])) {
            auto fit = fixed.find(i);
            if (fit == fixed.end() || fit->second != words[i]) return false;
        }
    }
    return true;
}

bool PurchaseReader::accept_actor(const std::vector<Token> &atoms, std::string_view prompt) const {
    if (atoms.empty()) return false;
    auto offsets = utf8_cp_offsets(prompt);
    std::vector<std::string> originals, lower;
    originals.reserve(atoms.size());
    lower.reserve(atoms.size());
    for (const auto &t : atoms) {
        std::string orig = cp_slice(prompt, offsets, t.start, t.end);
        std::string lw = ascii_lower(orig);
        if (!is_unicode_alpha_str(lw) || actor_banned_words().count(lw)) return false;
        originals.push_back(std::move(orig));
        lower.push_back(std::move(lw));
    }
    if (actor_mentions_.count(lower)) return true;
    if (lower.size() == 1) {
        static const std::regex kProper(R"(^[A-Z][a-z]{1,24}$)");
        return std::regex_match(originals[0], kProper) && !grammar_.count(lower[0]) &&
               !single_actor_excluded().count(lower[0]);
    }
    if (lower.size() >= 2 && lower.size() <= 3 &&
        (lower[0] == "the" || lower[0] == "a" || lower[0] == "an")) {
        std::vector<std::string> rest(lower.begin() + 1, lower.end());
        return actors_nouns_.count(join_vec(rest, " ")) > 0;
    }
    return false;
}

std::vector<FactCandidate> PurchaseReader::parse_sentence_prefix(const std::vector<Token> &ts,
                                                                 bool question,
                                                                 std::string_view prompt) const {
    auto seq = pr_normalized(ts);
    auto offsets = utf8_cp_offsets(prompt);
    std::vector<FactCandidate> out;
    auto pit = patterns_.find(question);
    if (pit == patterns_.end()) return out;
    const size_t n = ts.size();
    for (const auto &pg : pit->second) {
        std::function<void(size_t, size_t, std::map<std::string, json>, std::vector<std::string>)>
            step = [&](size_t i, size_t pos, std::map<std::string, json> bindings,
                       std::vector<std::string> proofs) {
                for (const auto &[gap, witnesses] : pg.choices[i]) {
                    size_t begin = pos + gap.size();
                    if (begin > n) continue;
                    if (!std::equal(gap.begin(), gap.end(),
                                    seq.begin() + static_cast<ptrdiff_t>(pos)))
                        continue;
                    std::vector<std::string> next_proofs = proofs;
                    next_proofs.insert(next_proofs.end(), witnesses.begin(), witnesses.end());
                    if (i == pg.fields.size()) {
                        auto fin = bindings;
                        if (!fin.count("Sbuyer") && !seq.empty() &&
                            (seq[0] == "i" || seq[0] == "we")) {
                            bool has_order = false;
                            for (const auto &[k, _] : fin) {
                                if (k == "T" || (!k.empty() && k[0] == 'Q')) {
                                    has_order = true;
                                    break;
                                }
                            }
                            if (has_order) {
                                fin["Sbuyer"] = pr_fragment({ts[0]}, prompt, offsets);
                            }
                        }
                        out.push_back({static_cast<int>(begin), std::move(fin), std::move(next_proofs)});
                        continue;
                    }
                    std::string marker = pg.fields[i].substr(1);
                    if (begin >= n) continue;
                    if (!marker.empty() && marker[0] == 'S') {
                        size_t emax = std::min(n, begin + 3);
                        for (size_t end = begin + 1; end <= emax; ++end) {
                            std::vector<Token> atoms(ts.begin() + static_cast<ptrdiff_t>(begin),
                                                     ts.begin() + static_cast<ptrdiff_t>(end));
                            bool accepted = accept_actor(atoms, prompt);
                            std::optional<json> typed;
                            if (!accepted && buyer_types_ && marker == "Sbuyer" && begin == 0) {
                                std::vector<std::string> tail(
                                    seq.begin() + static_cast<ptrdiff_t>(end), seq.end());
                                typed = buyer_types_->recognize(atoms, tail, prompt);
                            }
                            if (accepted || typed.has_value()) {
                                json actor = pr_fragment(atoms, prompt, offsets);
                                if (typed.has_value()) actor["buyer_type"] = *typed;
                                auto prev = bindings.find(marker);
                                if (prev != bindings.end() &&
                                    utf8_casefold(actor["text"].get<std::string>()) !=
                                        utf8_casefold(prev->second["text"].get<std::string>()))
                                    continue;
                                auto nxt = bindings;
                                nxt[marker] = std::move(actor);
                                step(i + 1, end, std::move(nxt), next_proofs);
                            }
                        }
                    } else if ((!marker.empty() && marker[0] == 'I') || marker == "C" ||
                               marker == "D" || marker == "E") {
                        size_t emax = std::min(n, begin + 5);
                        for (size_t end = begin + 1; end <= emax; ++end) {
                            std::vector<Token> atoms(ts.begin() + static_cast<ptrdiff_t>(begin),
                                                     ts.begin() + static_cast<ptrdiff_t>(end));
                            if (!accept_item(atoms)) continue;
                            json span = pr_fragment(atoms, prompt, offsets);
                            auto nxt = bindings;
                            std::string key =
                                (!marker.empty() && marker[0] == 'I') ? marker.substr(0, 2) : marker;
                            nxt[key] = span;
                            if (!marker.empty() && marker[0] == 'I' && marker.size() == 3) {
                                nxt[marker.substr(2, 1)] = span;
                            }
                            step(i + 1, end, std::move(nxt), next_proofs);
                        }
                    } else {
                        bool quantity = !marker.empty() && marker[0] == 'Q';
                        size_t emax = std::min(n, begin + (quantity ? 3u : 1u));
                        for (size_t end = begin + 1; end <= emax; ++end) {
                            std::vector<Token> sub(ts.begin() + static_cast<ptrdiff_t>(begin),
                                                   ts.begin() + static_cast<ptrdiff_t>(end));
                            json span = pr_fragment(sub, prompt, offsets);
                            NumVal val = pr_number_value(
                                quantity ? span["text"].get<std::string>() : ts[begin].text,
                                quantity);
                            if (!val.ok) continue;
                            Rat r = val.is_int ? Rat(val.int_val) : Rat::parse(val.str_val);
                            if (!r.is_pos()) continue;
                            if (!quantity && begin > 0 && ts[begin - 1].text == "$") {
                                std::vector<Token> sub_m(
                                    ts.begin() + static_cast<ptrdiff_t>(begin - 1),
                                    ts.begin() + static_cast<ptrdiff_t>(end));
                                span = pr_fragment(sub_m, prompt, offsets);
                            }
                            if (val.is_int) span["value"] = val.int_val;
                            else span["value"] = val.str_val;
                            auto nxt = bindings;
                            nxt[marker] = std::move(span);
                            step(i + 1, end, std::move(nxt), next_proofs);
                        }
                    }
                }
            };
        step(0, 0, {}, {});
    }
    return out;
}

std::vector<SentenceParse> PurchaseReader::parse_sentence(const std::vector<Token> &ts,
                                                          bool question,
                                                          std::string_view prompt) const {
    auto all = parse_sentence_prefix(ts, question, prompt);
    std::vector<SentenceParse> out;
    int n = static_cast<int>(ts.size());
    for (auto &fc : all) {
        if (fc.end == n) {
            out.push_back({std::move(fc.fields), std::move(fc.proofs)});
        }
    }
    return out;
}

std::optional<RoleResult> PurchaseReader::join_choices(
    const std::vector<std::vector<SentenceParse>> &choices, bool evaluate) const {
    using Sig = std::vector<std::pair<int, int>>;
    std::map<Sig, RoleResult> out;
    std::set<Sig> assignments;

    std::function<void(size_t, std::map<std::string, json>, std::vector<std::pair<json, json>>,
                       std::vector<std::string>, std::map<std::string, json>)>
        combine = [&](size_t i, std::map<std::string, json> facts,
                      std::vector<std::pair<json, json>> lines, std::vector<std::string> proofs,
                      std::map<std::string, json> actors) {
            if (i == choices.size()) {
                std::set<std::string> keys;
                for (const auto &[k, _] : facts) {
                    if (k != "E") keys.insert(k);
                }
                if (keys != std::set<std::string>{"P", "T", "C", "D"} || lines.size() != 2) return;
                std::optional<std::string> package;
                if (facts.count("E")) package = facts["E"]["text"].get<std::string>();
                std::vector<size_t> known, unknown;
                for (size_t li = 0; li < lines.size(); ++li) {
                    if (compatible_item(lines[li].second["text"].get<std::string>(),
                                        facts["C"]["text"].get<std::string>(), package))
                        known.push_back(li);
                    if (compatible_item(lines[li].second["text"].get<std::string>(),
                                        facts["D"]["text"].get<std::string>()))
                        unknown.push_back(li);
                }
                if (known.size() != 1 || unknown.size() != 1 || known[0] == unknown[0]) return;
                const auto &k = lines[known[0]];
                const auto &u = lines[unknown[0]];
                json ports = {
                    {"total", facts["T"]},
                    {"known_unit_price", facts["P"]},
                    {"known_quantity", k.first},
                    {"unknown_quantity", u.first},
                };
                json items = {
                    {"known", {{"quantity", k.second}, {"unit_price", facts["C"]}}},
                    {"unknown", {{"quantity", u.second}, {"goal", facts["D"]}}},
                };
                Sig result;
                for (const char *n : kLogicalPorts) {
                    result.emplace_back(ports[n]["start"].get<int>(), ports[n]["end"].get<int>());
                }
                // Match Python iteration order: items.values() -> known (quantity, unit_price), unknown (quantity, goal)
                result.emplace_back(k.second["start"].get<int>(), k.second["end"].get<int>());
                result.emplace_back(facts["C"]["start"].get<int>(), facts["C"]["end"].get<int>());
                result.emplace_back(u.second["start"].get<int>(), u.second["end"].get<int>());
                result.emplace_back(facts["D"]["start"].get<int>(), facts["D"]["end"].get<int>());
                if (package.has_value()) {
                    result.emplace_back(facts["E"]["start"].get<int>(), facts["E"]["end"].get<int>());
                }
                assignments.insert(result);
                std::vector<Rat> values;
                values.reserve(operand_order_.size());
                if(evaluate) for (const auto &n : operand_order_) values.push_back(Rat::from_json(ports[n]["value"]));
                Rat cents_r = evaluate ? Rat(100) * receipt_run_postfix(code_, values) : Rat(0);
                if (!cents_r.is_int() || cents_r.is_neg()) return;
                int64_t cents = cents_r.to_int64();
                std::set<std::string> uniq_proofs(proofs.begin(), proofs.end());
                json binding = {
                    {"kind", "learned_purchase_roles"},
                    {"ports", std::move(ports)},
                    {"items", std::move(items)},
                    {"source_ids", std::vector<std::string>(uniq_proofs.begin(), uniq_proofs.end())},
                    {"target", facts["D"]["text"]},
                    {"cents", cents},
                    {"operand_order", operand_order_},
                    {"graph_contract_id", contract_id_cpp(model_.at("graph_key"))},
                    {"postfix", model_.at("code")},
                };
                if (!evaluate) binding.erase("cents");
                if (package.has_value()) binding["price_unit"] = facts["E"];
                auto bit = actors.find("Sbuyer");
                if (bit != actors.end() && bit->second.contains("buyer_type")) {
                    json bt = bit->second["buyer_type"];
                    bt["subject"] = bit->second["text"];
                    bt["start"] = bit->second["start"];
                    bt["end"] = bit->second["end"];
                    binding["buyer_type"] = std::move(bt);
                }
                out[result] = RoleResult{cents, std::move(binding)};
                return;
            }
            for (const auto &sp : choices[i]) {
                bool actor_clash = false;
                auto current = actors;
                for (const auto &[k, v] : sp.fields) {
                    if (!k.empty() && k[0] == 'S') {
                        auto ait = actors.find(k);
                        if (ait != actors.end() &&
                            utf8_casefold(ait->second["text"].get<std::string>()) !=
                                utf8_casefold(v["text"].get<std::string>())) {
                            actor_clash = true;
                            break;
                        }
                        current[k] = v;
                    }
                }
                if (actor_clash) continue;
                auto nxt_facts = facts;
                bool fact_clash = false;
                for (const char *bk : {"P", "T", "C", "D", "E"}) {
                    auto fit = sp.fields.find(bk);
                    if (fit != sp.fields.end()) {
                        if (facts.count(bk)) {
                            fact_clash = true;
                            break;
                        }
                        nxt_facts[bk] = fit->second;
                    }
                }
                if (fact_clash) continue;
                auto nxt_lines = lines;
                for (int j = 0; j < 2; ++j) {
                    std::string qk = "Q" + std::to_string(j);
                    std::string ik = "I" + std::to_string(j);
                    auto qit = sp.fields.find(qk);
                    auto iit = sp.fields.find(ik);
                    if (qit != sp.fields.end() && iit != sp.fields.end()) {
                        nxt_lines.emplace_back(qit->second, iit->second);
                    }
                }
                if (nxt_lines.size() > 2) continue;
                auto nxt_proofs = proofs;
                nxt_proofs.insert(nxt_proofs.end(), sp.proofs.begin(), sp.proofs.end());
                combine(i + 1, std::move(nxt_facts), std::move(nxt_lines), std::move(nxt_proofs),
                        std::move(current));
            }
        };

    combine(0, {}, {}, {}, {});
    if (assignments.size() == 1 && out.size() == 1) return out.begin()->second;
    return std::nullopt;
}

std::optional<RoleResult> PurchaseReader::read(std::string_view prompt) const {
    int cp_len = utf8_cp_len(prompt);
    if (cp_len < 10 || cp_len > 1000) return std::nullopt;
    auto ts = tokenize(prompt);
    if (static_cast<int>(ts.size()) > max_tokens_) return std::nullopt;
    auto sections = pr_chunks(ts);
    if (sections.empty() || sections.size() > 8) return std::nullopt;
    if (buyer_types_ && !buyer_types_->subjects_agree(*this, sections, prompt)) return std::nullopt;

    std::vector<std::vector<SentenceParse>> choices;
    choices.reserve(sections.size());
    bool all_ok = true;
    for (const auto &[sent, flag] : sections) {
        auto parsed = parse_sentence(sent, flag, prompt);
        if (parsed.empty()) all_ok = false;
        choices.push_back(std::move(parsed));
    }
    if (!all_ok && chart_) {
        all_ok = true;
        for (size_t i = 0; i < sections.size(); ++i) {
            if (choices[i].empty()) {
                choices[i] = chart_->parse(sections[i].first, sections[i].second, prompt);
            }
            if (choices[i].empty()) all_ok = false;
        }
    }
    if (all_ok) return join_choices(choices);
    if (!semantics_) return std::nullopt;

    auto candidates = semantics_propose(*this, *semantics_, prompt);
    if (candidates.empty()) return std::nullopt;
    std::map<std::tuple<std::string, int, int>, Rat> meas_map;
    for (const auto &[kind, item] : units_measures(ts, prompt)) {
        auto [a, b] = pr_check_span(prompt, item);
        meas_map[{kind, a, b}] = Rat::from_json(item.at("value"));
    }
    std::vector<SentenceParse> valid;
    static const std::vector<std::string> kReqFields = {"Q0", "I0", "Q1", "I1", "C", "D", "P", "T"};
    static const std::vector<std::pair<std::string, std::string>> kNumeric = {
        {"Q0", "quantity"}, {"Q1", "quantity"}, {"P", "money"}, {"T", "money"}};
    for (auto &cand : candidates) {
        bool has_all = true;
        for (const auto &k : kReqFields) {
            if (!cand.fields.count(k)) {
                has_all = false;
                break;
            }
        }
        if (!has_all) continue;
        std::map<std::string, std::pair<int, int>> spans;
        try {
            for (const auto &[name, span] : cand.fields) spans[name] = pr_check_span(prompt, span);
        } catch (...) {
            continue;
        }
        std::set<std::pair<int, int>> num_spans;
        for (const auto &[k, _] : kNumeric) num_spans.insert(spans[k]);
        if (num_spans.size() != 4) continue;
        bool meas_ok = true;
        for (const auto &[k, kind] : kNumeric) {
            auto [a, b] = spans[k];
            auto mit = meas_map.find({kind, a, b});
            if (mit == meas_map.end() || mit->second != Rat::from_json(cand.fields[k]["value"])) {
                meas_ok = false;
                break;
            }
        }
        if (!meas_ok) continue;
        valid.push_back(std::move(cand));
    }
    auto result = join_choices({valid});
    if (result.has_value()) {
        result->binding["reader"] = "semantic_relations";
        result->binding["semantic_relations"] = true;
    }
    return result;
}

json purchase_roles_key(int generation) {
    return json{
        {"domain", "basic_economics"},
        {"operation", "bind_two_item_receipt_roles"},
        {"policy", kPurchaseRolesVersion},
        {"generation", generation},
    };
}

std::shared_ptr<const PurchaseReader> purchase_roles_decode(std::string_view payload) {
    static std::mutex g_cache_mu;
    static std::list<std::pair<std::string, std::shared_ptr<const PurchaseReader>>> g_cache;
    {
        std::lock_guard<std::mutex> lk(g_cache_mu);
        for (auto it = g_cache.begin(); it != g_cache.end(); ++it) {
            if (it->first == payload) {
                g_cache.splice(g_cache.begin(), g_cache, it);
                return it->second;
            }
        }
    }
    if (!is_ascii_str(payload) || payload.size() > 2250000)
        throw std::invalid_argument("Invalid purchase-role envelope");
    auto comp = b85_decode(payload);
    auto raw = zlib_decompress_exact(comp.data(), comp.size(), 1800000);
    json m = json::parse(raw.begin(), raw.end());
    if (!m.is_object() || !m.contains("graph_key") || !m["graph_key"].is_object() ||
        !m.contains("dependency") || !m["dependency"].is_string() ||
        !is_hex64(m["dependency"].get<std::string>()) || !m.contains("code") ||
        !m["code"].is_string() || m["code"].get<std::string>().size() != 14 ||
        !m.contains("operand_order") || !m["operand_order"].is_array() ||
        !m.contains("sentences") || !m["sentences"].is_array() || m["sentences"].size() > 15000 ||
        !m.contains("relations") || !m["relations"].is_array()) {
        throw std::invalid_argument("Invalid purchase-role fields");
    }
    auto ord = m["operand_order"].get<std::vector<std::string>>();
    std::sort(ord.begin(), ord.end());
    std::vector<std::string> phys(std::begin(kPhysicalPorts), std::end(kPhysicalPorts));
    std::sort(phys.begin(), phys.end());
    if (ord != phys) throw std::invalid_argument("Invalid purchase-role fields");

    static const std::regex kQRe(R"(^@Q[01]$)");
    static const std::regex kIRe(R"(^@I[01][CD]?$)");
    static const std::regex kMRe(R"(^@(?:[TCDPE]|Q[01]|I[01][CD]?|Sbuyer|Sseller)$)");
    for (const auto &row : m["sentences"]) {
        if (!row.is_array() || row.size() != 3 || !row[0].is_string() || !row[1].is_boolean() ||
            !row[2].is_array() || row[2].empty() || row[2].size() > 170) {
            throw std::invalid_argument("Invalid purchase-role construction");
        }
        std::vector<std::string> markers;
        std::set<char> q_ids, i_ids;
        std::vector<std::string> distinct;
        std::set<std::string> distinct_set;
        for (const auto &x : row[2]) {
            if (!x.is_string()) throw std::invalid_argument("Invalid purchase-role construction");
            const std::string &s = x.get_ref<const std::string &>();
            if (!s.empty() && s[0] == '@') {
                if (!std::regex_match(s, kMRe))
                    throw std::invalid_argument("Unclosed purchase-role construction");
                markers.push_back(s);
                if (std::regex_match(s, kQRe)) q_ids.insert(s.back());
                if (std::regex_match(s, kIRe)) i_ids.insert(s[2]);
                if (!s.starts_with("@S")) {
                    distinct.push_back(s);
                    distinct_set.insert(s);
                }
            }
        }
        if (markers.empty() || distinct.size() != distinct_set.size() || q_ids != i_ids)
            throw std::invalid_argument("Unclosed purchase-role construction");
    }
    for (const auto &rel : m["relations"]) {
        if (!rel.is_array() || rel.size() != 3 || !rel[0].is_number_integer() ||
            rel[0].is_boolean() || !rel[1].is_array() || !rel[2].is_object())
            throw std::invalid_argument("Invalid named-item relationship");
        int n = rel[0].get<int>();
        if (n < 1 || n > 5) throw std::invalid_argument("Invalid named-item relationship");
        for (const auto &idx : rel[1]) {
            if (!idx.is_number_integer() || idx.is_boolean() || idx.get<int>() < 0 ||
                idx.get<int>() >= n)
                throw std::invalid_argument("Invalid named-item relationship");
        }
        for (auto it = rel[2].begin(); it != rel[2].end(); ++it) {
            if (!is_ascii_digits(it.key()) || std::stoi(it.key()) >= n || !it.value().is_string())
                throw std::invalid_argument("Invalid named-item relationship");
        }
    }
    auto is_str_list = [](const json &v) {
        if (!v.is_array()) return false;
        for (const auto &x : v) {
            if (!x.is_string()) return false;
        }
        return true;
    };
    for (const char *tbl : {"actors_exact", "actors_nouns"}) {
        if (m.contains(tbl) && !is_str_list(m[tbl]))
            throw std::invalid_argument("Invalid actor evidence");
    }
    if (m.contains("operators")) {
        if (!m["operators"].is_array()) throw std::invalid_argument("Invalid operator set");
        for (const auto &op : m["operators"]) {
            if (!op.is_object() || !op.contains("role") || !op["role"].is_string() ||
                !op.contains("text") || !op["text"].is_string() || !op.contains("slots") ||
                !op["slots"].is_object() || !op.contains("anchors") || !is_str_list(op["anchors"]) ||
                !op.contains("evidence") || !is_str_list(op["evidence"]))
                throw std::invalid_argument("Invalid operator evidence");
            std::string role = op["role"].get<std::string>();
            if (role != "unit" && role != "goal" && role != "total")
                throw std::invalid_argument("Invalid operator evidence");
            for (auto it = op["slots"].begin(); it != op["slots"].end(); ++it) {
                if (!it.value().is_string()) throw std::invalid_argument("Invalid operator evidence");
            }
        }
    }
    if (m.contains("verified_price_terms")) {
        if (!m["verified_price_terms"].is_object())
            throw std::invalid_argument("Invalid price terms");
        const auto &terms = m["verified_price_terms"];
        for (const auto &[fam, req] :
             std::vector<std::pair<std::string, std::vector<std::string>>>{
                 {"properties", {"term"}}, {"selectors", {"individual", "collective"}}}) {
            if (!terms.contains(fam)) continue;
            if (!terms[fam].is_array())
                throw std::invalid_argument("Invalid signed price-term evidence");
            for (const auto &r : terms[fam]) {
                if (!r.is_object() || !r.contains("evidence") || !is_str_list(r["evidence"]))
                    throw std::invalid_argument("Invalid signed price-term evidence");
                for (const auto &k : req) {
                    if (!r.contains(k) || !r[k].is_string())
                        throw std::invalid_argument("Invalid signed price-term evidence");
                }
            }
        }
    }
    if (m.contains("item_inflections")) {
        if (!m["item_inflections"].is_object())
            throw std::invalid_argument("Malformed receipt units or nominal references.");
        for (auto it = m["item_inflections"].begin(); it != m["item_inflections"].end(); ++it) {
            if (!is_unicode_alpha_str(it.key()) || !it.value().is_string() ||
                !is_unicode_alpha_str(it.value().get<std::string>()))
                throw std::invalid_argument("Malformed receipt units or nominal references.");
        }
    }
    if (m.contains("denominations")) {
        if (!m["denominations"].is_object())
            throw std::invalid_argument("Malformed receipt units or nominal references.");
        for (auto it = m["denominations"].begin(); it != m["denominations"].end(); ++it) {
            if (!is_unicode_alpha_str(it.key()) || !it.value().is_number_integer() ||
                it.value().is_boolean() || (it.value().get<int>() != 1 && it.value().get<int>() != 100))
                throw std::invalid_argument("Malformed receipt units or nominal references.");
        }
    }
    if (m.contains("container_links")) {
        if (!m["container_links"].is_array())
            throw std::invalid_argument("Malformed receipt units or nominal references.");
        for (const auto &seq : m["container_links"]) {
            if (!is_str_list(seq) || seq.empty() || seq.size() > 2)
                throw std::invalid_argument("Malformed receipt units or nominal references.");
        }
    }
    auto reader = std::make_shared<const PurchaseReader>(m);
    {
        std::lock_guard<std::mutex> lk(g_cache_mu);
        g_cache.emplace_front(std::string(payload), reader);
        while (g_cache.size() > 4) g_cache.pop_back();
    }
    return reader;
}

std::optional<std::pair<int, std::string>> purchase_roles_latest(anpm_store *store) {
    int i = 0;
    std::optional<std::pair<int, std::string>> last;
    while (true) {
        auto row = store_lookup_execution(store, purchase_roles_key(i));
        if (!row.has_value()) return last;
        if (!row->is_object()) throw std::invalid_argument("Invalid purchase-role generation");
        if (!row->contains("program") || (*row)["program"].is_null() ||
            ((*row)["program"].is_array() && (*row)["program"].empty()))
            return last;
        const auto &p = (*row)["program"];
        if (!p.is_array() || p.size() != 2 || !p[0].is_string() ||
            p[0].get<std::string>() != kPurchaseRolesVersion || !p[1].is_string()) {
            throw std::invalid_argument("Invalid purchase-role generation");
        }
        last = {i, p[1].get<std::string>()};
        ++i;
    }
}

std::optional<RoleResult> purchase_roles_lookup_cpp(const fs::path &store_dir,
                                                    std::string_view prompt) {
    if (utf8_cp_len(prompt) > 1000) return std::nullopt;
    try {
        StoreGuard sg(store_dir);
        auto active = purchase_roles_latest(sg.handle);
        if (!active.has_value()) return std::nullopt;
        auto [gen, payload] = *active;
        auto reader = purchase_roles_decode(payload);
        const json &dependency = reader->model().at("graph_key");
        auto numerical = check_graph(sg.handle, dependency);
        Bytes rcode;
        from_hex(reader->model().at("code").get<std::string>(), rcode);
        auto rord = reader->model().at("operand_order").get<std::vector<std::string>>();
        if (!numerical.has_value() || numerical->code != rcode || numerical->operand_order != rord)
            return std::nullopt;
        auto rec = store_lookup_execution(sg.handle, dependency);
        if (!rec.has_value() || !rec->contains("program") || !(*rec)["program"].is_array() ||
            (*rec)["program"].size() != 2 || !(*rec)["program"][1].is_string())
            return std::nullopt;
        if (sha256_hex((*rec)["program"][1].get<std::string>()) !=
            reader->model().at("dependency").get<std::string>())
            return std::nullopt;
        auto out = reader->read(prompt);
        if (out.has_value()) {
            out->binding["generation"] = gen;
            out->binding["rule_id"] = contract_id_cpp(purchase_roles_key(gen));
        }
        return out;
    } catch (...) {
        return std::nullopt;
    }
}

namespace {

json snapshot_extensions(const fs::path &store_dir, const TeacherClient &tc) {
    json ext = json::object();
    std::error_code ec;
    fs::path sel = selectors_folder(store_dir, tc) / "verified.json";
    if (fs::exists(sel, ec)) ext["verified_price_terms"] = read_json_file(sel);
    fs::path opf = operator_lessons_folder(store_dir, tc) / "qualified.json";
    if (fs::exists(opf, ec)) {
        json ops = json::array();
        for (const auto &rec : read_json_file(opf)) {
            if (rec.is_object() && rec.contains("qualified") && rec["qualified"].is_boolean() &&
                rec["qualified"].get<bool>()) {
                ops.push_back(json{
                    {"role", rec.at("role")},
                    {"text", rec.at("text")},
                    {"slots", rec.at("slots")},
                    {"anchors", rec.at("anchors")},
                    {"qualified", true},
                    {"evidence", rec.at("evidence")},
                });
            }
        }
        ext["operators"] = std::move(ops);
    }
    fs::path ver = denominations_folder(store_dir, tc) / "verified.json";
    if (fs::is_regular_file(ver, ec)) {
        json table = read_json_file(ver);
        json denoms = json::object();
        for (auto it = table.begin(); it != table.end(); ++it) {
            int sc = it.value().value("scale", 0);
            std::set<std::string> ev;
            if (it.value().contains("evidence") && it.value()["evidence"].is_array()) {
                for (const auto &x : it.value()["evidence"]) {
                    if (x.is_string()) ev.insert(x.get<std::string>());
                }
            }
            if ((sc == 1 || sc == 100) && ev.size() >= 4) denoms[it.key()] = sc;
        }
        ext["denominations"] = std::move(denoms);
    }
    fs::path sem_f = relation_teacher_directory(store_dir, tc) / "compiled.json";
    if (fs::is_regular_file(sem_f, ec)) ext["semantics"] = read_json_file(sem_f);
    return ext;
}

std::pair<std::optional<json>, json> compile_model(anpm_store *store,
                                                   const std::vector<json> &rows,
                                                   const std::optional<json> &graph_key,
                                                   const std::optional<json> &prior,
                                                   const json &extensions) {
    std::vector<json> qualified;
    std::set<std::string> keys;
    for (const auto &r : rows) {
        if (r.is_object() && r.contains("qualified") && r["qualified"].is_boolean() &&
            r["qualified"].get<bool>()) {
            qualified.push_back(r);
            if (r.contains("graph_key") && r["graph_key"].is_object() && !r["graph_key"].empty())
                keys.insert(canonical_json(r["graph_key"]));
        }
    }
    if (graph_key.has_value() && !graph_key->is_null()) keys.insert(canonical_json(*graph_key));
    if (prior.has_value()) keys.insert(canonical_json(prior->at("graph_key")));
    if (keys.empty()) {
        for (const auto &r : store_records(store, false)) {
            if (r.contains("contract") && r["contract"].is_object() &&
                r["contract"].value("operation", "") == "solve_two_item_receipt") {
                keys.insert(canonical_json(r["contract"]));
            }
        }
    }
    if (keys.size() != 1) return {std::nullopt, json::array({"Expected one qualified graph."})};
    json dependency = json::parse(*keys.begin());
    auto checked = check_graph(store, dependency);
    if (!checked.has_value())
        return {std::nullopt,
                json::array({"Stored receipt graph did not prove the required operator tree."})};
    auto rec = store_lookup_execution(store, dependency);
    std::string dep_payload = rec->at("program")[1].get<std::string>();
    json model = {
        {"graph_key", dependency},
        {"code", to_hex(checked->code.data(), checked->code.size())},
        {"operand_order", checked->operand_order},
        {"dependency", sha256_hex(dep_payload)},
        {"relations", json::array()},
        {"sentences", json::array()},
        {"actors_exact", json::array()},
        {"actors_nouns", json::array()},
        {"fact_chart", true},
        {"local_fact_scope", true},
    };
    for (auto it = extensions.begin(); it != extensions.end(); ++it) model[it.key()] = it.value();
    if (prior.has_value()) {
        if (prior->at("dependency") != model["dependency"])
            return {std::nullopt, json::array({"The original numeric graph changed."})};
        model["relations"] = prior->at("relations");
        model["sentences"] = prior->at("sentences");
        for (const char *name : {"actors_exact", "actors_nouns", "container_links"}) {
            if (prior->contains(name)) model[name] = (*prior)[name];
        }
        for (const char *name : {"denominations", "item_inflections"}) {
            if (prior->contains(name)) {
                json merged = (*prior)[name];
                if (model.contains(name) && model[name].is_object()) {
                    for (auto it = model[name].begin(); it != model[name].end(); ++it)
                        merged[it.key()] = it.value();
                }
                model[name] = std::move(merged);
            }
        }
    }
    std::set<std::string> known;
    for (const auto &s : model["sentences"]) known.insert(s[0].get<std::string>());
    json errors = json::array();
    for (const auto &r : qualified) {
        std::string sid = r.at("source_id").get<std::string>();
        if (known.count(sid)) continue;
        try {
            json learned = json::object();
            auto [sentences, rel] = source_templates(r, learned);
            std::vector<Rat> v;
            for (const auto &name : checked->operand_order)
                v.push_back(Rat::from_json(r.at("ports").at(name).at("value")));
            if (receipt_run_postfix(checked->code, v) * Rat(100) != Rat(r.at("cents").get<int64_t>()))
                throw std::invalid_argument(
                    "Source total does not match the admitted numeric graph.");
            for (const char *name : {"denominations", "item_inflections"}) {
                if (!learned.contains(name)) continue;
                json cur = model.contains(name) ? model[name] : json::object();
                for (auto it = learned[name].begin(); it != learned[name].end(); ++it) {
                    if (cur.contains(it.key()) && cur[it.key()] != it.value())
                        throw std::invalid_argument("Conflicting signed item or currency meanings.");
                }
            }
            for (const char *name : {"denominations", "item_inflections"}) {
                if (learned.contains(name) && !learned[name].empty()) {
                    if (!model.contains(name)) model[name] = json::object();
                    for (auto it = learned[name].begin(); it != learned[name].end(); ++it)
                        model[name][it.key()] = it.value();
                }
            }
            if (learned.contains("container_links")) {
                if (!model.contains("container_links")) model["container_links"] = json::array();
                for (const auto &link : learned["container_links"]) {
                    bool exists = false;
                    for (const auto &e : model["container_links"]) {
                        if (e == link) {
                            exists = true;
                            break;
                        }
                    }
                    if (!exists) model["container_links"].push_back(link);
                }
            }
            for (const auto &[q, seq] : sentences) {
                model["sentences"].push_back(json::array({sid, q, seq}));
            }
            if (r.contains("actors") && r["actors"].is_array()) {
                for (const auto &actor : r["actors"]) {
                    std::string kind = actor.value("kind", "");
                    if (kind != "buyer" && kind != "seller") continue;
                    std::set<std::string> wits;
                    for (const auto &w : actor.value("witnesses", json::array())) {
                        if (w.is_string()) wits.insert(w.get<std::string>());
                    }
                    if (wits.size() < 2) continue;
                    std::string raw = actor.at("text").get<std::string>();
                    auto xs = pr_normalized(pr_tokens(raw));
                    if (xs.size() >= 2 && xs.size() <= 3 &&
                        (xs[0] == "a" || xs[0] == "an" || xs[0] == "the")) {
                        std::string title =
                            join_vec(std::vector<std::string>(xs.begin() + 1, xs.end()), " ");
                        bool dup = false;
                        for (const auto &e : model["actors_nouns"]) {
                            if (e == title) {
                                dup = true;
                                break;
                            }
                        }
                        if (!dup) model["actors_nouns"].push_back(title);
                    } else if (xs.size() >= 1 && xs.size() <= 3) {
                        bool dup = false;
                        for (const auto &e : model["actors_exact"]) {
                            if (e == raw) {
                                dup = true;
                                break;
                            }
                        }
                        if (!dup) model["actors_exact"].push_back(raw);
                    }
                }
            }
            known.insert(sid);
            for (const auto &item : rel) {
                bool dup = false;
                for (const auto &e : model["relations"]) {
                    if (e == item) {
                        dup = true;
                        break;
                    }
                }
                if (!dup) model["relations"].push_back(item);
            }
        } catch (const std::exception &exc) {
            errors.push_back(json::array({r.value("source_id", ""), exc.what()}));
        }
    }
    if ((model.contains("denominations") && !model["denominations"].empty()) ||
        (model.contains("item_inflections") && !model["item_inflections"].empty()) ||
        (model.contains("container_links") && !model["container_links"].empty())) {
        model["qualified_subclauses"] = true;
    }
    return {std::move(model), std::move(errors)};
}

std::tuple<int, int, json> validate_reader(const PurchaseReader &reader,
                                           const std::vector<json> &rows,
                                           const std::vector<std::string> &controls) {
    json errors = json::array();
    int checks = 0, source_hits = 0;
    for (const auto &row : rows) {
        if (!row.value("qualified", false)) continue;
        std::string q = row.at("prompt").get<std::string>();
        std::string sid = row.at("source_id").get<std::string>();
        auto res = reader.read(q);
        ++checks;
        if (!res.has_value() || res->cents != row.at("cents").get<int64_t>()) {
            errors.push_back(json::array({sid, "Source did not bind with the verified price."}));
            continue;
        }
        const json &found = res->binding.at("ports");
        bool port_bad = false;
        for (const char *k : kLogicalPorts) {
            if (Rat::from_json(found.at(k).at("value")) !=
                    Rat::from_json(row.at("ports").at(k).at("value")) ||
                !(found[k]["start"].get<int>() <= row["ports"][k]["start"].get<int>() &&
                  row["ports"][k]["start"].get<int>() <= row["ports"][k]["end"].get<int>() &&
                  row["ports"][k]["end"].get<int>() <= found[k]["end"].get<int>())) {
                port_bad = true;
                break;
            }
        }
        if (port_bad) {
            errors.push_back(json::array({sid, "Input spans disagree."}));
            continue;
        }
        bool item_bad = false;
        for (auto oit = res->binding.at("items").begin(); oit != res->binding.at("items").end();
             ++oit) {
            for (auto rit = oit.value().begin(); rit != oit.value().end(); ++rit) {
                if (pr_check_span(q, rit.value()) !=
                    pr_check_span(q, row.at("items").at(oit.key()).at(rit.key()))) {
                    item_bad = true;
                    break;
                }
            }
            if (item_bad) break;
        }
        if (item_bad) {
            errors.push_back(json::array({sid, "Named item ownership or goal span disagrees."}));
            continue;
        }
        std::optional<json> pkg;
        if (row.contains("referents") && row["referents"].is_array()) {
            for (const auto &ref : row["referents"]) {
                if (ref.value("relation", "") == "container_content") {
                    pkg = ref.at("container");
                    break;
                }
            }
        }
        if (pkg.has_value() && (!res->binding.contains("price_unit") ||
                                pr_check_span(q, *pkg) != pr_check_span(q, res->binding["price_unit"]))) {
            errors.push_back(json::array({sid, "The unit of the priced item disagrees."}));
            continue;
        }
        ++source_hits;
        // Numeric interventions: (2,5,7,11) and (4,3,9,5)
        for (const auto &[k, u, p, target] :
             std::vector<std::tuple<int64_t, int64_t, int64_t, int64_t>>{{2, 5, 7, 11}, {4, 3, 9, 5}}) {
            std::map<std::string, int64_t> by_name = {
                {"known_quantity", k},
                {"unknown_quantity", u},
                {"known_unit_price", p},
                {"total", k * p + u * target},
            };
            std::vector<std::tuple<int, int, std::string>> delta;
            for (const auto &[n, num] : by_name) {
                const json &sp = row.at("ports").at(n);
                auto [a, b] = pr_check_span(q, sp);
                delta.emplace_back(a, b, units_intervene_amount(sp, num));
            }
            std::string alt = apply_cp_changes(q, delta);
            ++checks;
            auto out = reader.read(alt);
            bool ok = out.has_value() && out->cents == target * 100;
            if (ok) {
                for (const auto &[n, val] : by_name) {
                    if (Rat::from_json(out->binding["ports"][n]["value"]) != Rat(val)) {
                        ok = false;
                        break;
                    }
                }
            }
            if (!ok) errors.push_back(json::array({sid, "Failed changed numerical roles."}));
        }
        std::string known = row.at("items").at("known").at("unit_price").at("text").get<std::string>();
        const json &goal = row.at("items").at("unknown").at("goal");
        std::vector<std::string> bads = {
            apply_cp_changes(q, {{goal["start"].get<int>(), goal["end"].get<int>(), known}}),
            q + " The total also includes an undisclosed surcharge.",
            q + " Instead find the combined price of both lines.",
        };
        for (const auto &bad : bads) {
            ++checks;
            if (reader.read(bad).has_value())
                errors.push_back(json::array({sid, "Accepted changed goal or additional charge."}));
        }
    }
    for (const auto &prompt : controls) {
        ++checks;
        if (reader.read(prompt).has_value())
            errors.push_back(json::array({sha256_hex(prompt), "Boundary incorrectly executed."}));
    }
    return {source_hits, checks, std::move(errors)};
}

std::pair<std::vector<json>, json> select_rows(anpm_store *store,
                                               const std::vector<json> &rows,
                                               const std::vector<std::string> &controls,
                                               std::optional<json> graph_key,
                                               const std::vector<json> &incumbent,
                                               const json &extensions) {
    json errors = json::object();
    std::map<std::string, json> base;
    for (const auto &r : incumbent) base[r.at("source_id").get<std::string>()] = r;
    if (!graph_key.has_value()) {
        for (const auto &[_, r] : base) {
            if (r.contains("graph_key") && r["graph_key"].is_object()) {
                graph_key = r["graph_key"];
                break;
            }
        }
        if (!graph_key.has_value()) {
            for (const auto &r : rows) {
                if (r.contains("graph_key") && r["graph_key"].is_object()) {
                    graph_key = r["graph_key"];
                    break;
                }
            }
        }
    }
    std::vector<json> sorted_rows = rows;
    std::sort(sorted_rows.begin(), sorted_rows.end(), [](const json &a, const json &b) {
        return a.value("source_id", "") < b.value("source_id", "");
    });
    std::vector<json> added;
    for (const auto &r : sorted_rows) {
        if (!r.contains("qualified") || !r["qualified"].is_boolean() || !r["qualified"].get<bool>())
            continue;
        std::string sid = r.at("source_id").get<std::string>();
        if (base.count(sid) && base[sid] == r) continue;
        auto [m, err] = compile_model(store, {r}, graph_key, std::nullopt, extensions);
        if (err.empty() && m.has_value()) {
            PurchaseReader rdr(*m);
            auto [_h, _c, verr] = validate_reader(rdr, {r}, controls);
            err = std::move(verr);
            if (!err.empty() && !base.empty() && !rdr.read(r.at("prompt").get<std::string>()).has_value()) {
                std::vector<json> ctx;
                for (const auto &[k, v] : base) {
                    if (k != sid) ctx.push_back(v);
                }
                ctx.push_back(r);
                auto [comb, cerr] = compile_model(store, ctx, graph_key, std::nullopt, extensions);
                err = std::move(cerr);
                if (err.empty() && comb.has_value()) {
                    auto [_h2, _c2, verr2] = validate_reader(PurchaseReader(*comb), {r}, controls);
                    err = std::move(verr2);
                }
            }
        }
        if (!err.empty()) errors[sid] = err;
        else added.push_back(r);
    }
    auto trial = base;
    for (const auto &r : added) trial[r.at("source_id").get<std::string>()] = r;
    auto verify_map = [&](const std::map<std::string, json> &mp) -> std::tuple<int, int, json> {
        std::vector<json> data;
        for (const auto &[_, v] : mp) data.push_back(v);
        if (data.empty()) return {0, 0, json::array()};
        auto [model, err] = compile_model(store, data, graph_key, std::nullopt, extensions);
        if (!err.empty() || !model.has_value()) return {0, 0, err};
        return validate_reader(PurchaseReader(*model), data, controls);
    };
    auto [hits, checks, err] = verify_map(trial);
    if (!err.empty()) {
        for (const auto &r : added) {
            auto cand = base;
            cand[r.at("source_id").get<std::string>()] = r;
            auto [h2, c2, failed] = verify_map(cand);
            if (!failed.empty()) errors[r.at("source_id").get<std::string>()] = failed;
            else base = std::move(cand);
        }
        std::tie(hits, checks, err) = verify_map(base);
        trial = std::move(base);
    }
    if (!err.empty())
        throw std::invalid_argument("Incumbent purchase-role reader failed validation.");
    std::vector<json> out_rows;
    std::vector<std::string> accepted_ids;
    for (const auto &[k, v] : trial) {
        accepted_ids.push_back(k);
        out_rows.push_back(v);
    }
    json report = {
        {"received", rows.size()},
        {"retained", trial.size()},
        {"checks", checks},
        {"source_hits", hits},
        {"accepted", accepted_ids},
        {"withheld", errors},
    };
    return {std::move(out_rows), std::move(report)};
}

} // namespace

json purchase_roles_publish_cpp(const fs::path &store_dir,
                                const std::vector<json> &rows_in,
                                const std::vector<std::string> &controls_in,
                                const std::optional<json> &graph_key,
                                const TeacherClient &tc) {
    bool any_qual = false;
    for (const auto &r : rows_in) {
        if (r.is_object() && r.contains("qualified") && r["qualified"].is_boolean() &&
            r["qualified"].get<bool>()) {
            any_qual = true;
            break;
        }
    }
    if (!any_qual) return json{{"decision", "withheld"}, {"reason", "No qualifying source."}};
    fs::path folder = store_dir / "purchase-role-evidence";
    ensure_dir(folder);
    FileLock lk(folder / "role-publication.lock");
    StoreGuard sg(store_dir);
    auto active = purchase_roles_latest(sg.handle);
    std::vector<json> old_rows;
    std::vector<std::string> old_controls;
    fs::path supplement;
    std::error_code ec;
    if (active.has_value()) {
        fs::path path = folder / ("qualification-" + std::to_string(active->first) + ".json");
        if (!fs::is_regular_file(path, ec)) {
            return json{{"decision", "withheld"},
                        {"reason", "Prior validation evidence is unavailable."}};
        }
        json old = read_json_file(path);
        old_rows = old.value("rows", std::vector<json>{});
        old_controls = old.value("controls", std::vector<std::string>{});
        supplement = folder / ("qualification-" + std::to_string(active->first) + ".controls.json");
        if (fs::is_regular_file(supplement, ec)) {
            auto extra = read_json_file(supplement).get<std::vector<std::string>>();
            std::set<std::string> s(old_controls.begin(), old_controls.end());
            s.insert(extra.begin(), extra.end());
            old_controls.assign(s.begin(), s.end());
        }
    }
    std::map<std::string, json> merged;
    for (const auto &r : old_rows) merged[r.at("source_id").get<std::string>()] = r;
    for (const auto &r : rows_in) {
        if (!r.is_object() || !r.contains("qualified") || !r["qualified"].is_boolean() ||
            !r["qualified"].get<bool>())
            continue;
        std::string sid = r.at("source_id").get<std::string>();
        auto pit = merged.find(sid);
        if (pit != merged.end() && pit->second.contains("actors") && !pit->second["actors"].empty() &&
            (!r.contains("actors") || r["actors"].empty()))
            continue;
        merged[sid] = r;
    }
    std::vector<json> rows;
    for (const auto &[_, v] : merged) rows.push_back(v);
    std::set<std::string> cset(controls_in.begin(), controls_in.end());
    cset.insert(old_controls.begin(), old_controls.end());
    std::vector<std::string> controls(cset.begin(), cset.end());

    json extensions = snapshot_extensions(store_dir, tc);
    if (extensions.contains("semantics") && extensions["semantics"].is_object() &&
        extensions["semantics"].contains("slot_evidence") &&
        !extensions["semantics"]["slot_evidence"].is_null()) {
        extensions["nominal_total_scope"] = true;
        auto types = types_acquire(store_dir, rows, extensions["semantics"]);
        if (!types.has_value() && active.has_value()) {
            const auto &pm = purchase_roles_decode(active->second)->model();
            if (pm.contains("buyer_types")) types = pm["buyer_types"];
        }
        if (types.has_value()) extensions["buyer_types"] = *types;
    }
    auto [selected, selection] = select_rows(sg.handle, rows, controls, graph_key, old_rows, extensions);
    if (selected.empty())
        return json{{"decision", "withheld"}, {"errors", selection["withheld"]}};
    auto [model_opt, invalid] = compile_model(sg.handle, selected, graph_key, std::nullopt, extensions);
    if (!invalid.empty() || !model_opt.has_value())
        return json{{"decision", "withheld"}, {"errors", invalid}};
    if (active.has_value() && *model_opt == purchase_roles_decode(active->second)->model()) {
        if (controls != old_controls) save_json_atomic(supplement, controls);
        return json{
            {"decision", "verified"},
            {"generation", active->first},
            {"withheld", selection["withheld"]},
        };
    }
    PurchaseReader reader(*model_opt);
    auto [hits, checks, errors] = validate_reader(reader, selected, controls);
    if (!errors.empty() || hits < 1) {
        return json{
            {"decision", "withheld"}, {"errors", errors}, {"checks", checks}, {"hits", hits}};
    }
    std::string raw_json = py_json_dumps(*model_opt, true, true);
    Bytes compressed = zlib_compress_9(reinterpret_cast<const uint8_t *>(raw_json.data()),
                                       raw_json.size());
    int gen = active.has_value() ? (active->first + 1) : 0;
    save_json_atomic(folder / ("qualification-" + std::to_string(gen) + ".json"),
                     json{{"rows", selected}, {"controls", controls}, {"checks", checks}});
    json key_g = purchase_roles_key(gen);
    json prog = json::array({kPurchaseRolesVersion, b85_encode(compressed.data(), compressed.size())});
    json ev = {
        {"teacher_request_id", selected[0].at("teacher_id")},
        {"source_count", selected.size()},
        {"proof", "Named-quantity agreement, complete source coverage, separate charted price/goal and changed-value tests."},
        {"graph_contract_id", contract_id_cpp(model_opt->at("graph_key"))},
        {"qualification_checks", checks},
    };
    store_admit(sg.handle, key_g, prog, ev);
    return json{
        {"decision", "admitted"},
        {"generation", gen},
        {"raw_bytes", compressed.size()},
        {"source_hits", hits},
        {"checks", checks},
        {"graph_contract_id", contract_id_cpp(model_opt->at("graph_key"))},
        {"rule_id", contract_id_cpp(key_g)},
        {"word_patterns", model_opt->at("sentences").size()},
        {"withheld", selection["withheld"]},
    };
}

/* ============================================================================
 * moc_purchase_wording.py & moc_purchase_wording_teach.py
 * ============================================================================ */

namespace {

std::vector<std::string> wording_tokens(std::string_view prompt) {
    int cp_len = utf8_cp_len(prompt);
    if (cp_len < 1 || cp_len > 512) return {};
    std::string text = ascii_lower(replace_quotes_ascii(prompt));
    if (!is_ascii_str(text)) return {};
    static const std::regex kLex(
        R"(\$\d{1,8}(?:\.\d{1,2})?|[0-9]+|[a-z]+(?:'[a-z]+)?|[.,;:?!-]|[^\s])");
    std::vector<std::string> out;
    for (std::sregex_iterator it(text.begin(), text.end(), kLex), end; it != end; ++it) {
        out.push_back((*it)[0].str());
    }
    return out;
}

bool is_wording_decimal(std::string_view s) {
    static const std::regex kDec(R"(^\$\d{1,8}(?:\.\d{1,2})?$)");
    return std::regex_match(s.begin(), s.end(), kDec);
}

int64_t wording_amount(std::string_view text) {
    std::string_view body = text.substr(1);
    size_t dot = body.find('.');
    std::string whole = (dot == std::string_view::npos) ? std::string(body) : std::string(body.substr(0, dot));
    std::string frac = (dot == std::string_view::npos) ? std::string() : std::string(body.substr(dot + 1));
    while (frac.size() < 2) frac.push_back('0');
    return 100LL * std::stoll(whole) + std::stoll(frac);
}

std::string wording_part(const std::string &segment) {
    auto ws = split_ws(segment);
    bool has_c = std::find(ws.begin(), ws.end(), "@count") != ws.end();
    bool has_p = std::find(ws.begin(), ws.end(), "@price") != ws.end();
    if (has_c && has_p) return "purchase";
    if (has_c) return "count";
    if (has_p) return "price";
    return "question";
}

std::string wording_digest(const json &obj) {
    return sha256_hex(canonical_json(obj));
}

} // namespace

std::optional<std::pair<json, std::vector<std::string>>> wording_signature(
    std::string_view prompt, const std::vector<std::string> &aliases) {
    auto toks = wording_tokens(prompt);
    if (toks.empty()) return std::nullopt;
    std::vector<size_t> prices, counts;
    for (size_t i = 0; i < toks.size(); ++i) {
        if (is_wording_decimal(toks[i])) prices.push_back(i);
        if (is_ascii_digits(toks[i])) counts.push_back(i);
    }
    if (prices.size() != 1 || counts.size() != 1) return std::nullopt;
    size_t ci = counts[0], pi = prices[0];
    if (toks[ci].size() > 9) return std::nullopt;
    struct Hit {
        size_t pos;
        size_t len;
        std::string alias;
    };
    std::vector<Hit> found;
    for (const auto &alias : aliases) {
        auto noun = wording_tokens(alias);
        if (noun.empty()) continue;
        for (size_t pos = 0; pos + noun.size() <= toks.size(); ++pos) {
            if (std::equal(noun.begin(), noun.end(), toks.begin() + static_cast<ptrdiff_t>(pos))) {
                found.push_back({pos, noun.size(), alias});
            }
        }
    }
    if (found.size() != 1 || found[0].pos != ci + 1) return std::nullopt;
    size_t length = found[0].len;
    const std::string &alias = found[0].alias;
    int64_t count = std::stoll(toks[ci]);
    int64_t cents = wording_amount(toks[pi]);
    if (count < 1 || count > 64 || cents > 2147483647LL) return std::nullopt;

    std::vector<std::string> segments, words;
    for (size_t i = 0; i < toks.size(); ++i) {
        if (i > ci && i <= ci + length) continue;
        const std::string &t = toks[i];
        if (t.size() == 1 && std::string_view(".,;:?!").find(t[0]) != std::string_view::npos) {
            if (!words.empty()) {
                segments.push_back(join_vec(words, " "));
                words.clear();
            }
        } else {
            if (t == "@" || t.starts_with("#")) return std::nullopt;
            words.push_back(i == ci ? "@count" : (i == pi ? "@price" : t));
        }
    }
    if (!words.empty()) segments.push_back(join_vec(words, " "));
    json req = {{"count", count}, {"alias", alias}, {"cents", cents}};
    return std::make_pair(std::move(req), std::move(segments));
}

json wording_build_patterns(const std::vector<std::vector<std::string>> &rows) {
    std::set<std::string> full;
    std::map<std::string, std::set<std::string>> parts = {
        {"count", {}}, {"price", {}}, {"question", {}}};
    for (const auto &shape : rows) {
        full.insert(join_vec(shape, " "));
        std::vector<std::string> roles;
        std::set<std::string> role_set;
        for (const auto &seg : shape) {
            std::string r = wording_part(seg);
            roles.push_back(r);
            role_set.insert(r);
        }
        if (roles.size() == 3 && role_set == std::set<std::string>{"count", "price", "question"}) {
            for (size_t i = 0; i < 3; ++i) parts[roles[i]].insert(shape[i]);
        }
    }
    json parts_j = json::object();
    for (const auto &[k, s] : parts) parts_j[k] = std::vector<std::string>(s.begin(), s.end());
    return json{
        {"full", std::vector<std::string>(full.begin(), full.end())},
        {"parts", std::move(parts_j)},
    };
}

std::optional<std::string> wording_matches(const std::vector<std::string> &segments,
                                           const json &patterns) {
    std::string text = join_vec(segments, " ");
    for (const auto &f : patterns.at("full")) {
        if (f.get<std::string>() == text) return "learned construction";
    }
    const auto &parts = patterns.at("parts");
    std::function<bool(std::string_view, std::set<std::string>)> cover =
        [&](std::string_view rest, std::set<std::string> roles) -> bool {
        if (roles.empty()) return rest.empty();
        for (const auto &role : roles) {
            for (const auto &pj : parts.at(role)) {
                const std::string &phrase = pj.get_ref<const std::string &>();
                if (rest == phrase ||
                    (rest.size() > phrase.size() && rest.starts_with(phrase) &&
                     rest[phrase.size()] == ' ')) {
                    std::string_view tail = rest.substr(phrase.size());
                    while (!tail.empty() && tail.front() == ' ') tail.remove_prefix(1);
                    auto next_roles = roles;
                    next_roles.erase(role);
                    if (cover(tail, std::move(next_roles))) return true;
                }
            }
        }
        return false;
    };
    if (cover(text, {"count", "price", "question"})) return "composed learned clauses";
    return std::nullopt;
}

std::optional<json> wording_learned_binding(const fs::path &store_dir, std::string_view prompt) {
    if (prompt.find('$') == std::string_view::npos) return std::nullopt;
    fs::path path = store_dir / kWordingFolder / "active.json";
    try {
        struct stat st {};
        if (::stat(path.c_str(), &st) != 0) return std::nullopt;
        if (st.st_size > 2000000) return std::nullopt;
        json content = read_json_file(path);
        if (content.value("version", "") != kWordingVersion ||
            wording_digest(content.at("records")) != content.value("sha256", ""))
            return std::nullopt;
        const json &records = content.at("records");
        StoreGuard sg(store_dir);
        auto active_vec = induced_active_records(store_dir, sg.handle);
        std::map<std::string, json> active;
        for (auto &r : active_vec) {
            std::string rid = r.at("id").get<std::string>();
            active[std::move(rid)] = std::move(r);
        }
        std::vector<json> candidates;
        for (auto it = records.begin(); it != records.end(); ++it) {
            auto ait = active.find(it.key());
            if (ait == active.end()) continue;
            const json &src = ait->second;
            const json &row = it.value();
            if (src.value("source_id", "") != row.value("source_id", "")) continue;
            auto aliases = src.at("aliases").get<std::vector<std::string>>();
            auto bound = wording_signature(prompt, aliases);
            if (bound.has_value()) {
                auto source = wording_matches(bound->second, row.at("patterns"));
                if (source.has_value()) {
                    candidates.push_back(json{
                        {"request", bound->first},
                        {"evidence", {{"method", *source}, {"teaching_evidence", row.at("evidence")}}},
                    });
                }
            }
        }
        if (candidates.size() == 1) return candidates[0];
    } catch (...) {
        return std::nullopt;
    }
    return std::nullopt;
}

namespace {

json wording_messages(const std::string &task, const json &body) {
    return json::array({
        {{"role", "system"}, {"content", task}},
        {{"role", "user"}, {"content", py_json_dumps(body, false, false)}},
    });
}

std::pair<json, std::set<std::string>> wording_source(const fs::path &store_dir, anpm_store *store,
                                                      const std::string &graph_id) {
    auto active = induced_active_records(store_dir, store);
    std::optional<json> row;
    for (const auto &r : active) {
        if (r.value("id", "") == graph_id) {
            row = r;
            break;
        }
    }
    if (!row.has_value() || row->value("output_port", "") != "quantity")
        throw std::invalid_argument("A verified quantity producer is required");
    json res = read_json_file(store_dir / "example-induction-v1" / "jobs" /
                              row->at("lesson_id").get<std::string>() / "result.json");
    if (res.value("source_id", "") != row->value("source_id", ""))
        throw std::invalid_argument("Quantity source changed");
    std::string quote = ascii_lower(res.at("source_check").at("per_unit_quote").get<std::string>());
    std::set<std::string> nouns = {"item", "piece"};
    static const std::regex kAlphaRe("[a-z]+");
    std::vector<std::string> words;
    for (std::sregex_iterator it(quote.begin(), quote.end(), kAlphaRe), end; it != end; ++it)
        words.push_back((*it)[0].str());
    if (!words.empty()) {
        std::string w = words.back();
        if (w.ends_with("s")) w.pop_back();
        nouns.insert(w);
    }
    return {*row, std::move(nouns)};
}

struct VariantResult {
    std::vector<std::string> shape;
    std::string rewritten;
    std::string contrast;
    int64_t price = 0;
};

std::optional<VariantResult> wording_variant(const std::string &prompt,
                                             const std::vector<std::string> &aliases,
                                             const std::set<std::string> &end_nouns,
                                             int count) {
    static const std::unordered_set<std::string> kBlocked = {
        "discount", "discounted", "tax", "taxable", "unless", "except", "excluding", "excluded",
        "negative", "not", "never", "free", "fee", "fees", "euro", "euros", "rebate", "coupon",
        "additional", "another", "shipping", "refunds", "refundable"};
    auto bound = wording_signature(prompt, aliases);
    if (!bound.has_value()) return std::nullopt;
    for (const auto &t : wording_tokens(prompt)) {
        if (kBlocked.count(t)) return std::nullopt;
    }
    // Build pattern \b(?:n1s?|n2s?|...)\b
    std::string alt;
    for (const auto &w : end_nouns) {
        if (w.empty()) continue;
        if (!alt.empty()) alt += "|";
        alt += w + "s?";
    }
    if (alt.empty()) return std::nullopt;
    std::regex noun_re("\\b(?:" + alt + ")\\b", std::regex::icase);
    if (!std::regex_search(prompt, noun_re)) return std::nullopt;
    int64_t price = (bound->first.at("cents").get<int64_t>() != 100) ? 100 : 200;
    static const std::regex kMoneyRe(R"(\$\d{1,8}(?:\.\d{1,2})?)");
    static const std::regex kIntRe(R"(\b[0-9]+\b)");
    std::string rewritten = std::regex_replace(prompt, kMoneyRe, "#price#");
    rewritten = std::regex_replace(rewritten, kIntRe, std::to_string(count));
    rewritten = replace_all(rewritten, "#price#", "$" + std::to_string(price / 100) + ".00");
    // Replace matches of noun_re with "shipping containers" / "shipping container"
    std::string contrast;
    size_t last = 0;
    for (std::sregex_iterator it(rewritten.begin(), rewritten.end(), noun_re), end; it != end; ++it) {
        size_t pos = static_cast<size_t>(it->position());
        size_t len = static_cast<size_t>(it->length());
        contrast.append(rewritten.substr(last, pos - last));
        std::string matched = (*it)[0].str();
        bool plural = !matched.empty() && (matched.back() == 's' || matched.back() == 'S');
        contrast.append(plural ? "shipping containers" : "shipping container");
        last = pos + len;
    }
    contrast.append(rewritten.substr(last));
    return VariantResult{bound->second, std::move(rewritten), std::move(contrast), price};
}

void wording_install(const fs::path &store_dir, const json &request, const json &result) {
    if (result.value("status", "") != "qualified") return;
    fs::path root = store_dir / kWordingFolder;
    ensure_dir(root);
    FileLock lk(root / "publish.lock");
    fs::path current = root / "active.json";
    json records = json::object();
    std::error_code ec;
    if (fs::is_regular_file(current, ec)) {
        json old = read_json_file(current);
        if (old.value("version", "") != kWordingVersion ||
            old.value("sha256", "") != wording_digest(old.at("records")))
            throw std::invalid_argument("Existing wording artifact is inconsistent");
        records = old.at("records");
    }
    std::string key = result.at("graph_id").get<std::string>();
    std::string evidence = wording_digest(json::array({request, result}));
    json patterns = result.at("patterns");
    std::set<std::string> ids;
    if (records.contains(key)) {
        const json &rec = records[key];
        if (rec.value("source_id", "") != result.value("source_id", ""))
            throw std::invalid_argument("Previous wording belongs to an older graph");
        for (const auto &e : rec.at("evidence")) ids.insert(e.get<std::string>());
        if (ids.count(evidence)) return;
        const json &earlier = rec.at("patterns");
        std::set<std::string> full_s;
        for (const auto &x : earlier.at("full")) full_s.insert(x.get<std::string>());
        for (const auto &x : patterns.at("full")) full_s.insert(x.get<std::string>());
        json merged_parts = json::object();
        for (const char *r : {"count", "price", "question"}) {
            std::set<std::string> ps;
            for (const auto &x : earlier.at("parts").at(r)) ps.insert(x.get<std::string>());
            for (const auto &x : patterns.at("parts").at(r)) ps.insert(x.get<std::string>());
            merged_parts[r] = std::vector<std::string>(ps.begin(), ps.end());
        }
        patterns = {
            {"full", std::vector<std::string>(full_s.begin(), full_s.end())},
            {"parts", std::move(merged_parts)},
        };
    }
    ids.insert(evidence);
    records[key] = json{
        {"source_id", result.at("source_id")},
        {"evidence", std::vector<std::string>(ids.begin(), ids.end())},
        {"patterns", std::move(patterns)},
    };
    save_json_atomic(current, json{
                                  {"version", kWordingVersion},
                                  {"records", records},
                                  {"sha256", wording_digest(records)},
                              });
}

json wording_run(const fs::path &store_dir, anpm_store *store, const fs::path &job,
                 const json &request, const TeacherClient &tc, bool replay) {
    const json &identity = request.at("teacher");
    auto [src, nouns] = wording_source(store_dir, store, request.at("graph_id").get<std::string>());
    auto aliases = src.at("aliases").get<std::vector<std::string>>();
    if (src.value("source_id", "") != request.value("source_id", ""))
        throw std::invalid_argument("Source changed since wording acquisition");
    json lesson_req = read_json_file(store_dir / "example-induction-v1" / "jobs" /
                                     src.at("lesson_id").get<std::string>() / "request.json");
    std::string lesson = lesson_req.at("lesson").get<std::string>();
    Bytes prog_bytes;
    from_hex(src.at("program_hex").get<std::string>(), prog_bytes);

    json receipts = json::array(), accepted = json::array(), declined = json::array();
    std::set<std::string> seen_receipt_ids;
    auto observation = [&](const std::string &name, const json &messages, const json &schema) -> json {
        std::error_code ec;
        if (replay && !(fs::is_regular_file(job / (name + "-query.json"), ec) &&
                        fs::is_regular_file(job / (name + ".json"), ec))) {
            throw std::invalid_argument(
                "Missing saved observation; a replay may never call a teacher");
        }
        // Historical v1 requests used insertion order in the JSON user turn.
        // Reconstruct that exact serialization from current inputs on replay
        // only. The teacher client still compares every field and receipt.
        json expected = messages;
        if (replay) {
            std::vector<std::string> keys;
            if (name.starts_with("variants-")) keys = {"previous_wording", "counted_unit"};
            if (name.starts_with("audit-")) keys = {"shop", "queries"};
            if (name.starts_with("scaffold-")) keys = {"role", "existing_wording", "assignment"};
            if (!keys.empty()) {
                const auto body = json::parse(messages.at(1).at("content").get<std::string>());
                std::string text = "{";
                for (const auto &key : keys) {
                    if (text.size() > 1) text += ", ";
                    text += json(key).dump() + ": " + py_json_dumps(body.at(key), false, false);
                }
                auto legacy = messages;
                legacy[1]["content"] = text + "}";
                if (body.size() == keys.size() &&
                    read_json_file(job / (name + "-query.json")).at("messages") == legacy)
                    expected = std::move(legacy);
            }
        }
        json obs = tc.observe_structured(job, name, expected, schema, identity, replay);
        std::string oid = obs.at("id").get<std::string>();
        if (!seen_receipt_ids.insert(oid).second)
            throw std::invalid_argument("Repeated teacher observation");
        receipts.push_back(json{{"id", oid}, {"usage", obs["usage"]}, {"elapsed_ms", obs["elapsed_ms"]}});
        return obs.at("structured");
    };

    auto prompts = request.at("prompts").get<std::vector<std::string>>();
    std::vector<std::string> source_prompts = prompts;
    std::string curriculum = request.value("curriculum", "paraphrases");
    static const std::vector<std::string> kStyles = {
        "terse", "formal", "conversational", "checkout", "budget", "receipt",
        "list",  "fronted", "polite",        "telegraphic", "first_person", "shop_clerk"};

    for (size_t i = 0; i < prompts.size(); ++i) {
        auto anchor = wording_signature(prompts[i], aliases);
        if (!anchor.has_value())
            throw std::invalid_argument("Missing or ambiguous anchor slots in teaching prompt");
        std::string alias = anchor->first.at("alias").get<std::string>();
        if (curriculum == "scaffold") {
            if (i == 0) {
                auto toks = wording_tokens(prompts[i]);
                std::vector<std::string> pieces;
                std::vector<std::string> cur;
                for (const auto &t : toks) {
                    if (t.size() == 1 && std::string_view(".,;:?!").find(t[0]) != std::string_view::npos) {
                        if (!cur.empty()) {
                            pieces.push_back(join_vec(cur, " "));
                            cur.clear();
                        }
                    } else {
                        cur.push_back(t);
                    }
                }
                if (!cur.empty()) pieces.push_back(join_vec(cur, " "));
                const auto &shape = anchor->second;
                std::vector<std::string> roles;
                std::set<std::string> rset;
                for (const auto &seg : shape) {
                    std::string r = wording_part(seg);
                    roles.push_back(r);
                    rset.insert(r);
                }
                if (shape.size() != 3 || rset != std::set<std::string>{"count", "price", "question"})
                    throw std::invalid_argument(
                        "Independent role teaching needs a complete three-clause witness");
                std::map<std::string, std::string> frame;
                for (size_t k = 0; k < 3; ++k) frame[roles[k]] = pieces[k];
                static const std::vector<std::string> kForms = {
                    "polite", "declarative", "short", "cashier",
                    "imperative", "customer", "informal", "reordered"};
                std::map<std::string, std::string> instr = {
                    {"count",
                     "Express that a single customer buys exactly " +
                         std::to_string(anchor->first.at("count").get<int64_t>()) + " " + alias +
                         ". Every alternative MUST include that exact digit and named unit. Use "
                         "different common verbs and different word order. Use an unqualified "
                         "purchase; omit conditions, shipping, and destinations."},
                    {"price",
                     "Separately express the statement that every single loose item costs $2.35. "
                     "Each wording must use the exact text '$2.35' and the word 'item'. "
                     "Grammatically express the price basis unambiguously. Vary the linking verb "
                     "and place the amount in different positions. Do not write a question."},
                    {"question",
                     "Ask what money the purchaser owes for this purchase. Give eight different "
                     "short final questions or imperatives without a product name or a price. Use "
                     "different common words for the amount owed and different verbs. Avoid the "
                     "term 'subtotal'; it was overrepresented in the earlier round."},
                };
                std::vector<std::pair<std::string, json>> fprops;
                for (const auto &f : kForms) fprops.emplace_back(f, schema_string());
                json fschema = schema_obj(fprops);
                for (const std::string &role : {std::string("count"), std::string("price"), std::string("question")}) {
                    json given = wording_messages(
                        "You teach a language learner by varying ONLY ONE part of a purchase "
                        "request. Give original idiomatic English, one short phrase for each "
                        "different style. Avoid duplicates.",
                        json{{"role", role}, {"existing_wording", frame[role]}, {"assignment", instr[role]}});
                    json props = observation("scaffold-" + role, given, fschema);
                    for (const auto &fk : kForms) {
                        auto raw = frame;
                        raw[role] = strip_chars(trim_ws(props.at(fk).get<std::string>()), " .!?,:;");
                        source_prompts.push_back(raw[roles[0]] + ". " + raw[roles[1]] + ". " + raw[roles[2]] + "?");
                    }
                }
            }
        } else if (curriculum == "roles") {
            if (i == 0) {
                std::map<std::string, std::string> fmts = {
                    {"count",
                     "Write twelve alternate purchase quantity clauses. Every clause contains "
                     "exactly '6 " + alias +
                         "' as the counted phrase. No price and no question. Vary the surrounding "
                         "verbs and pronouns. Include some bare noun phrases and prepositional "
                         "constructions."},
                    {"price",
                     "Write twelve alternate unit-price clauses. Every clause contains exactly "
                     "'$2.35' as the price of ONE individual loose item. Explicitly mention the "
                     "word item in each. Omit any container, purchase count or final question. "
                     "Use distinct word orders, prepositions, verbs and adjectives. Some clauses "
                     "should begin with the currency amount and some should end with it."},
                    {"question",
                     "Write twelve different ways to request the monetary purchase subtotal. The "
                     "product, quantity and price will occupy other clauses. Do not include "
                     "amounts or name the purchased unit. Vary between whole questions, short "
                     "noun phrases and imperative verbs that can take the counted object in a "
                     "following clause. Do not ask for a per-item price."},
                };
                std::vector<std::pair<std::string, json>> sprops;
                for (const auto &st : kStyles) sprops.emplace_back(st, schema_string());
                json sschema = schema_obj(sprops);
                std::map<std::string, json> cols;
                for (const std::string &r : {std::string("count"), std::string("price"), std::string("question")}) {
                    json msgs = wording_messages(
                        "You design a diverse language curriculum for a parser. Each JSON field "
                        "has a different style named by its key. Make all strings distinct, "
                        "without commentary or answers. Each must be short, preferably two to "
                        "eight words.",
                        json(fmts[r]));
                    cols[r] = observation("role-" + r, msgs, sschema);
                }
                static const int kOrders[3][3] = {{0, 1, 2}, {1, 0, 2}, {2, 0, 1}};
                for (size_t si = 0; si < kStyles.size(); ++si) {
                    const auto &st = kStyles[si];
                    std::string p[3] = {
                        strip_chars(trim_ws(cols["count"].at(st).get<std::string>()), " .!?,:;"),
                        strip_chars(trim_ws(cols["price"].at(st).get<std::string>()), " .!?,:;"),
                        strip_chars(trim_ws(cols["question"].at(st).get<std::string>()), " .!?,:;"),
                    };
                    const auto &ord = kOrders[si % 3];
                    source_prompts.push_back(p[ord[0]] + ". " + p[ord[1]] + ". " + p[ord[2]] + "?");
                }
            }
        } else {
            std::string instruction =
                "A user gave this previously unfamiliar wording. Invent ten structurally different, "
                "clear natural requests for the same intended purchase total. Use the exact "
                "counted-unit name supplied. Use Arabic digits and a USD price with a dollar sign. "
                "Price ONE INDIVIDUAL LOOSE ITEM. Do not give an answer. Vary the vocabulary and "
                "clause order independently: a terse receipt instruction; a shopper asking a clerk; "
                "a short calculation request; two statements and a question; two separately "
                "ordered price-first prompts; spoken conversational requests; a first-person budget "
                "question; and one single-sentence order total. In at least half, give the "
                "unit-price statement, counted purchase and final question as three independently "
                "meaningful clauses. Keep each question under 32 words. No taxes, discounts, fees "
                "or other arithmetic.";
            std::vector<std::pair<std::string, json>> gprops;
            for (int j = 0; j < 10; ++j) gprops.emplace_back("q" + std::to_string(j), schema_string());
            json gen = observation("variants-" + std::to_string(i),
                                   wording_messages(instruction, json{{"previous_wording", prompts[i]},
                                                                      {"counted_unit", alias}}),
                                   schema_obj(gprops));
            for (int j = 0; j < 10; ++j) source_prompts.push_back(gen.at("q" + std::to_string(j)).get<std::string>());
        }
    }

    struct ReadyRow {
        std::string prompt;
        std::vector<std::string> shape;
        std::string positive;
        std::string negative;
        int64_t expected = 0;
    };
    std::vector<ReadyRow> ready;
    std::set<std::string> seen_p;
    int idx = 0;
    static constexpr int kCounts[3] = {2, 3, 4};
    for (const auto &prompt : source_prompts) {
        if (!seen_p.insert(prompt).second) continue;
        int count = kCounts[idx % 3];
        ++idx;
        auto prop = wording_variant(prompt, aliases, nouns, count);
        if (prop.has_value()) {
            int64_t exp = prop->price * induced_program_evaluate(prog_bytes, count);
            ready.push_back({prompt, prop->shape, prop->rewritten, prop->contrast, exp});
        } else {
            declined.push_back(json{
                {"prompt", prompt},
                {"reason", "Missing literal source-grounded roles or unsupported scope"},
            });
        }
    }
    for (size_t start = 0; start < ready.size(); start += 3) {
        size_t end = std::min(ready.size(), start + 3);
        struct CaseItem {
            std::string text;
            size_t i;
            std::string k;
            std::string digest;
        };
        std::vector<CaseItem> cases;
        for (size_t i = start; i < end; ++i) {
            cases.push_back({ready[i].positive, i - start, "positive",
                             wording_digest(json(ready[i].positive))});
            cases.push_back({ready[i].negative, i - start, "negative",
                             wording_digest(json(ready[i].negative))});
        }
        std::sort(cases.begin(), cases.end(),
                  [](const CaseItem &a, const CaseItem &b) { return a.digest < b.digest; });
        json queries = json::object();
        std::vector<std::pair<std::string, json>> eprops;
        for (size_t slot = 0; slot < cases.size(); ++slot) {
            std::string ak = "answer" + std::to_string(slot);
            queries[ak] = cases[slot].text;
            eprops.emplace_back(ak, schema_integer());
        }
        std::string sys =
            "Independently classify each entire purchase request using the supplied shop "
            "definition. Some prices apply to one individual end item and some apply to an entire "
            "container. For each request whose requested result is the simple subtotal with one "
            "unambiguous PER-ITEM price, return that subtotal in integer cents. If the price is "
            "per container or unspecified, the requested output differs, or there is a "
            "condition/extra charge, return -1. Judge each row independently.";
        json res = observation("audit-" + std::to_string(start),
                               wording_messages(sys, json{{"shop", lesson}, {"queries", queries}}),
                               schema_obj(eprops));
        std::map<std::pair<size_t, std::string>, int64_t> labels;
        for (size_t slot = 0; slot < cases.size(); ++slot) {
            labels[{cases[slot].i, cases[slot].k}] =
                res.at("answer" + std::to_string(slot)).get<int64_t>();
        }
        for (size_t i = 0; i < end - start; ++i) {
            const auto &row = ready[start + i];
            int64_t pos_ans = labels[{i, "positive"}];
            int64_t neg_ans = labels[{i, "negative"}];
            json verdict = {
                {"changed_answer", pos_ans},
                {"changed_basis", neg_ans},
                {"expected", row.expected},
                {"prompt", row.prompt},
            };
            if (pos_ans == row.expected && neg_ans == -1) {
                verdict["shape"] = row.shape;
                accepted.push_back(std::move(verdict));
            } else {
                verdict["reason"] = "Independent price-basis or numerical test failed";
                declined.push_back(std::move(verdict));
            }
        }
    }
    if (accepted.empty()) {
        return json{
            {"status", "withheld"}, {"accepted", accepted}, {"declined", declined}, {"calls", receipts}};
    }
    std::vector<std::vector<std::string>> shapes;
    for (const auto &r : accepted) shapes.push_back(r.at("shape").get<std::vector<std::string>>());
    json patterns = wording_build_patterns(shapes);
    for (const auto &row : ready) {
        auto sig = wording_signature(row.negative, aliases);
        if (sig.has_value() && wording_matches(sig->second, patterns).has_value()) {
            return json{
                {"status", "withheld"},
                {"reason", "Candidate accepts a changed price basis"},
                {"declined", declined},
                {"calls", receipts},
            };
        }
    }
    return json{
        {"status", "qualified"},
        {"graph_id", src.at("id")},
        {"source_id", src.at("source_id")},
        {"patterns", std::move(patterns)},
        {"accepted", std::move(accepted)},
        {"declined", std::move(declined)},
        {"calls", std::move(receipts)},
    };
}

} // namespace

json wording_teach_cpp(const fs::path &store_dir, const json &req, const TeacherClient &tc) {
    static const std::regex kIdRe(R"(^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$)");
    if (!req.is_object()) throw std::invalid_argument("Invalid purchase wording lesson");
    // Support replay mode when replay_evidence is provided
    if (req.contains("replay_evidence") && req["replay_evidence"].is_string()) {
        std::string lesson_id = req.at("lesson_id").get<std::string>();
        if (!std::regex_match(lesson_id, kIdRe))
            throw std::invalid_argument("Invalid wording lesson name");
        fs::path job = expand_and_resolve(req["replay_evidence"].get<std::string>()) / "jobs" / lesson_id;
        json request = read_json_file(job / "request.json");
        if (request.value("version", "") != kWordingVersion ||
            request.value("lesson_id", "") != lesson_id)
            throw std::invalid_argument("Wording evidence IDs disagree");
        fs::path dest = store_dir / kWordingFolder / "jobs" / lesson_id;
        ensure_dir(dest);
        FileLock lk(dest / "learn.lock");
        StoreGuard sg(store_dir);
        json result = wording_run(store_dir, sg.handle, job, request, tc, true);
        if (json::parse(canonical_json(result)) != read_json_file(job / "result.json") ||
            result.value("status", "") != "qualified")
            throw std::invalid_argument("Wording evidence did not reproduce admission");
        std::error_code ec;
        for (const auto &entry : fs::directory_iterator(job, ec)) {
            if (entry.path().extension() != ".json") continue;
            fs::path copy = dest / entry.path().filename();
            if (fs::exists(copy, ec)) {
                bool f1 = false, f2 = false;
                if (read_file_bytes(copy, f1) != read_file_bytes(entry.path(), f2))
                    throw std::invalid_argument("Conflicting wording evidence");
            }
        }
        for (const auto &entry : fs::directory_iterator(job, ec)) {
            if (entry.path().extension() != ".json") continue;
            fs::path copy = dest / entry.path().filename();
            if (!fs::exists(copy, ec)) save_json_atomic(copy, read_json_file(entry.path()));
        }
        wording_install(store_dir, request, result);
        return result;
    }

    if (!req.contains("lesson_id") || !req["lesson_id"].is_string() ||
        !std::regex_match(req["lesson_id"].get<std::string>(), kIdRe) ||
        !req.contains("graph_id") || !req["graph_id"].is_string() ||
        !is_hex64(req["graph_id"].get<std::string>()) || !req.contains("prompts") ||
        !req["prompts"].is_array() || req["prompts"].empty() || req["prompts"].size() > 3) {
        throw std::invalid_argument("Invalid purchase wording lesson");
    }
    std::string curriculum = req.value("curriculum", "paraphrases");
    if (curriculum != "paraphrases" && curriculum != "roles" && curriculum != "scaffold")
        throw std::invalid_argument("Invalid purchase wording lesson");
    for (const auto &p : req["prompts"]) {
        if (!p.is_string()) throw std::invalid_argument("Invalid purchase wording lesson");
        int n = utf8_cp_len(p.get<std::string>());
        if (n < 1 || n > 512) throw std::invalid_argument("Invalid purchase wording lesson");
    }
    std::string lesson_id = req["lesson_id"].get<std::string>();
    std::string graph_id = req["graph_id"].get<std::string>();
    StoreGuard sg(store_dir);
    auto [src, _nouns] = wording_source(store_dir, sg.handle, graph_id);
    json request = {
        {"version", kWordingVersion},
        {"lesson_id", lesson_id},
        {"graph_id", graph_id},
        {"source_id", src.at("source_id")},
        {"prompts", req["prompts"]},
        {"teacher", tc.teacher_configuration()},
    };
    if (curriculum != "paraphrases") request["curriculum"] = curriculum;
    fs::path job = store_dir / kWordingFolder / "jobs" / lesson_id;
    ensure_dir(job);
    FileLock lk(job / "learn.lock");
    if (!tc.cb && !tc.skip_headroom) require_headroom_cpp();
    fs::path rpath = job / "request.json";
    std::error_code ec;
    if (fs::exists(rpath, ec) && read_json_file(rpath) != request)
        throw std::invalid_argument("Wording lesson ID already assigned");
    if (!fs::exists(rpath, ec)) save_json_atomic(rpath, request);
    bool is_replay = fs::is_regular_file(job / "result.json", ec);
    json result = wording_run(store_dir, sg.handle, job, request, tc, is_replay);
    save_json_atomic(job / "result.json", result);
    if (!tc.cb && !tc.skip_headroom) require_headroom_cpp();
    wording_install(store_dir, request, result);
    return result;
}

/* ============================================================================
 * moc_purchase_operator_lessons.py
 * ============================================================================ */

fs::path operator_lessons_folder(const fs::path &store_dir, const TeacherClient &tc) {
    return store_dir / "purchase-role-evidence" / kOperatorLessonsVersion /
           contract_id_cpp(tc.teacher_configuration());
}

std::vector<json> operator_lessons_author(const fs::path &d, const std::string &role, int i,
                                          const TeacherClient &tc) {
    struct TaskSpec {
        std::string prompt;
        std::map<std::string, std::string> slots;
        std::vector<std::string> expected_scalars;
    };
    static const std::map<std::string, TaskSpec> kTask = {
        {"total",
         {"Report the total paid for the merchandise as $44. Do not state item names, individual "
          "charges or quantities. For the contrary version, state clearly that $44 was a service "
          "charge only and excludes all merchandise.",
          {{"total", "$44"}},
          {"$44"}}},
        {"unit",
         {"State the individual price of a plate as $5. Use the name \xE2\x80\x9Cplate\xE2\x80\x9D once. "
          "For the contrary version, make $5 the price of all the plates combined.",
          {{"known_unit_price", "$5"}, {"owner", "plate"}},
          {"$5"}}},
        {"goal",
         {"Request the price of one cup. Use \xE2\x80\x9C" "cup\xE2\x80\x9D once. "
          "For the contrary version, ask how much all the cups cost together.",
          {{"target", "cup"}},
          {}}},
    };
    static const char *kVoices[3] = {
        "brief conversational English with varied verb constructions",
        "concise printed receipts and stockroom notes with purchases described in the past tense",
        "natural requests made by a shopper to another person, without using schoolbook wording"};

    const auto &spec = kTask.at(role);
    fs::path job = d / (role + "-" + std::to_string(i));
    ensure_dir(job);
    std::string system =
        "Write three distinct and concise phrasings of one piece of an ordinary word problem. "
        "Each phrase may be a short sentence or an independent clause with 3 to 14 words. No "
        "quoted dialogue, labels, meta-instructions or invented facts. For each give its positive "
        "wording, a short decisive verbatim anchor from it (exclude product names, numerals and "
        "dollar amounts), and a nearly matching contrary sentence with the specified different "
        "meaning. Return only the requested fields.";
    std::vector<std::pair<std::string, json>> props;
    for (char c : {'a', 'b', 'c'}) {
        for (const char *k : {"_text", "_anchor", "_contrary"}) {
            props.emplace_back(std::string(1, c) + k, schema_string());
        }
    }
    auto [uid, data] = tc.guard_call(
        job, "author", system,
        spec.prompt + " Voice: " + kVoices[i] + ". Preserve the supplied dollar notation and item names.",
        schema_obj(props));

    static const std::regex kScalarRe(R"(\$?\d+(?:\.\d+)?)");
    static const std::regex kLeadReqRe(R"(^(?:please|could you|i need|can you|report that)\b)",
                                       std::regex::icase);
    static const std::regex kMetaRe(R"(\b(?:instead|contrary|original|first version)\b)",
                                    std::regex::icase);

    auto find_all_slots = [](std::string_view hay, std::string_view needle) {
        auto uh = utf8_to_u32(hay);
        auto un = utf8_to_u32(needle);
        auto off = utf8_cp_offsets(hay);
        std::vector<std::tuple<int, int, std::string>> hits;
        for (size_t pos = 0; pos + un.size() <= uh.size(); ++pos) {
            bool eq = true;
            for (size_t k = 0; k < un.size(); ++k) {
                char32_t a = uh[pos + k], b = un[k];
                if (a >= 'A' && a <= 'Z') a += 32;
                if (b >= 'A' && b <= 'Z') b += 32;
                if (a != b) {
                    eq = false;
                    break;
                }
            }
            if (!eq) continue;
            bool l_ok = (pos == 0) || !is_word_cp_local(uh[pos - 1]);
            bool r_ok = (pos + un.size() == uh.size()) || !is_word_cp_local(uh[pos + un.size()]);
            if (l_ok && r_ok) {
                hits.emplace_back(static_cast<int>(pos), static_cast<int>(pos + un.size()),
                                  cp_slice(hay, off, static_cast<int>(pos),
                                           static_cast<int>(pos + un.size())));
                pos += un.size() - 1;
            }
        }
        return hits;
    };

    std::vector<json> accepted;
    for (char c : {'a', 'b', 'c'}) {
        std::string p(1, c);
        std::string text = trim_ws(strip_chars(trim_ws(data.value(p + "_text", "")), "\""));
        std::string anchor = trim_ws(strip_chars(trim_ws(data.value(p + "_anchor", "")), "\""));
        std::string opposite = trim_ws(strip_chars(trim_ws(data.value(p + "_contrary", "")), "\""));
        auto tw = split_ws(text), ow = split_ws(opposite), aw = split_ws(anchor);
        if (tw.size() < 2 || tw.size() > 24 || ow.size() > 25 || aw.size() > 8 || anchor.empty())
            continue;
        std::string t_cf = utf8_casefold(text);
        std::string a_cf = utf8_casefold(anchor);
        if (t_cf == utf8_casefold(opposite)) continue;
        // Count occurrences of anchor in text
        int acnt = 0;
        size_t pos = 0;
        while ((pos = t_cf.find(a_cf, pos)) != std::string::npos) {
            ++acnt;
            pos += a_cf.size();
        }
        if (acnt != 1) continue;
        // Split anchor at verified slot spans
        std::vector<std::pair<int, int>> cuts;
        for (const auto &[_, v] : spec.slots) {
            for (const auto &[a, b, __] : find_all_slots(anchor, v)) cuts.emplace_back(a, b);
        }
        std::sort(cuts.begin(), cuts.end());
        auto aoff = utf8_cp_offsets(anchor);
        int alen = utf8_cp_len(anchor);
        std::vector<std::string> anchors;
        int cur = 0;
        for (const auto &[a, b] : cuts) {
            if (a > cur) {
                std::string piece = strip_chars(cp_slice(anchor, aoff, cur, a), " .?!-");
                if (!piece.empty()) anchors.push_back(piece);
            }
            cur = std::max(cur, b);
        }
        if (cur < alen) {
            std::string piece = strip_chars(cp_slice(anchor, aoff, cur, alen), " .?!-");
            if (!piece.empty()) anchors.push_back(piece);
        }
        if (anchors.empty()) continue;
        if (role != "goal" &&
            (text.find('?') != std::string::npos || std::regex_search(text, kLeadReqRe)))
            continue;
        json offsets = json::object();
        bool valid = true;
        for (const auto &[name, v] : spec.slots) {
            auto hits = find_all_slots(text, v);
            if (hits.size() != 1) {
                valid = false;
                break;
            }
            offsets[name] = std::get<2>(hits[0]);
        }
        if (!valid) continue;
        std::vector<std::string> sc_t, sc_o;
        for (std::sregex_iterator it(text.begin(), text.end(), kScalarRe), end; it != end; ++it)
            sc_t.push_back((*it)[0].str());
        for (std::sregex_iterator it(opposite.begin(), opposite.end(), kScalarRe), end; it != end; ++it)
            sc_o.push_back((*it)[0].str());
        if (sc_t != spec.expected_scalars || sc_o != spec.expected_scalars) continue;
        if (std::regex_search(text, kMetaRe)) continue;
        accepted.push_back(json{
            {"role", role},
            {"text", text},
            {"slots", std::move(offsets)},
            {"anchors", std::move(anchors)},
            {"contrary", opposite},
            {"author", uid},
        });
    }
    return accepted;
}

json operator_lessons_check(const fs::path &d, const json &row, const TeacherClient &tc) {
    std::string text = row.at("text").get<std::string>();
    std::string role = row.at("role").get<std::string>();
    std::string contrary = row.at("contrary").get<std::string>();
    std::string h_in = role + std::string(1, '\0') + text + std::string(1, '\0') + contrary;
    fs::path case_dir = d / "checks" / sha256_hex(h_in);
    ensure_dir(case_dir);

    auto story = [&](const std::string &expr, int k, int u, int p, int t) {
        std::string e = rstrip_chars(trim_ws(expr), ".?!");
        if (role == "total") e = replace_all(e, "$44", "$" + std::to_string(t));
        if (role == "unit") e = replace_all(e, "$5", "$" + std::to_string(p));
        std::vector<std::string> parts = {
            "I bought " + std::to_string(k) + " plates and " + std::to_string(u) +
                " cups as a single order.",
            (role == "total") ? e : ("I paid $" + std::to_string(t) + " in total for those goods"),
            (role == "unit") ? e : ("Each plate cost $" + std::to_string(p)),
            (role == "goal") ? e : std::string("What is the price of one cup"),
        };
        for (auto &pt : parts) pt = rstrip_chars(pt, ".");
        return join_vec(parts, ". ") + "?";
    };

    auto judge = [&](const std::string &name, const std::string &q) -> std::pair<std::string, json> {
        auto [uid, data] = tc.guard_call(
            case_dir, name,
            "Solve exactly what this ordinary shopper asks, including which amount is requested. "
            "Give its exact value in cents as digits, without a currency sign. If the facts do not "
            "uniquely determine that amount, output UNKNOWN. Think carefully about units and what "
            "the payment covers.",
            q, schema_obj({{"answer_cents", schema_string()}}));
        std::string ans = trim_ws(data.value("answer_cents", ""));
        if (ascii_lower(ans) == "unknown") return {uid, json("UNKNOWN")};
        if (ans.size() >= 1 && ans.size() <= 8 && is_ascii_digits(ans))
            return {uid, json(std::stoll(ans))};
        return {uid, json(nullptr)};
    };

    json opp_exp = (role == "total") ? json("UNKNOWN") : json(role == "unit" ? 1950 : 2400);
    struct Trial {
        std::string name;
        int k, u, p, t;
        std::string expr;
        json expected;
    };
    std::vector<Trial> trials = {
        {"positive", 4, 2, 5, 44, text, json(1200)},
        {"changed", 2, 3, 8, 58, text, json(1400)},
        {"opposite", 4, 2, 5, 44, contrary, opp_exp},
    };
    json calls = json::array();
    for (const auto &tr : trials) {
        std::string request = story(tr.expr, tr.k, tr.u, tr.p, tr.t);
        auto [uid, value] = judge(tr.name, request);
        json dissent = json::array();
        if (value != tr.expected && tr.expected != json("UNKNOWN")) {
            dissent.push_back(json{{"teacher_id", uid}, {"answer", value}});
            auto [mid, mval] = receipt_money(case_dir, tr.name + "-worked-recheck", request, tc);
            uid = mid.value_or("");
            value = mval.has_value() ? json(*mval) : json(nullptr);
        }
        calls.push_back(json{
            {"kind", tr.name},
            {"expected", tr.expected},
            {"observed", value},
            {"teacher_id", uid},
            {"prompt", request},
            {"dissent", dissent},
        });
        if (value != tr.expected) break;
    }
    bool qualified = calls.size() == 3;
    if (qualified) {
        for (const auto &x : calls) {
            if (x["expected"] != x["observed"]) {
                qualified = false;
                break;
            }
        }
    }
    json result = row;
    result["qualified"] = qualified;
    json ev = json::array({row.at("author")});
    for (const auto &x : calls) ev.push_back(x.at("teacher_id"));
    result["evidence"] = std::move(ev);
    result["checks"] = std::move(calls);
    save_json_atomic(case_dir / "qualification.json", result);
    return result;
}

std::vector<json> operator_lessons_acquire(const fs::path &store_dir, const TeacherClient &tc) {
    fs::path root = operator_lessons_folder(store_dir, tc);
    ensure_dir(root);
    FileLock lk(root / "trainer.lock", true);
    fs::path table = root / "qualified.json";
    fs::path seal = root / "complete.json";
    std::error_code ec;
    if (fs::is_regular_file(seal, ec) && fs::is_regular_file(table, ec)) {
        bool found = false;
        auto data = read_file_bytes(table, found);
        if (found && read_json_file(seal).value("sha256", "") == sha256_hex_bytes(data)) {
            return json::parse(data.begin(), data.end()).get<std::vector<json>>();
        }
    }
    std::map<std::tuple<std::string, std::string, std::string>, json> candidates;
    std::vector<std::tuple<std::string, std::string, std::string>> order;
    for (int i = 0; i < 3; ++i) {
        for (const std::string &role : {std::string("total"), std::string("unit"), std::string("goal")}) {
            for (const auto &row : operator_lessons_author(root, role, i, tc)) {
                auto key = std::make_tuple(role, row.at("text").get<std::string>(),
                                           row.at("contrary").get<std::string>());
                if (!candidates.count(key)) {
                    candidates[key] = row;
                    order.push_back(key);
                }
            }
        }
    }
    std::vector<json> rows;
    for (const auto &key : order) {
        if (!tc.cb && !tc.skip_headroom) require_headroom_cpp();
        json res = operator_lessons_check(root, candidates.at(key), tc);
        if (res.value("qualified", false)) rows.push_back(std::move(res));
        save_json_atomic(table, rows);
    }
    std::map<std::pair<std::string, std::string>, size_t> unique_idx;
    std::vector<json> dedup;
    for (auto &row : rows) {
        auto id = std::make_pair(row.at("role").get<std::string>(), row.at("text").get<std::string>());
        auto it = unique_idx.find(id);
        if (it == unique_idx.end()) {
            unique_idx[id] = dedup.size();
            dedup.push_back(std::move(row));
        } else {
            json &first = dedup[it->second];
            std::set<std::string> seen;
            json merged = json::array();
            for (const auto &e : first["evidence"]) {
                if (seen.insert(e.get<std::string>()).second) merged.push_back(e);
            }
            for (const auto &e : row["evidence"]) {
                if (seen.insert(e.get<std::string>()).second) merged.push_back(e);
            }
            first["evidence"] = std::move(merged);
        }
    }
    save_json_atomic(table, dedup);
    bool f = false;
    auto tbytes = read_file_bytes(table, f);
    save_json_atomic(seal, json{
                               {"sha256", sha256_hex_bytes(tbytes)},
                               {"operators", dedup.size()},
                               {"candidates", candidates.size()},
                           });
    return dedup;
}

/* ============================================================================
 * moc_purchase_relation_teacher.py
 * ============================================================================ */

fs::path relation_teacher_directory(const fs::path &store_dir, const TeacherClient &tc) {
    return store_dir / "purchase-role-evidence" / kRelationTeacherVersion /
           contract_id_cpp(tc.teacher_configuration());
}

namespace {

std::map<std::string, std::pair<std::string, std::string>> rt_annotate(
    const fs::path &folder, const std::vector<std::string> &terms, int view,
    const TeacherClient &tc) {
    std::vector<std::string> items = terms;
    std::sort(items.begin(), items.end());
    PyRandom rng(static_cast<uint32_t>(2501 + view));
    rng.shuffle(items);

    std::vector<std::pair<std::string, std::string>> labels;
    std::string instruction;
    if (view == 0) {
        labels = relation_categories_ordered();
        labels.emplace_back("OTHER", "other, ambiguous or has no informative meaning");
        instruction =
            "Classify each term in ordinary retail arithmetic. Judge each independently. Select "
            "the central meaning, or OTHER.";
    } else {
        labels = relation_consequences_ordered();
        instruction =
            "You check an accountant's reading of a purchase. For each fragment select the action "
            "it supports. If it might modify the price, include fees or change scope, choose "
            "CHANGE. If it is merely a grammatical word, or none fit, use OTHER.";
    }
    std::vector<std::string> label_names;
    for (const auto &[k, v] : labels) {
        instruction += "\n" + k + ": " + v;
        label_names.push_back(k);
    }
    std::map<std::string, std::pair<std::string, std::string>> out;
    for (size_t i = 0; i < items.size(); i += 8) {
        json pairs = json::object();
        std::vector<std::pair<std::string, json>> props;
        for (size_t j = 0; j < 8 && i + j < items.size(); ++j) {
            std::string pk = "p" + std::to_string(j);
            pairs[pk] = items[i + j];
            props.emplace_back(pk, schema_enum(label_names));
        }
        std::string task = py_json_dumps(pairs, false, true);
        std::string tag = sha256_hex(task).substr(0, 16);
        auto [uid, classifications] =
            tc.guard_call(folder, "judge" + std::to_string(view) + "-" + tag, instruction, task,
                          schema_obj(props));
        for (auto it = pairs.begin(); it != pairs.end(); ++it) {
            out[it.value().get<std::string>()] = {
                classifications.at(it.key()).get<std::string>(), uid};
        }
    }
    return out;
}

json rt_scene_words(const fs::path &root, anpm_store *store, const TeacherClient &tc) {
    fs::path path = root / "context-words.json";
    std::error_code ec;
    if (fs::exists(path, ec)) return read_json_file(path);
    std::map<std::string, std::set<std::string>> origin;
    if (store) {
        auto active = purchase_roles_latest(store);
        if (active.has_value()) {
            const auto &m = purchase_roles_decode(active->second)->model();
            for (const auto &row : m.at("sentences")) {
                std::string uid = row[0].get<std::string>();
                for (const auto &term_j : row[2]) {
                    std::string term = term_j.get<std::string>();
                    if (is_unicode_alpha_str(term) && !lf_function().count(term))
                        origin[term].insert(uid);
                }
            }
        }
    }
    static const char *kNotions[8] = {
        "Places or businesses in which someone may buy things",
        "Organizations that might buy things for their members",
        "Natural short imperatives to request the result of a money calculation",
        "Normal everyday verbs and verb phrases that an item or basket price can be the subject of",
        "Simple past tense or verb phrase for reporting a settled payment or full bill amount",
        "Quantity selectors in retail English denoting a single unit or the cost of one piece",
        "Simple expressions for the combined amount of money or combined goods",
        "Dangerous extra price components, partial payments, adjustments or uncertainty",
    };
    static const std::regex kTermRe(R"(^[a-z]+(?:[ -][a-z]+){0,3}$)");
    std::vector<std::pair<std::string, json>> cprops;
    for (int i = 0; i < 12; ++i) cprops.emplace_back("c" + std::to_string(i), schema_string());
    json cschema = schema_obj(cprops);
    for (int n = 0; n < 8; ++n) {
        auto [uid, data] = tc.guard_call(
            root, "context" + std::to_string(n),
            "Supply twelve distinct familiar English words or phrases, one per field. "
            "Use short realistic wordings for a shopper doing arithmetic. No explanations or prices.",
            kNotions[n], cschema);
        for (auto it = data.begin(); it != data.end(); ++it) {
            if (!it.value().is_string()) continue;
            std::string s = collapse_ws(ascii_lower(it.value().get<std::string>()));
            if (std::regex_match(s, kTermRe)) origin[s].insert(uid);
        }
    }
    std::vector<std::string> terms;
    for (const auto &[k, _] : origin) terms.push_back(k);
    auto first = rt_annotate(root, terms, 0, tc);
    auto second = rt_annotate(root, terms, 1, tc);
    json answers = json::object();
    for (const auto &[term, ids] : origin) {
        const auto &[a, x] = first.at(term);
        const auto &[b, y] = second.at(term);
        bool accepted = (a == b && relation_categories().count(a) > 0);
        answers[term] = json{
            {"role", a},
            {"other", b},
            {"source", *ids.begin()},
            {"evidence", json::array({x, y})},
            {"accepted", accepted},
        };
    }
    save_json_atomic(path, answers);
    return answers;
}

json rt_predicate_words(const fs::path &root, const TeacherClient &tc) {
    fs::path path = root / "predicates.json";
    std::error_code ec;
    if (fs::is_regular_file(path, ec)) return read_json_file(path);
    static const std::vector<std::pair<std::string, std::string>> kContexts = {
        {"ACTOR", "Realistic people, small groups and establishments making purchases. 'The __ bought some goods.'"},
        {"PLACE", "Everyday events, places or checkouts where purchases take place. 'At the __ I bought some goods.'"},
        {"COMMAND", "Short instructions. '__ the price of one item.' No approximation and no changed price."},
        {"PRICE", "Idiomatic predicates for the monetary cost. 'The goods __ $40.' Include colloquial past tenses."},
        {"TOTAL", "Modifiers that unambiguously mean the price for ALL the goods. 'I spent $40 __.'"},
        {"UNIT", "Modifiers of an amount specifying the price of ONE item, as in 'These cost $5 __.'"},
        {"OTHER", "Words implying partial or additional costs, qualifying discounts, groups, ambiguity, approximation or unrelated meanings."},
    };
    static const std::regex kPredRe(R"(^[a-z]+(?: [a-z]+){0,3}$)");
    std::vector<std::pair<std::string, json>> pprops;
    for (int j = 0; j < 12; ++j) pprops.emplace_back("p" + std::to_string(j), schema_string());
    json pschema = schema_obj(pprops);

    std::map<std::string, std::vector<std::pair<std::string, std::string>>> candidates;
    for (const auto &[tag, meaning] : kContexts) {
        auto [uid, data] = tc.guard_call(
            root, "slot-author-" + tag,
            "Give twelve different short expressions in English. For the example replace the blank "
            "with the expression. Write just the words that fit in the blank, without punctuation. "
            "Choose varied, simple wording.",
            meaning, pschema);
        for (auto it = data.begin(); it != data.end(); ++it) {
            if (!it.value().is_string()) continue;
            std::string phrase = collapse_ws(ascii_lower(it.value().get<std::string>()));
            if (std::regex_match(phrase, kPredRe)) candidates[phrase].emplace_back(tag, uid);
        }
    }
    json result = json::object();
    std::vector<std::string> cand_keys;
    for (const auto &[p, sources] : candidates) {
        cand_keys.push_back(p);
        json arr = json::array();
        for (const auto &[t, u] : sources) arr.push_back(json::array({t, u}));
        result[p] = json{{"authors", std::move(arr)}, {"readings", json::array()}};
    }
    std::map<std::string, std::string> ctx_map(kContexts.begin(), kContexts.end());
    for (int view = 0; view < 2; ++view) {
        std::vector<std::string> choices;
        for (const auto &[t, _] : kContexts) choices.push_back(t);
        if (view == 1) std::reverse(choices.begin(), choices.end());
        std::string instruction =
            (view == 0)
                ? "Assign ONE grammatical meaning to each fragment in a purchase problem."
                : "Decide which role each expression safely fills in a purchase. Do not change "
                  "the problem being solved.";
        instruction += " If ambiguous, modified, uncertain or with extra costs choose OTHER.\n";
        for (size_t ci = 0; ci < choices.size(); ++ci) {
            if (ci > 0) instruction += "\n";
            instruction += choices[ci] + ": " + ctx_map[choices[ci]];
        }
        auto items = cand_keys;
        PyRandom rng(static_cast<uint32_t>(view));
        rng.shuffle(items);
        for (size_t i = 0; i < items.size(); i += 8) {
            json block = json::object();
            std::vector<std::pair<std::string, json>> bprops;
            for (size_t j = 0; j < 8 && i + j < items.size(); ++j) {
                std::string k = "p" + std::to_string(j);
                block[k] = items[i + j];
                bprops.emplace_back(k, schema_enum(choices));
            }
            auto [uid, tags] = tc.guard_call(
                root, "slot-verifier-" + std::to_string(view) + "-" + std::to_string(i),
                instruction, py_json_dumps(block, false, true), schema_obj(bprops));
            for (auto it = block.begin(); it != block.end(); ++it) {
                result[it.value().get<std::string>()]["readings"].push_back(
                    json::array({tags.at(it.key()), uid}));
            }
        }
    }
    for (auto it = result.begin(); it != result.end(); ++it) {
        std::set<std::string> agreed;
        for (const auto &a : it.value()["authors"]) agreed.insert(a[0].get<std::string>());
        for (const auto &r : it.value()["readings"]) agreed.insert(r[0].get<std::string>());
        it.value()["label"] = (agreed.size() == 1) ? *agreed.begin() : "OTHER";
    }
    save_json_atomic(path, result);
    return result;
}

} // namespace

json relation_teacher_acquire(const fs::path &store_dir, anpm_store *store,
                              const TeacherClient &tc) {
    fs::path root = relation_teacher_directory(store_dir, tc);
    ensure_dir(root);
    FileLock lk(root / "build.lock");
    fs::path archive = root / "lexical-evidence.json";
    json records;
    std::error_code ec;
    if (fs::exists(archive, ec)) {
        records = read_json_file(archive);
    } else {
        std::map<std::string, std::vector<std::pair<std::string, std::string>>> origin;
        static const std::regex kTermRe(R"(^[a-z]+(?:[ -][a-z]+){0,3}$)");
        std::vector<std::pair<std::string, json>> aprops;
        for (int i = 0; i < 12; ++i) aprops.emplace_back("a" + std::to_string(i), schema_string());
        json aschema = schema_obj(aprops);
        for (const auto &[category, gloss] : relation_categories_ordered()) {
            for (const std::string &reg : {std::string("single common English words"),
                                           std::string("short phrases, generally two or three words")}) {
                auto [uid, values] = tc.guard_call(
                    root, category + std::to_string(reg.size()),
                    "Teach a small English reader how shoppers phrase arithmetic word problems. "
                    "Give twelve varied short expressions used verbatim in ordinary speech. "
                    "Exclude numerals, contextual examples, placeholders, and explanations.",
                    "Meaning: " + gloss + ". Format: " + reg + ". Do not name any specific product.",
                    aschema);
                for (auto it = values.begin(); it != values.end(); ++it) {
                    if (!it.value().is_string()) continue;
                    std::string term = collapse_ws(ascii_lower(it.value().get<std::string>()));
                    if (std::regex_match(term, kTermRe)) origin[term].emplace_back(category, uid);
                }
            }
        }
        std::vector<std::string> cand_terms;
        for (const auto &[k, _] : origin) cand_terms.push_back(k);
        auto first = rt_annotate(root, cand_terms, 0, tc);
        auto second = rt_annotate(root, cand_terms, 1, tc);
        records = json::array();
        for (const auto &[term, authors] : origin) {
            const auto &[role, r1] = first.at(term);
            const auto &[role2, r2] = second.at(term);
            bool authored = false;
            json auth_j = json::array();
            for (const auto &[lbl, uid] : authors) {
                if (lbl == role) authored = true;
                auth_j.push_back(json::array({lbl, uid}));
            }
            records.push_back(json{
                {"word", term},
                {"accepted", role == role2 && authored},
                {"authors", std::move(auth_j)},
                {"category", role},
                {"second", role2},
                {"receipts", json::array({r1, r2})},
            });
        }
        save_json_atomic(archive, records);
    }
    bool fa = false;
    std::string digest = sha256_hex_bytes(read_file_bytes(archive, fa));
    json lexicon = json::array();
    std::set<std::string> seen;
    for (const auto &r : records) {
        if (r.value("accepted", false)) {
            std::string w = r.at("word").get<std::string>();
            seen.insert(w);
            lexicon.push_back(json::array({w, r.at("category")}));
        }
    }
    json context = rt_scene_words(root, store, tc);
    for (auto it = context.begin(); it != context.end(); ++it) {
        if (it.value().value("accepted", false) && !seen.count(it.key())) {
            lexicon.push_back(json::array({it.key(), it.value().at("role")}));
        }
    }
    bool fc = false;
    std::string ctx_ev = sha256_hex_bytes(read_file_bytes(root / "context-words.json", fc));
    json terms = rt_predicate_words(root, tc);
    std::vector<std::pair<std::string, std::string>> slots_vec;
    for (auto it = terms.begin(); it != terms.end(); ++it) {
        std::string lbl = it.value().value("label", "OTHER");
        if (lbl != "OTHER") slots_vec.emplace_back(it.key(), lbl);
    }
    std::sort(slots_vec.begin(), slots_vec.end());
    json slots_j = json::array();
    for (const auto &[text, lbl] : slots_vec) slots_j.push_back(json::array({text, lbl}));
    bool fp = false;
    std::string slot_ev = sha256_hex_bytes(read_file_bytes(root / "predicates.json", fp));
    json compact = {
        {"version", kRelationTeacherVersion},
        {"evidence", digest},
        {"lexicon", std::move(lexicon)},
        {"context_evidence", ctx_ev},
        {"slots", std::move(slots_j)},
        {"slot_evidence", slot_ev},
    };
    save_json_atomic(root / "compiled.json", compact);
    return compact;
}

/* ============================================================================
 * moc_purchase_curriculum.py
 * ============================================================================ */

namespace {

const std::map<std::string, int64_t> &curr_original() {
    static const std::map<std::string, int64_t> m = {
        {"known_quantity", 4}, {"unknown_quantity", 2}, {"known_unit_price", 5}, {"total", 44}};
    return m;
}
const std::map<std::string, int64_t> &curr_changed() {
    static const std::map<std::string, int64_t> m = {
        {"known_quantity", 6}, {"unknown_quantity", 3}, {"known_unit_price", 4}, {"total", 81}};
    return m;
}
const std::vector<std::pair<std::string, std::string>> &curr_pairs() {
    static const std::vector<std::pair<std::string, std::string>> p = {
        {"plate", "cup"}, {"pen", "ruler"}, {"bag", "shirt"},
        {"lamp", "clock"}, {"book", "folder"}, {"bowl", "vase"}};
    return p;
}

} // namespace

fs::path curriculum_folder(const fs::path &store_dir, const TeacherClient &tc) {
    return store_dir / "purchase-role-evidence" / kCurriculumVersion /
           contract_id_cpp(tc.teacher_configuration());
}

std::optional<json> curriculum_ground(const std::string &author, const std::string &k,
                                      const std::string &u, const std::string &text,
                                      int index, const TeacherClient &tc,
                                      bool allow_imperative) {
    int cp_len = utf8_cp_len(text);
    bool q_end = !text.empty() && text.back() == '?' && std::count(text.begin(), text.end(), '?') == 1;
    bool imp_end = allow_imperative && !text.empty() && text.back() == '.' &&
                   text.find('?') == std::string::npos;
    if (!(cp_len > 25 && cp_len < 600) || !(q_end || imp_end)) return std::nullopt;
    auto tu = utf8_to_u32(text);
    auto offsets = utf8_cp_offsets(text);
    std::vector<std::pair<int, int>> bounds;
    for (size_t i = 0; i < tu.size(); ++i) {
        if ((tu[i] == '.' || tu[i] == '!' || tu[i] == '?') &&
            (i + 1 == tu.size() || is_unicode_space_cp(tu[i + 1]))) {
            int start = bounds.empty() ? 0 : bounds.back().second;
            while (start < static_cast<int>(tu.size()) && is_unicode_space_cp(tu[static_cast<size_t>(start)]))
                ++start;
            bounds.emplace_back(start, static_cast<int>(i + 1));
        }
    }
    if (bounds.empty() || bounds.size() > 7 || bounds.back().second != cp_len) return std::nullopt;

    // nums = (?<![A-Za-z0-9.])\$?\d+(?:\.\d{1,2})?(?![A-Za-z0-9])
    struct NumHit {
        int start, end;
        std::string text;
    };
    std::vector<NumHit> nums;
    size_t i = 0;
    while (i < tu.size()) {
        bool left_ok = (i == 0) ||
                       !((tu[i - 1] >= 'A' && tu[i - 1] <= 'Z') ||
                         (tu[i - 1] >= 'a' && tu[i - 1] <= 'z') ||
                         (tu[i - 1] >= '0' && tu[i - 1] <= '9') || tu[i - 1] == '.');
        if (!left_ok) {
            ++i;
            continue;
        }
        size_t j = i;
        if (tu[j] == '$') ++j;
        size_t d0 = j;
        while (j < tu.size() && tu[j] >= '0' && tu[j] <= '9') ++j;
        if (j > d0) {
            if (j + 1 < tu.size() && tu[j] == '.' && tu[j + 1] >= '0' && tu[j + 1] <= '9') {
                size_t fend = j + 1;
                while (fend < tu.size() && fend < j + 3 && tu[fend] >= '0' && tu[fend] <= '9')
                    ++fend;
                j = fend;
            }
            bool right_ok = (j == tu.size()) ||
                            !((tu[j] >= 'A' && tu[j] <= 'Z') || (tu[j] >= 'a' && tu[j] <= 'z') ||
                              (tu[j] >= '0' && tu[j] <= '9'));
            if (right_ok) {
                nums.push_back({static_cast<int>(i), static_cast<int>(j),
                                cp_slice(text, offsets, static_cast<int>(i), static_cast<int>(j))});
                i = j;
                continue;
            }
        }
        ++i;
    }
    if (nums.size() != 4) return std::nullopt;
    auto mk_span = [&](int a, int b) {
        return json{{"start", a}, {"end", b}, {"text", cp_slice(text, offsets, a, b)}};
    };
    json ports = json::object(), clauses = json::object();
    json items = {{"known", json::object()}, {"unknown", json::object()}};
    for (const auto &[role, value] : curr_original()) {
        bool cash = (role == "known_unit_price" || role == "total");
        std::vector<NumHit> hit;
        for (const auto &m : nums) {
            bool has_d = !m.text.empty() && m.text[0] == '$';
            if (has_d != cash) continue;
            std::string body = has_d ? m.text.substr(1) : m.text;
            if (Rat::parse(body) == Rat(value)) hit.push_back(m);
        }
        if (hit.size() != 1) return std::nullopt;
        json sp = mk_span(hit[0].start, hit[0].end);
        if (cash) sp["value"] = std::to_string(value);
        else sp["value"] = value;
        ports[role] = std::move(sp);
        std::vector<std::pair<int, int>> hs;
        for (const auto &[l, h] : bounds) {
            if (l <= hit[0].start && hit[0].end <= h) hs.emplace_back(l, h);
        }
        if (hs.size() != 1) return std::nullopt;
        clauses[role] = mk_span(hs[0].first, hs[0].second);
    }
    clauses["goal"] = mk_span(bounds.back().first, bounds.back().second);

    auto find_noun_spans = [&](const std::string &word) {
        auto uw = utf8_to_u32(word);
        std::vector<std::pair<int, int>> res;
        for (size_t pos = 0; pos + uw.size() <= tu.size(); ++pos) {
            bool eq = true;
            for (size_t z = 0; z < uw.size(); ++z) {
                char32_t a = tu[pos + z], b = uw[z];
                if (a >= 'A' && a <= 'Z') a += 32;
                if (b >= 'A' && b <= 'Z') b += 32;
                if (a != b) {
                    eq = false;
                    break;
                }
            }
            if (!eq) continue;
            size_t end = pos + uw.size();
            if (end < tu.size() && (tu[end] == 's' || tu[end] == 'S')) ++end;
            bool l_ok = (pos == 0) || !is_word_cp_local(tu[pos - 1]);
            bool r_ok = (end == tu.size()) || !is_word_cp_local(tu[end]);
            if (l_ok && r_ok) {
                res.emplace_back(static_cast<int>(pos), static_cast<int>(end));
                pos = end - 1;
            }
        }
        return res;
    };
    auto nk = find_noun_spans(k);
    auto nu = find_noun_spans(u);
    static const std::vector<std::tuple<std::string, std::string, std::string>> kSlots = {
        {"known_quantity", "known", "quantity"},
        {"unknown_quantity", "unknown", "quantity"},
        {"known_unit_price", "known", "unit_price"},
        {"goal", "unknown", "goal"},
    };
    for (const auto &[role, item, alias] : kSlots) {
        const json &seg = clauses[role];
        const auto &src_spans = (item == "known") ? nk : nu;
        std::vector<std::pair<int, int>> mentions;
        for (const auto &[a, b] : src_spans) {
            if (seg["start"].get<int>() <= a && b <= seg["end"].get<int>()) mentions.emplace_back(a, b);
        }
        if (mentions.empty()) return std::nullopt;
        if (mentions.size() > 1) {
            if (!ports.contains(role)) {
                if (!items[item].contains("quantity")) return std::nullopt;
                std::pair<int, int> qsp = {items[item]["quantity"]["start"].get<int>(),
                                           items[item]["quantity"]["end"].get<int>()};
                std::vector<std::pair<int, int>> other;
                for (const auto &m : mentions) {
                    if (m != qsp) other.push_back(m);
                }
                if (other.size() != 1) return std::nullopt;
                mentions = std::move(other);
            } else {
                int ns = ports[role]["start"].get<int>();
                int ne = ports[role]["end"].get<int>();
                std::sort(mentions.begin(), mentions.end(), [&](const auto &p1, const auto &p2) {
                    int d1 = std::min(std::abs(p1.first - ne), std::abs(p1.second - ns));
                    int d2 = std::min(std::abs(p2.first - ne), std::abs(p2.second - ns));
                    return d1 < d2;
                });
            }
        }
        items[item][alias] = mk_span(mentions[0].first, mentions[0].second);
    }
    // Check no unbound mentions
    for (const auto &[vec, lbl] :
         std::vector<std::pair<std::vector<std::pair<int, int>>, std::string>>{{nk, "known"}, {nu, "unknown"}}) {
        std::set<std::pair<int, int>> used;
        for (auto it = items[lbl].begin(); it != items[lbl].end(); ++it) {
            used.emplace(it.value()["start"].get<int>(), it.value()["end"].get<int>());
        }
        for (const auto &sp : vec) {
            if (!used.count(sp)) return std::nullopt;
        }
    }
    return json{
        {"prompt", text},
        {"qualified", false},
        {"source_id", sha256_hex(text)},
        {"teacher_id", author},
        {"teacher_identity", tc.teacher_configuration()},
        {"ports", std::move(ports)},
        {"items", std::move(items)},
        {"clauses", std::move(clauses)},
        {"goal", "unknown_unit_price"},
        {"scope", "two_line_no_adjustments"},
        {"evidence", json::array({author})},
        {"checks", json::array()},
        {"cents", 1200},
        {"source_kind",
         "Inkling-authored purchase with controlled item identities and ground-truth world"},
        {"design", index},
    };
}

std::string curriculum_change(const json &row, const std::map<std::string, int64_t> &world) {
    std::vector<std::tuple<int, int, std::string>> changes;
    for (auto it = row.at("ports").begin(); it != row.at("ports").end(); ++it) {
        std::string role = it.key();
        bool cash = (role == "total" || role == "known_unit_price");
        std::string rep = (cash ? "$" : "") + std::to_string(world.at(role));
        changes.emplace_back(it.value().at("start").get<int>(), it.value().at("end").get<int>(), rep);
    }
    return apply_cp_changes(row.at("prompt").get<std::string>(), std::move(changes));
}

bool curriculum_verify(const fs::path &root, json &row, const TeacherClient &tc) {
    json schema = schema_obj({
        {"request", schema_enum({"unit price of one identified item", "something else or unclear"})},
        {"given", schema_enum({"unit price of a single item", "price of a whole group or unclear"})},
        {"total", schema_enum({"whole cost of exactly the two given lines", "different basis or unclear"})},
    });
    std::string question = row.at("prompt").get<std::string>();
    char prefix[16];
    std::snprintf(prefix, sizeof(prefix), "%02d", row.at("design").get<int>());
    auto [tid, sem] = tc.guard_call(
        root, std::string(prefix) + "-scope",
        "Read literally. Label the actual requested deliverable, given price and total. Any "
        "additional goal, unknown charge, discount, or bundle ambiguity is a different basis or an "
        "unclear request.",
        question, schema);
    row["scope_labels"] = sem;
    row["evidence"].push_back(tid);
    row["qualified"] = false;
    json expected_sem = {
        {"request", "unit price of one identified item"},
        {"given", "unit price of a single item"},
        {"total", "whole cost of exactly the two given lines"},
    };
    if (sem != expected_sem) return false;

    auto exchanged = curr_changed();
    exchanged["known_quantity"] = 3;
    exchanged["unknown_quantity"] = 6;
    std::vector<std::pair<std::string, std::map<std::string, int64_t>>> worlds = {
        {"observed", curr_original()},
        {"altered", curr_changed()},
        {"exchanged", exchanged},
    };
    for (const auto &[name, world] : worlds) {
        std::string q = curriculum_change(row, world);
        Rat expected =
            Rat(100) * Rat(world.at("total") - world.at("known_quantity") * world.at("known_unit_price"),
                           world.at("unknown_quantity"));
        auto [cid, cents] = receipt_money(root, std::string(prefix) + "-" + name, q, tc);
        row["evidence"].push_back(cid.value_or(""));
        row["checks"].push_back(json{
            {"kind", name},
            {"teacher_id", cid.has_value() ? json(*cid) : json(nullptr)},
            {"cents", cents.has_value() ? json(*cents) : json(nullptr)},
            {"expected_cents", expected.to_int64()},
            {"prompt", q},
        });
        if (!cents.has_value() || Rat(*cents) != expected) return false;
    }
    row["qualified"] = true;
    return true;
}

std::string curriculum_example(const json &row, const std::string &k, const std::string &u) {
    std::map<std::pair<int, int>, std::string> changes;
    for (auto it = row.at("ports").begin(); it != row.at("ports").end(); ++it) {
        std::pair<int, int> key = {it.value().at("start").get<int>(), it.value().at("end").get<int>()};
        std::string txt = it.value().at("text").get<std::string>();
        bool has_d = txt.find('$') != std::string::npos;
        changes[key] = (has_d ? "$" : "") + std::to_string(curr_original().at(it.key()));
    }
    for (const auto &[label, noun] :
         std::vector<std::pair<std::string, std::string>>{{"known", k}, {"unknown", u}}) {
        for (auto it = row.at("items").at(label).begin(); it != row.at("items").at(label).end(); ++it) {
            std::string stxt = ascii_lower(trim_ws(it.value().at("text").get<std::string>()));
            std::string word = (it.key() == "quantity" || stxt.ends_with("s")) ? (noun + "s") : noun;
            std::pair<int, int> key = {it.value().at("start").get<int>(), it.value().at("end").get<int>()};
            changes.try_emplace(key, word);
        }
    }
    std::vector<std::tuple<int, int, std::string>> edits;
    for (const auto &[ab, w] : changes) edits.emplace_back(ab.first, ab.second, w);
    return apply_cp_changes(row.at("prompt").get<std::string>(), std::move(edits));
}

std::vector<json> curriculum_acquire(const fs::path &store_dir, const TeacherClient &tc, int limit) {
    static const std::vector<std::vector<std::vector<std::string>>> kDesigns = {
        {{"total", "known_quantity", "unknown_quantity"}, {"known_unit_price"}, {"goal"}},
        {{"known_quantity", "unknown_quantity"}, {"total"}, {"known_unit_price"}, {"goal"}},
        {{"known_quantity", "known_unit_price"}, {"unknown_quantity"}, {"total"}, {"goal"}},
        {{"total"}, {"unknown_quantity", "known_quantity"}, {"known_unit_price"}, {"goal"}},
        {{"unknown_quantity", "known_quantity", "known_unit_price"}, {"total"}, {"goal"}},
        {{"unknown_quantity"}, {"known_quantity", "known_unit_price"}, {"total"}, {"goal"}},
        {{"total", "unknown_quantity", "known_quantity"}, {"known_unit_price"}, {"goal"}},
        {{"known_quantity"}, {"unknown_quantity"}, {"known_unit_price"}, {"total"}, {"goal"}},
    };
    static const std::vector<std::string> kVoices = {
        "a buyer asking a friend in their own words",
        "a teacher writing a very short math problem",
        "a cashier talking to a customer",
        "a shopper double-checking a receipt",
        "a supply clerk at work",
        "someone comparing two ordinary purchases",
    };
    fs::path root = curriculum_folder(store_dir, tc);
    ensure_dir(root);
    std::vector<json> rows;
    for (int i = 0; i < limit; ++i) {
        char pbuf[32], lbuf[32], wbuf[32];
        std::snprintf(pbuf, sizeof(pbuf), "%02d-qualification.json", i);
        std::snprintf(lbuf, sizeof(lbuf), "%02d.lock", i);
        std::snprintf(wbuf, sizeof(wbuf), "%02d-writer.json", i);
        fs::path p = root / pbuf;
        FileLock lk(root / lbuf);
        json v;
        std::error_code ec;
        if (fs::exists(p, ec)) {
            v = read_json_file(p);
        } else {
            const auto &plan = kDesigns[static_cast<size_t>(i) % kDesigns.size()];
            auto [k, u] = curr_pairs()[static_cast<size_t>(i + i / 8) % curr_pairs().size()];
            if (i % 3 == 1) std::swap(k, u);
            std::string system =
                "You write natural elementary arithmetic word problems. Return ONLY the problem "
                "itself in English. Use short natural sentences with exactly one final question. "
                "No solution, title, instructions or commentary.";
            std::map<std::string, std::string> values = {
                {"total", "$44"},
                {"known_quantity", "4 " + k + "s"},
                {"unknown_quantity", "2 " + u + "s"},
                {"known_unit_price", "$5 per " + k},
                {"goal", "price of a single " + u},
            };
            std::vector<std::string> lines;
            for (const auto &g : plan) {
                std::vector<std::string> parts;
                for (const auto &x : g) parts.push_back(values[x]);
                lines.push_back(join_vec(parts, " + "));
            }
            std::string user =
                "Turn this data into a realistic small purchase question written by " +
                kVoices[static_cast<size_t>(i + i / 8) % kVoices.size()] +
                ". Keep dollar signs, digits and the item names. No fees. You can choose your "
                "own wording. Sentence grouping, in order:\n" + join_vec(lines, "\n");
            fs::path wf = root / wbuf;
            json response;
            if (fs::exists(wf, ec)) {
                json receipt = read_json_file(wf);
                if (receipt.value("system", "") != system || receipt.value("user", "") != user)
                    throw std::invalid_argument("Changed authoring prompt");
                response = receipt.at("native");
            } else {
                if (!tc.cb && !tc.skip_headroom) require_headroom_cpp();
                response = tc.request_teacher(
                    json::array({{{"role", "system"}, {"content", system}},
                                 {{"role", "user"}, {"content", user}}}),
                    1400, std::nullopt, "text", root.string(), wbuf);
                save_json_atomic(wf, json{{"system", system}, {"user", user}, {"native", response}});
            }
            std::optional<json> row;
            if (response.value("finish_reason", "") == "eos" &&
                response.value("teacher_identity", json()) == tc.teacher_configuration()) {
                row = curriculum_ground(response.value("id", ""), k, u,
                                        collapse_ws(response.value("answer", "")), i, tc, false);
            }
            bool passed = row.has_value() && curriculum_verify(root, *row, tc);
            v = {
                {"index", i},
                {"decision", passed ? "qualified" : "withheld"},
                {"lesson", row.has_value() ? *row : json(nullptr)},
                {"reason", passed ? "Complete source, role and price checks"
                                  : "Incomplete spans or failed source/counterfactual check"},
            };
            save_json_atomic(p, v);
        }
        if (v.value("decision", "") == "qualified") rows.push_back(v.at("lesson"));
    }
    return rows;
}

std::vector<json> curriculum_paraphrases(const fs::path &store_dir, const std::vector<json> &rows,
                                         const TeacherClient &tc, int per_source) {
    static const std::vector<std::string> kInstr = {
        "Ask it in casual first-person English, using different verbs.",
        "Describe the goods in a different order, as a very short third-person word problem.",
        "Make the quantities and total a single natural statement and ask a short final question.",
        "Start with the known price or the total charge. Make the question easy to read.",
        "Give a terse everyday version. Use different phrasing for the single-item rate and the question.",
    };
    fs::path root = curriculum_folder(store_dir, tc) / "native-rewrites";
    ensure_dir(root);
    std::vector<json> accepted;
    for (const auto &row : rows) {
        if (!row.value("qualified", false) || row.value("source_id", "").empty()) continue;
        std::string sid = row.at("source_id").get<std::string>();
        fs::path folder = root / sid;
        ensure_dir(folder);
        FileLock lk(folder / "rewrite.lock");
        int lim = std::min(per_source, static_cast<int>(kInstr.size()));
        for (int i = 0; i < lim; ++i) {
            fs::path path = folder / ("rewrite-" + std::to_string(i) + ".json");
            json vote;
            std::error_code ec;
            if (fs::exists(path, ec)) {
                vote = read_json_file(path);
            } else {
                size_t p_idx =
                    (static_cast<size_t>(std::stoul(sid.substr(0, 4), nullptr, 16)) + static_cast<size_t>(i)) %
                    curr_pairs().size();
                const auto &[k, u] = curr_pairs()[p_idx];
                std::string seed = curriculum_example(row, k, u);
                std::string system =
                    "You rewrite a real arithmetic question for a human reader. Return only the "
                    "new question, as complete natural English sentences. Do not solve it, comment "
                    "or add another question. Preserve the purchasing facts, dollar signs, item "
                    "names, and all four numeric quantities. Use digits for the quantities.";
                std::string task = kInstr[static_cast<size_t>(i)] + "\n\n" + seed;
                fs::path rp = folder / ("writer-" + std::to_string(i) + ".json");
                json native;
                if (fs::is_regular_file(rp, ec)) {
                    native = read_json_file(rp).at("native");
                } else {
                    if (!tc.cb && !tc.skip_headroom) require_headroom_cpp();
                    native = tc.request_teacher(
                        json::array({{{"role", "system"}, {"content", system}},
                                     {{"role", "user"}, {"content", task}}}),
                        1350, std::nullopt, "text", folder.string(), "writer-" + std::to_string(i));
                    save_json_atomic(rp, json{{"system", system}, {"user", task}, {"native", native}});
                }
                std::string text = strip_chars(collapse_ws(native.value("answer", "")), "\" ");
                std::optional<json> one;
                if (native.value("finish_reason", "") == "eos" &&
                    native.value("teacher_identity", json()) == tc.teacher_configuration()) {
                    one = curriculum_ground(native.value("id", ""), k, u, text, i, tc, false);
                }
                if (one.has_value()) {
                    (*one)["source_kind"] = "Inkling paraphrase of verified source";
                    (*one)["parent_source"] = sid;
                }
                bool good = one.has_value() && curriculum_verify(folder, *one, tc);
                vote = {
                    {"decision", good ? "qualified" : "withheld"},
                    {"lesson", one.has_value() ? *one : json(nullptr)},
                    {"seed", seed},
                    {"reason", good ? "Teacher interventions passed"
                                    : "Source or counterfactual withholding"},
                };
                save_json_atomic(path, vote);
            }
            if (vote.value("decision", "") == "qualified") accepted.push_back(vote.at("lesson"));
        }
    }
    return accepted;
}

std::vector<json> curriculum_training_rows(const fs::path &store_dir,
                                           const std::vector<json> &seed_rows,
                                           const TeacherClient &tc) {
    std::vector<json> seed;
    for (const auto &r : seed_rows) {
        if (r.is_object() && r.value("qualified", false)) seed.push_back(r);
    }
    if (seed.empty()) return {};
    std::sort(seed.begin(), seed.end(), [](const json &a, const json &b) {
        return a.value("source_id", "") < b.value("source_id", "");
    });
    std::map<std::string, json> by_source;
    std::vector<std::string> key_order;
    auto insert_row = [&](const json &r, bool overwrite) {
        std::string sid = r.at("source_id").get<std::string>();
        if (!by_source.count(sid)) {
            key_order.push_back(sid);
            by_source[sid] = r;
        } else if (overwrite) {
            by_source[sid] = r;
        }
    };
    for (const auto &r : actors_annotated(store_dir, seed, tc)) insert_row(r, true);
    fs::path root = curriculum_folder(store_dir, tc) / "native-rewrites";
    std::vector<json> expanded, novel;
    std::error_code ec;
    for (const auto &r : seed) {
        if (fs::is_directory(root / r.at("source_id").get<std::string>(), ec)) expanded.push_back(r);
        else novel.push_back(r);
    }
    std::vector<json> parents = expanded;
    size_t take = (expanded.size() < 8) ? std::min(novel.size(), 8 - expanded.size()) : 0;
    parents.insert(parents.end(), novel.begin(), novel.begin() + static_cast<ptrdiff_t>(take));

    for (const auto &r : curriculum_acquire(store_dir, tc)) insert_row(r, false);
    for (const auto &r : utterances_prepare(store_dir, tc)) insert_row(r, false);
    for (const auto &r : curriculum_paraphrases(store_dir, parents, tc)) insert_row(r, false);
    for (const auto &r : variation_vary(store_dir, tc)) insert_row(r, false);

    std::vector<json> out;
    out.reserve(key_order.size());
    for (const auto &k : key_order) out.push_back(by_source.at(k));
    return out;
}

} // namespace anpm::purchase_detail

/* ============================================================================
 * C ABI Exports (Purchase Roles, Wording, Semantics, Relation Teacher,
 *                Operator Lessons, Curriculum, Relationships)
 * ============================================================================ */

using namespace anpm::purchase_detail;

extern "C" {

int anpm_purchase_roles_lookup(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !prompt || !json_out) throw std::invalid_argument("Null argument");
        fs::path sd = expand_and_resolve(store_path);
        auto res = purchase_roles_lookup_cpp(sd, prompt);
        if (!res.has_value()) return 0;
        json out = {{"cents", res->cents}, {"binding", res->binding}};
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_purchase_roles_read_model(const char *model_json_or_b85, const char *prompt,
                                   char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!model_json_or_b85 || !prompt || !json_out) throw std::invalid_argument("Null argument");
        std::string trimmed = trim_ws(model_json_or_b85);
        std::shared_ptr<const PurchaseReader> rdr;
        if (!trimmed.empty() && trimmed.front() == '{') {
            json obj = json::parse(trimmed);
            if (obj.is_object() && obj.size() == 1 && obj.contains("payload") &&
                obj["payload"].is_string()) {
                rdr = purchase_roles_decode(obj["payload"].get<std::string>());
            } else {
                rdr = std::make_shared<PurchaseReader>(obj);
            }
        } else {
            rdr = purchase_roles_decode(trimmed);
        }
        auto res = rdr->read(prompt);
        if (!res.has_value()) return 0;
        json out = {{"cents", res->cents}, {"binding", res->binding}};
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_purchase_roles_publish(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !req_json || !json_out) throw std::invalid_argument("Null argument");
        json req = json::parse(req_json);
        std::vector<json> rows = req.at("rows").get<std::vector<json>>();
        std::vector<std::string> controls;
        if (req.contains("controls") && req["controls"].is_array()) {
            for (const auto &c : req["controls"]) {
                if (c.is_string()) controls.push_back(c.get<std::string>());
                else if (c.is_object() && c.contains("prompt"))
                    controls.push_back(c["prompt"].get<std::string>());
            }
        }
        std::optional<json> gk;
        if (req.contains("graph_key") && req["graph_key"].is_object()) gk = req["graph_key"];
        TeacherClient tc;
        if (req.contains("teacher_identity") && req["teacher_identity"].is_object())
            tc.identity_override = req["teacher_identity"];
        json out = purchase_roles_publish_cpp(expand_and_resolve(store_path), rows, controls, gk, tc);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_purchase_wording_learned_binding(const char *store_path, const char *prompt,
                                          char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !prompt || !json_out) throw std::invalid_argument("Null argument");
        auto res = wording_learned_binding(expand_and_resolve(store_path), prompt);
        if (!res.has_value()) return 0;
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_purchase_wording_signature(const char *prompt, const char *aliases_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !aliases_json || !json_out) throw std::invalid_argument("Null argument");
        auto aliases = json::parse(aliases_json).get<std::vector<std::string>>();
        auto res = wording_signature(prompt, aliases);
        if (!res.has_value()) return 0;
        json out = {{"request", res->first}, {"segments", res->second}};
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_purchase_wording_build_patterns(const char *rows_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!rows_json || !json_out) throw std::invalid_argument("Null argument");
        auto rows = json::parse(rows_json).get<std::vector<std::vector<std::string>>>();
        *json_out = dup_string(wording_build_patterns(rows).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_purchase_wording_match(const char *segments_json, const char *patterns_json,
                                char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!segments_json || !patterns_json || !json_out)
            throw std::invalid_argument("Null argument");
        auto segs = json::parse(segments_json).get<std::vector<std::string>>();
        auto pats = json::parse(patterns_json);
        auto res = wording_matches(segs, pats);
        if (!res.has_value()) return 0;
        *json_out = dup_string(json{{"method", *res}}.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_purchase_wording_teach(const char *store_path, const char *req_json, char **json_out) {
    return anpm_purchase_wording_teach_ex(store_path, req_json, nullptr, nullptr, json_out);
}

int anpm_purchase_wording_teach_ex(const char *store_path, const char *req_json,
                                   anpm_purchase_teacher_cb teacher_cb, void *ctx,
                                   char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !req_json || !json_out) throw std::invalid_argument("Null argument");
        json req = json::parse(req_json);
        TeacherClient tc{teacher_cb, ctx, std::nullopt, teacher_cb != nullptr};
        if (req.contains("teacher_identity") && req["teacher_identity"].is_object())
            tc.identity_override = req["teacher_identity"];
        json out = wording_teach_cpp(expand_and_resolve(store_path), req, tc);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_purchase_semantics_parse(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        std::string trimmed = trim_ws(prompt);
        if (!trimmed.empty() && trimmed.front() == '{') {
            json req = json::parse(trimmed);
            if (req.is_object() && (req.contains("model") || req.contains("store_path"))) {
                json model;
                if (req.contains("model")) {
                    model = req["model"];
                } else {
                    StoreGuard sg(expand_and_resolve(req.at("store_path").get<std::string>()));
                    auto active = purchase_roles_latest(sg.handle);
                    if (!active.has_value()) return 0;
                    model = purchase_roles_decode(active->second)->model();
                }
                PurchaseReader rdr(model);
                if (!rdr.semantics()) return 0;
                std::string p = req.at("prompt").get<std::string>();
                auto cands = semantics_propose(rdr, *rdr.semantics(), p);
                if (cands.empty()) return 0;
                json out = json::array();
                for (const auto &c : cands) {
                    out.push_back(json{{"fields", c.fields}, {"proofs", c.proofs}});
                }
                *json_out = dup_string(out.dump());
                return 1;
            }
        }
        // Plain prompt semantic tokenization & measure analysis
        auto ts = pr_tokens(prompt);
        auto chunks = pr_chunks(ts);
        auto meas = units_measures(ts, prompt);
        json out_chunks = json::array();
        for (const auto &[sent, is_q] : chunks) {
            auto ws = pr_normalized(sent);
            std::vector<std::string> lems;
            for (const auto &w : ws) lems.push_back(lf_lemma(w));
            out_chunks.push_back(
                json{{"tokens", ws}, {"lemmas", lems}, {"is_question", is_q}});
        }
        json out_meas = json::array();
        for (const auto &[k, sp] : meas) out_meas.push_back(json{{"kind", k}, {"span", sp}});
        json out = {{"chunks", std::move(out_chunks)}, {"measures", std::move(out_meas)}};
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_purchase_relation_teach(const char *store_path, const char *req_json,
                                 anpm_purchase_teacher_cb teacher_cb, void *ctx,
                                 char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !json_out) throw std::invalid_argument("Null argument");
        TeacherClient tc{teacher_cb, ctx, std::nullopt, teacher_cb != nullptr};
        if (req_json && *req_json) {
            json req = json::parse(req_json);
            if (req.contains("teacher_identity") && req["teacher_identity"].is_object())
                tc.identity_override = req["teacher_identity"];
        }
        fs::path sd = expand_and_resolve(store_path);
        StoreGuard sg(sd);
        json out = relation_teacher_acquire(sd, sg.handle, tc);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_purchase_operator_lesson_run(const char *store_path, const char *req_json,
                                      anpm_purchase_teacher_cb teacher_cb, void *ctx,
                                      char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!json_out) throw std::invalid_argument("Null argument");
        json req = (req_json && *req_json) ? json::parse(req_json) : json::object();
        TeacherClient tc{teacher_cb, ctx, std::nullopt, teacher_cb != nullptr};
        if (req.contains("teacher_identity") && req["teacher_identity"].is_object())
            tc.identity_override = req["teacher_identity"];
        std::string action = req.value("action", "acquire");
        json out;
        if (action == "author") {
            fs::path d = expand_and_resolve(req.at("folder").get<std::string>());
            out = operator_lessons_author(d, req.at("role").get<std::string>(),
                                          req.value("voice", 0), tc);
        } else if (action == "check") {
            fs::path d = expand_and_resolve(req.at("folder").get<std::string>());
            out = operator_lessons_check(d, req.at("row"), tc);
        } else if (action == "acquire") {
            if (!store_path) throw std::invalid_argument("Null store_path");
            out = operator_lessons_acquire(expand_and_resolve(store_path), tc);
        } else {
            throw std::invalid_argument("Unknown operator lesson action: " + action);
        }
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_purchase_curriculum_run(const char *store_path, const char *req_json,
                                 anpm_purchase_teacher_cb teacher_cb, void *ctx,
                                 char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !json_out) throw std::invalid_argument("Null argument");
        json req = json::parse(req_json);
        TeacherClient tc{teacher_cb, ctx, std::nullopt, teacher_cb != nullptr};
        if (req.contains("teacher_identity") && req["teacher_identity"].is_object())
            tc.identity_override = req["teacher_identity"];
        std::string action = req.value("action", "training_rows");
        if (action == "ground") {
            auto row = curriculum_ground(
                req.at("author").get<std::string>(), req.at("known").get<std::string>(),
                req.at("unknown").get<std::string>(), req.at("text").get<std::string>(),
                req.value("index", 0), tc, req.value("allow_imperative", false));
            if (!row.has_value()) return 0;
            *json_out = dup_string(row->dump());
            return 1;
        }
        if (action == "change") {
            std::map<std::string, int64_t> world;
            for (auto it = req.at("world").begin(); it != req.at("world").end(); ++it)
                world[it.key()] = it.value().get<int64_t>();
            *json_out = dup_string(json(curriculum_change(req.at("row"), world)).dump());
            return 1;
        }
        if (action == "example") {
            *json_out = dup_string(
                json(curriculum_example(req.at("row"), req.at("known").get<std::string>(),
                                        req.at("unknown").get<std::string>()))
                    .dump());
            return 1;
        }
        if (!store_path) throw std::invalid_argument("Null store_path");
        fs::path sd = expand_and_resolve(store_path);
        json out;
        if (action == "training_rows") {
            out = curriculum_training_rows(sd, req.value("seed_rows", std::vector<json>{}), tc);
        } else if (action == "acquire") {
            out = curriculum_acquire(sd, tc, req.value("limit", 24));
        } else if (action == "paraphrases") {
            out = curriculum_paraphrases(sd, req.at("rows").get<std::vector<json>>(), tc,
                                         req.value("per_source", 5));
        } else if (action == "actors") {
            out = actors_annotated(sd, req.at("rows").get<std::vector<json>>(), tc,
                                   req.value("limit", 8));
        } else if (action == "utterances") {
            out = utterances_prepare(sd, tc, req.value("limit", 36));
        } else if (action == "variation") {
            out = variation_vary(sd, tc);
        } else if (action == "denominations") {
            out = denominations_acquire(sd, tc);
        } else if (action == "selectors") {
            out = selectors_acquire(sd, tc);
        } else if (action == "types") {
            auto r = types_acquire(sd, req.value("rows", std::vector<json>{}),
                                   req.value("semantics", json::object()));
            if (!r.has_value()) return 0;
            out = *r;
        } else {
            throw std::invalid_argument("Unknown curriculum action: " + action);
        }
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_purchase_relationships_eval(const char *req_json,
                                     anpm_purchase_teacher_cb teacher_cb, void *ctx,
                                     char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !json_out) throw std::invalid_argument("Null argument");
        json req = json::parse(req_json);
        TeacherClient tc{teacher_cb, ctx, std::nullopt, teacher_cb != nullptr};
        if (req.contains("teacher_identity") && req["teacher_identity"].is_object())
            tc.identity_override = req["teacher_identity"];
        std::string action = req.at("action").get<std::string>();
        json out;
        if (action == "currency") {
            std::optional<std::string> src;
            if (req.contains("source") && req["source"].is_string())
                src = req["source"].get<std::string>();
            out = rel_currency(req.at("span"), src);
        } else if (action == "changed_amount") {
            out = rel_changed_amount(req.at("span"), req.at("value").get<std::string>());
        } else if (action == "package_link") {
            auto r = rel_package_link(req.at("prompt").get<std::string>(), req.at("count"),
                                      req.at("price_clause"));
            if (!r.has_value()) return 0;
            out = json{{"contents", r->first}, {"relation", r->second}};
        } else if (action == "inflection") {
            out = rel_inflection(req.at("source").get<std::string>(),
                                 req.at("target").get<std::string>());
        } else if (action == "labels") {
            out = rel_labels(req.at("ref"));
        } else if (action == "scoped_quantities") {
            out = rel_scoped_quantities(expand_and_resolve(req.at("folder").get<std::string>()),
                                        req.at("obs"), tc);
        } else if (action == "check_inflection") {
            out = rel_check_inflection(expand_and_resolve(req.at("folder").get<std::string>()),
                                       req.at("ref"), tc);
        } else if (action == "check_package") {
            out = rel_check_package(expand_and_resolve(req.at("folder").get<std::string>()),
                                    req.at("row"), req.at("ref"), tc);
        } else {
            throw std::invalid_argument("Unknown relationships action: " + action);
        }
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"

#include "semantic_contracts.hpp"

namespace anpm::semantic {
Json purchase_capability(anpm_store *store, const Json &fields) {
    using namespace anpm::purchase_detail;
    auto active = purchase_roles_latest(store);
    if (!active) return {{"status", "missing_capability"}};
    auto [generation, payload] = *active;
    auto reader = purchase_roles_decode(payload);
    const auto &model = reader->model();
    const auto &dependency = model.at("graph_key");
    auto checked = check_graph(store, dependency);
    Bytes code;
    from_hex(model.at("code").get<std::string>(), code);
    auto order = model.at("operand_order").get<std::vector<std::string>>();
    auto rec = store_lookup_execution(store, dependency);
    if (!checked || !rec || checked->code != code || checked->operand_order != order ||
        sha256_hex(rec->at("program").at(1).get<std::string>()) != model.at("dependency").get<std::string>())
        return {{"status", "invalid_dependency"}};
    Json result={{"status","ok"},{"reader",purchase_roles_key(generation)},{"generation",generation},
                 {"contract",dependency},{"contract_id",contract_id_cpp(dependency)},
                 {"operand_order",order},{"postfix",model.at("code")},{"digest",model.at("dependency")}};
    if (!fields.empty()) {
        SentenceParse parts{fields.get<std::map<std::string,Json>>(),{}};
        auto bound=reader->join_choices({{parts}}, false);
        if (!bound) return {{"status","contradiction"}};
        result["binding"]=bound->binding;
    }
    return result;
}
}
