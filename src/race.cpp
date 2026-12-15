#include "anpm/race.h"
#include "race_encoding.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <map>
#include <memory>
#include <nlohmann/json.hpp>
#include <optional>
#include <regex>
#include <set>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>
#include <zlib.h>

namespace {
using Json = nlohmann::json;
using std::string;
using Range = std::pair<size_t, size_t>;
constexpr const char *reader_id =
    "2d822b05bb77efbbddf4251ac20e59301004c19422858d22b8515ead09b739d5";
constexpr const char *selector_id =
    "72e71ab1c7bb715f33c7367cca0bf00232f512db6873d5e077450c78aacf2733";
thread_local string error;
void require(bool ok, const char *why) {
    if (!ok)
        throw std::invalid_argument(why);
}

enum Bank { Q, Pred, Scopes, Joins, Questions, Placings, Frames, Banks };
constexpr std::array<const char *, Banks> names = {
    "q", "pred", "scopes", "joins", "question_forms", "placing_forms", "frame_forms"};
enum Stage { Event, Qualifying, Final };
constexpr std::array<const char *, 3> stages = {"event", "qualifying", "final"};
enum Basis { Official, Crossing, Time, Any };
constexpr std::array<const char *, 4> bases = {"official", "crossing", "time", "any"};
enum Dep { None, Previous, Frame };
constexpr std::array<const char *, 3> deps = {"none", "previous", "frame"};
template <class E, size_t N> E read_enum(const Json &v, const std::array<const char *, N> &items) {
    require(v.is_string(), "Expected a language tag");
    auto i = std::find(items.begin(), items.end(), v.get_ref<const string &>());
    require(i != items.end(), "Unknown race language tag");
    return E(i - items.begin());
}
int rank_of(const Json &v) {
    require(v.is_number_integer() && (v == 1 || v == 2), "Invalid placing");
    return v.get<int>();
}
struct Reading {
    int rank = 0;
    Stage stage = Event;
    Basis basis = Official;
    Dep dep = None;
    bool operator==(const Reading &) const = default;
};
struct Form {
    string text;
    Reading reading;
    Bank bank;
    uint16_t owner;
};
struct Model {
    std::array<std::vector<Form>, Banks> banks;
    std::vector<string> owners{""};
    bool base_added = false, sealed = false;
    const Form *find(Bank bank, const string &text, bool base) const {
        const auto &v = banks[bank];
        auto i =
            std::lower_bound(v.begin(), v.end(), text, [](auto &f, auto &s) { return f.text < s; });
        return i != v.end() && i->text == text && (!base || !i->owner) ? &*i : nullptr;
    }
    void add(const Json &data, uint16_t owner);
    void seal();
};
bool space(char x) { return std::isspace(static_cast<unsigned char>(x)); }
bool lower(char c) { return c >= 'a' && c <= 'z'; }
bool upper(char c) { return c >= 'A' && c <= 'Z'; }
bool phrase(const string &s) {
    if (s.empty() || s.size() > 96)
        return false;
    bool separator = true;
    for (char c : s) {
        if (lower(c) || (c >= '0' && c <= '9'))
            separator = false;
        else if ((c == ' ' || c == '-' || c == '\'') && !separator)
            separator = true;
        else
            return false;
    }
    return !separator;
}
void Model::add(const Json &data, uint16_t owner) {
    require(!sealed && data.is_object(), "Invalid race bank");
    for (auto it = data.begin(); it != data.end(); ++it) {
        if (!owner && it.key() == "topic")
            continue;
        auto found = std::find(names.begin(), names.end(), it.key());
        require(found != names.end(), "Unknown race language field");
        auto b = Bank(found - names.begin());
        const auto &v = it.value();
        require(v.size() <= 512 && (b == Joins ? v.is_array() : v.is_object()),
                "Invalid language bank shape");
        auto store = [&](const string &s, Reading r) {
            require(phrase(s), "Invalid surface form");
            banks[b].push_back({s, r, b, owner});
        };
        if (b == Joins) {
            for (auto &stem : v)
                store(stem.get<string>(), {});
            continue;
        }
        for (auto x = v.begin(); x != v.end(); ++x) {
            const auto &f = x.value();
            Reading r;
            if (b == Pred)
                r.rank = rank_of(f);
            else if (b == Scopes) {
                r.stage = read_enum<Stage>(f, stages);
                r.basis = Any;
            } else {
                auto count = (b == Questions ? 3 : b == Placings ? 4 : 2);
                require(f.is_array() && f.size() == size_t(count), "Invalid typed reading");
                if (b == Frames) {
                    r.stage = read_enum<Stage>(f[0], stages);
                    r.basis = read_enum<Basis>(f[1], bases);
                } else {
                    r.rank = rank_of(f[0]);
                    r.stage = read_enum<Stage>(f[1], stages);
                    if (b != Q) {
                        r.basis = read_enum<Basis>(f[2], bases);
                        require(r.basis != Any, "Missing measurement basis");
                    }
                    if (b == Placings)
                        r.dep = read_enum<Dep>(f[3], deps);
                }
            }
            store(x.key(), r);
        }
    }
}
void Model::seal() {
    require(base_added && !sealed, "Missing or already sealed race reader");
    for (auto &bank : banks) {
        std::sort(bank.begin(), bank.end(), [](const Form &a, const Form &b) {
            return std::tie(a.text, a.owner) < std::tie(b.text, b.owner);
        });
        for (size_t i = 1; i < bank.size(); ++i)
            require(bank[i].text != bank[i - 1].text || bank[i].reading == bank[i - 1].reading,
                    "Conflicting language lessons");
        bank.erase(std::unique(bank.begin(), bank.end(),
                               [](auto &a, auto &b) { return a.text == b.text; }),
                   bank.end());
        require(bank.size() <= 512, "Excessive race language");
    }
    require(!banks[Q].empty() && !banks[Pred].empty() && !banks[Scopes].empty(),
            "Incomplete race model");
    for (const auto &f : banks[Joins])
        require(find(Q, f.text, false) && find(Q, f.text, false)->reading.stage == Event,
                "Unbound question stem");
    for (auto [oldbank, newbank] : {std::pair{Q, Questions}, {Pred, Placings}, {Scopes, Frames}})
        for (const auto &f : banks[newbank]) {
            auto prior = find(oldbank, f.text, false);
            require(!prior || prior->reading == f.reading, "Extension changes an existing meaning");
        }
    for (const auto &stem : banks[Joins])
        for (const auto &cue : banks[Scopes]) {
            auto exact = find(Questions, stem.text + " " + cue.text, false);
            if (exact)
                require(exact->reading == Reading{find(Q, stem.text, false)->reading.rank,
                                                  cue.reading.stage, Official, None},
                        "Typed question conflicts with composed question");
        }
    sealed = true;
}
string unpack(const string &encoded) {
    constexpr std::string_view alphabet =
        "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!#$%&()*+-;<=>?@^_`{|}~";
    require(encoded.size() >= 2 && encoded.size() <= 32768 && encoded.size() % 5 != 1,
            "Invalid packed program");
    std::vector<unsigned char> data;
    for (size_t at = 0; at < encoded.size(); at += 5) {
        size_t n = std::min(size_t(5), encoded.size() - at);
        uint64_t word = 0;
        for (size_t i = 0; i < 5; ++i) {
            size_t d = i < n ? alphabet.find(encoded[at + i]) : 84;
            require(d < 85, "Invalid base85 digit");
            word = word * 85 + d;
        }
        require(word <= UINT32_MAX, "Invalid base85 group");
        for (size_t i = 0; i < n - 1; ++i)
            data.push_back(static_cast<unsigned char>(word >> (24 - 8 * i)));
    }
    string output(65536, '\0');
    uLongf size = output.size();
    uLong used = data.size();
    int z = uncompress2(reinterpret_cast<Bytef *>(output.data()), &size, data.data(), &used);
    require(z == Z_OK && used == data.size(), "Invalid compressed race data");
    output.resize(size);
    return output;
}
struct Input {
    const string &s;
    std::vector<size_t> chars;
    explicit Input(const string &text) : s(text), chars(s.size() + 1) {
        size_t n = 0;
        for (size_t i = 0; i < s.size(); ++i) {
            chars[i] = n;
            if ((static_cast<unsigned char>(s[i]) & 0xc0) != 0x80)
                ++n;
        }
        chars.back() = n;
    }
    Range trim(Range r) const {
        auto &[a, b] = r;
        while (a < b && space(s[a]))
            ++a;
        while (b > a && space(s[b - 1]))
            --b;
        return r;
    }
    string words(Range r) const {
        r = trim(r);
        string out;
        bool blank = false;
        for (auto i = r.first; i < r.second; ++i) {
            char c = s[i];
            if (space(c)) {
                blank = true;
                continue;
            }
            if (blank)
                out += ' ';
            blank = false;
            out += char(std::tolower(static_cast<unsigned char>(c)));
        }
        return out;
    }
    Json span(Range r) const { return {chars[r.first], chars[r.second]}; }
    template <class F> void pieces(Range r, const std::regex &sep, F f) const {
        auto a = s.cbegin() + r.first, b = s.cbegin() + r.second;
        size_t at = r.first;
        for (std::sregex_iterator i(a, b, sep), e; i != e; ++i) {
            size_t x = r.first + i->position();
            f(trim({at, x}), s.substr(x, i->length()));
            at = x + i->length();
        }
        f(trim({at, r.second}), string{});
    }
};
const std::regex separator(R"([.;]\s+|\n+|\s+(?:—|–|-)\s+)");
const std::regex sentences(R"(\.\s+)");
const std::regex segments(R"(;\s*)");
const std::regex clauses(R"(,?\s+(?:and|while|whereas)\s+|,\s+with\s+)", std::regex::icase);
const std::regex question_word(R"(\b(who|which|whom)\b)");
std::optional<std::pair<string, Range>> split(const Input &in) {
    auto p = in.s.find('?');
    if (p == string::npos || in.s.find('?', p + 1) != string::npos)
        return {};
    Range evidence = in.trim({p + 1, in.s.size()}), q{0, p};
    if (evidence.first == evidence.second) {
        size_t cut = string::npos;
        for (std::sregex_iterator i(in.s.begin(), in.s.begin() + p, separator), e; i != e; ++i) {
            cut = i->position();
            q.first = cut + i->length();
        }
        if (cut == string::npos)
            return {};
        evidence = in.trim({0, cut});
    }
    if (evidence.first < evidence.second && in.s[evidence.second - 1] == '.')
        --evidence.second;
    string text = in.words(q);
    if (!phrase(text) || !std::regex_search(text, question_word) ||
        evidence.first >= evidence.second)
        return {};
    return std::pair{text, evidence};
}
struct Miss {};
void ensure(bool ok) {
    if (!ok)
        throw Miss{};
}
using Forms = std::set<const Form *>;
struct Mark {
    const Form *form;
    string text;
    Range span;
    Stage stage;
    Basis basis;
};
struct Fact {
    string actor, predicate;
    Range name_pos, evidence;
    Reading r;
    std::vector<Mark> marks;
    int sentence;
    Forms forms;
};
bool has_word(const string &text, const string &list) {
    size_t start = 0;
    while (start < text.size()) {
        auto end = text.find(' ', start);
        auto token = text.substr(start, end - start);
        if (list.find(" " + token + " ") != string::npos)
            return true;
        if (end == string::npos)
            break;
        start = end + 1;
    }
    return false;
}
const string blocked =
    " after all almost and anybody anyone anything apparently approximate approximately before "
    "both but cannot conditionally could each either else everybody everyone everything except "
    "falsely hypothetical if instead likely may maybe might named nearly neither never no nobody "
    "none noone nor not nothing one ones only optionally or other others perhaps possibly "
    "presumably probably seemed seems should somebody someone something supposedly uncertain "
    "undetermined unidentified unknown unless unlikely unnamed unspecified until whatever whether "
    "whoever why without would ";
const string non_names =
    " a actor after all almost ambiguous an and anonymous another any anybody anyone anything "
    "apparently approximate approximately as assume at be been before being both but by can cannot "
    "child conditionally contestant could did do does during each either else ever everybody "
    "everyone everything except false falsely few first for four friend from had has have he her "
    "here hers herself him himself his how hypothetical i if in individual instead is it its "
    "itself less likely man many maybe me might mine more most must my myself mystery name named "
    "nearly neither never no nobody none noone nor not nothing of on one ones only opponent "
    "optionally or other others our ours ourselves parent participant people perhaps person player "
    "please possibly presumably probably redacted same second seemed seems self several shall she "
    "should some somebody someone something student such suppose supposed supposedly that the "
    "their theirs them themselves there these they this those three to true two uncertain unclear "
    "undetermined unidentified unknown unless unlikely unnamed unspecified until us was we were "
    "what whatever when where whether which who whoever whom whomever whose whosoever why with "
    "without witness woman would yes you your yours yourself yourselves zero ";
const string unsafe_scope =
    " another any different either her his other respective respective's their ";
std::optional<Mark> leading(const Input &in, Range &r, const Model &m, bool base, Forms &used) {
    for (size_t pos = r.first + 1; pos < r.second && pos - r.first <= 100; ++pos) {
        if (!upper(in.s[pos]) || !space(in.s[pos - 1]))
            continue;
        Range prefix = in.trim({r.first, pos});
        bool heading = prefix.second > prefix.first && in.s[prefix.second - 1] == ':';
        if (prefix.second > prefix.first && (heading || in.s[prefix.second - 1] == ','))
            --prefix.second;
        prefix = in.trim(prefix);
        auto text = in.words(prefix);
        if (has_word(text, unsafe_scope))
            return {};
        const Form *f = m.find(Frames, text, base);
        if (!f)
            f = m.find(Scopes, text, base);
        if (!f && heading) {
            auto article = [](string word) {
                return word.starts_with("the ") ? word.substr(4) : word;
            };
            std::set<string> preps;
            std::set<Stage> senses;
            Forms supporting;
            for (auto &x : m.banks[Scopes]) {
                if (base && x.owner)
                    continue;
                for (const string pre : {"in", "during"})
                    if (x.text.starts_with(pre + " ") &&
                        article(x.text.substr(pre.size() + 1)) == article(text)) {
                        preps.insert(pre);
                        senses.insert(x.reading.stage);
                        supporting.insert(&x);
                    }
            }
            if (preps.size() > 1 && senses.size() == 1) {
                used.insert(supporting.begin(), supporting.end());
                f = *supporting.begin();
            }
        }
        if (f) {
            r.first = pos;
            used.insert(f);
            return Mark{f, text, prefix, f->reading.stage, f->reading.basis};
        }
    }
    return {};
}
struct Query {
    Reading r;
    Forms forms;
};
Query question(const string &q, const Model &m, bool base) {
    std::optional<Reading> selected;
    Forms used;
    for (auto b : {Q, Questions})
        if (auto f = m.find(b, q, base)) {
            ensure(!selected || *selected == f->reading);
            selected = f->reading;
            used.insert(f);
        }
    for (const auto &stem : m.banks[Joins]) {
        if ((base && stem.owner) || !q.starts_with(stem.text + " "))
            continue;
        if (auto f = m.find(Scopes, q.substr(stem.text.size() + 1), base)) {
            auto root = m.find(Q, stem.text, base);
            ensure(root);
            auto v = root->reading;
            v.stage = f->reading.stage;
            ensure(!selected || *selected == v);
            selected = v;
            used.insert(root);
            used.insert(&stem);
            used.insert(f);
        }
    }
    ensure(selected.has_value());
    return {*selected, used};
}
Fact read_fact(const Input &in, Range r, const Model &m, bool base,
               const std::optional<Mark> &prefix, const Fact *previous, int sentence) {
    Forms used;
    auto local = leading(in, r, m, base, used);
    size_t a = r.first, b = a;
    ensure(a < r.second && upper(in.s[a]));
    while (++b < r.second && lower(in.s[b])) {
    }
    ensure(b - a >= 2 && b - a <= 22 && b < r.second && space(in.s[b]));
    auto name = in.s.substr(a, b - a);
    ensure(!has_word(in.words({a, b}), non_names));
    auto body = in.trim({b, r.second});
    auto words = in.words(body);
    ensure(phrase(words) && !has_word(words, blocked));
    for (size_t i = body.first; i < body.second; ++i)
        ensure(!upper(in.s[i]));
    std::optional<Reading> sel;
    std::optional<Mark> suffix;
    auto bind = [&](const Form &f, std::optional<Mark> tail) {
        ensure(!sel || (*sel == f.reading && bool(tail) == bool(suffix) &&
                        (!tail || tail->text == suffix->text)));
        sel = f.reading;
        suffix = tail;
        used.insert(&f);
        if (tail)
            used.insert(tail->form);
    };
    for (auto bank : {Pred, Placings}) {
        if (auto x = m.find(bank, words, base))
            bind(*x, {});
        for (size_t cut = body.first; cut < body.second; ++cut) {
            if (!space(in.s[cut]) || (cut > body.first && space(in.s[cut - 1])))
                continue;
            auto e = in.trim({cut, body.second});
            auto cue = in.words(e);
            auto x = m.find(bank, in.words({body.first, cut}), base);
            auto mark = m.find(Scopes, cue, base);
            if (x && mark && !has_word(cue, unsafe_scope))
                bind(*x, Mark{mark, cue, e, mark->reading.stage, Any});
        }
    }
    ensure(sel.has_value());
    auto v = *sel;
    std::vector<Mark> markers;
    for (auto mark : {prefix, local, suffix})
        if (mark) {
            ensure(markers.empty() || markers.front().text == mark->text);
            ensure((v.stage == Event || v.stage == mark->stage) &&
                   (mark->basis == Any || mark->basis == v.basis));
            v.stage = mark->stage;
            markers.push_back(*mark);
            used.insert(mark->form);
        }
    // A result expressed inside an independent predicate supplies its own stage.
    if (sel->stage != Event && markers.empty()) {
        auto f = m.find(Placings, words, base);
        ensure(f);
        markers.push_back({f, words, body, v.stage, v.basis});
    }
    if (v.dep != None) {
        bool direct_frame = prefix && prefix->basis == v.basis && prefix->form->bank == Frames;
        bool antecedent = previous && previous->r.dep == None && previous->r.basis == v.basis &&
                          previous->actor != name;
        if (v.dep == Previous)
            ensure(antecedent);
        else
            ensure(direct_frame || antecedent);
        if (antecedent) {
            ensure(v.stage == Event || previous->r.stage == v.stage);
            if (v.stage == Event) {
                v.stage = previous->r.stage;
                if (markers.empty())
                    markers = previous->marks;
            }
        }
    }
    return {name, words, {a, b}, r, v, markers, sentence, used};
}
std::vector<Fact> facts(const Input &in, Range range, const Model &m, bool base, Forms &used) {
    std::vector<Fact> out;
    int sentence = 0;
    in.pieces(range, sentences, [&](Range line, const string &) {
        ensure(sentence < 4);
        std::optional<Mark> header;
        in.pieces(line, segments, [&](Range section, const string &) {
            auto mark = leading(in, section, m, base, used);
            if (mark)
                header = mark;
            // A shared tail with explicit 'both' applies to the entire coordination.
            static const std::regex both(R"(,\s+both (.{1,64})$)", std::regex::icase);
            std::smatch match;
            if (std::regex_search(in.s.begin() + section.first, in.s.begin() + section.second,
                                  match, both)) {
                Range span{section.first + match.position(1), section.second};
                auto cue = in.words(span);
                auto f = m.find(Scopes, cue, base);
                ensure(f && !has_word(cue, unsafe_scope) &&
                       (!header || header->stage == f->reading.stage));
                header = Mark{f, cue, span, f->reading.stage, Any};
                used.insert(f);
                section.second = section.first + match.position();
            }
            size_t start = out.size();
            bool with = false;
            in.pieces(section, clauses, [&](Range clause, const string &next) {
                ensure(out.size() < 4);
                auto parsed = read_fact(in, clause, m, base, header,
                                        out.size() == start ? nullptr : &out.back(), sentence);
                if (with)
                    ensure(parsed.r.dep != None);
                used.insert(parsed.forms.begin(), parsed.forms.end());
                out.push_back(std::move(parsed));
                with = next.find("with") != string::npos;
            });
        });
        ++sentence;
    });
    ensure(out.size() >= 2);
    std::set<string> people;
    for (auto &f : out)
        people.insert(f.actor);
    ensure(people.size() >= 2);
    return out;
}
using Group = std::map<int, const Fact *>;
using GroupKey = std::pair<Stage, Basis>;
using Groups = std::map<GroupKey, Group>;
Groups group_facts(const std::vector<Fact> &fs) {
    Groups groups;
    for (auto &f : fs) {
        auto &g = groups[{f.r.stage, f.r.basis}];
        ensure(!g.count(f.r.rank));
        for (auto &[rank, other] : g)
            ensure(other->actor != f.actor);
        g.emplace(f.r.rank, &f);
    }
    for (auto &[k, g] : groups) {
        std::set<int> sentences_used;
        std::set<string> phrases;
        std::set<Range> spans;
        bool unscoped = false;
        for (auto &[rank, f] : g) {
            sentences_used.insert(f->sentence);
            unscoped |= f->marks.empty();
            for (auto &m : f->marks) {
                phrases.insert(m.text);
                spans.insert(m.span);
            }
        }
        ensure(!(sentences_used.size() > 1 && unscoped));
        ensure(phrases.size() <= 1);
        if (spans.size() > 1 && !phrases.empty())
            ensure(!has_word(*phrases.begin(), " a an each "));
    }
    return groups;
}
struct Decision {
    string kind;
    GroupKey observed;
    const Fact *value;
    string reason;
};
Decision select(const Groups &groups, const Reading &q) {
    std::vector<Stage> search =
        q.stage == Event ? std::vector<Stage>{Final, Event} : std::vector<Stage>{q.stage};
    for (Stage s : search) {
        GroupKey k{s, q.basis};
        auto g = groups.find(k);
        if (g != groups.end() && g->second.count(q.rank)) {
            if (s == Event && std::any_of(groups.begin(), groups.end(), [](const auto &entry) {
                    return entry.first.first != Event;
                }))
                continue;
            if (g->second.size() == 2 || (s != Event && groups.size() > 1))
                return {"answer", k, g->second.at(q.rank),
                        "The requested placing is explicit for this round and measurement."};
        }
    }
    for (Stage s : search) {
        std::optional<GroupKey> bound;
        for (auto &[k, g] : groups)
            if (k.first == s && k.second != q.basis && g.size() == 2) {
                ensure(!bound);
                bound = k;
            }
        if (bound)
            return {"basis_only", *bound, nullptr,
                    "The reported standings measure a different result from the one requested."};
    }
    if (q.stage != Qualifying) {
        std::optional<GroupKey> preliminary;
        for (auto &[k, g] : groups) {
            ensure(k.first != Final);
            if (k.first == Qualifying) {
                ensure(!preliminary);
                preliminary = k;
            }
        }
        if (preliminary)
            return {"scope_only", *preliminary, nullptr,
                    "Only qualifying evidence establishes these placings."};
    }
    throw Miss{};
}
string report(const Decision &choice, const Group &g, const Reading &q) {
    if (choice.value)
        return choice.value->actor;
    auto [stage, basis] = choice.observed;
    string text;
    if (stage == Qualifying)
        text = "In qualifying, ";
    else if (stage == Final)
        text = "In the final, ";
    bool first = true;
    for (auto &[pos, f] : g) {
        if (!first)
            text += " and ";
        first = false;
        text += f->actor;
        if (basis == Time)
            text += (pos == 1 ? " recorded the fastest time" : " recorded the second-fastest time");
        else if (basis == Crossing)
            text += (pos == 1 ? " crossed the line first" : " crossed the line second");
        else
            text += (pos == 1 ? " placed first" : " placed second");
    }
    if (choice.kind == "scope_only")
        return text + ". The final result is unknown from this passage.";
    string requested = q.basis == Crossing ? "crossing order"
                                           : (q.basis == Time ? "time ranking" : "official result");
    return text + ". The " + requested + " is unknown from this passage.";
}
Json trace(const Input &in, const string &wording, const Query &q, const std::vector<Fact> &fs,
           const Groups &groups, const Decision &d, const Forms &used, const Model &m, bool base) {
    Json rows = Json::array(), actors = Json::array(), markers = Json::array(),
         members = Json::array();
    for (auto &f : fs) {
        Json local = Json::array();
        for (auto &mark : f.marks) {
            Json x = {
                {"phrase", mark.text}, {"scope", stages[mark.stage]}, {"span", in.span(mark.span)}};
            local.push_back(x);
            markers.push_back(x);
        }
        actors.push_back(f.actor);
        rows.push_back({{"actor", f.actor},
                        {"predicate", f.predicate},
                        {"rank", f.r.rank},
                        {"scope", stages[f.r.stage]},
                        {"basis", bases[f.r.basis]},
                        {"span", in.span(f.name_pos)},
                        {"evidence_span", in.span(f.evidence)},
                        {"sentence", f.sentence},
                        {"markers", local}});
    }
    for (auto &[k, g] : groups) {
        Json ns = Json::array();
        for (auto &[rank, f] : g)
            ns.push_back(in.span(f->name_pos));
        members.push_back(
            {{"stage", stages[k.first]},
             {"basis", bases[k.second]},
             {"members", ns},
             {"evidence", g.size() == 1
                              ? "one reported participant"
                              : "two compatible placings for the same stage and measurement"}});
    }
    Json result = {{"outcome", d.kind},
                   {"requested_rank", q.r.rank},
                   {"requested_scope", stages[q.r.stage]},
                   {"requested_basis", bases[q.r.basis]},
                   {"observed_scope", stages[d.observed.first]},
                   {"observed_basis", bases[d.observed.second]},
                   {"question", wording},
                   {"facts", rows},
                   {"actors", actors},
                   {"scope_markers", markers},
                   {"event_groups", members},
                   {"answer", report(d, groups.at(d.observed), q.r)},
                   {"reason", d.reason},
                   {"native_backend", "cpp-event-v1"},
                   {"selected_span", d.value ? in.span(d.value->name_pos) : Json(nullptr)},
                   {"value", d.value ? Json(d.value->actor) : Json(nullptr)},
                   {"reader_contract_id", reader_id},
                   {"graph_contract_id", selector_id}};
    if (!base) {
        Json forms = Json::object(), all = Json::object();
        std::set<string> contributors;
        for (auto f : used) {
            all[names[f->bank]].push_back(f->text);
            if (f->owner) {
                auto id = m.owners[f->owner];
                forms[id][names[f->bank]].push_back(f->text);
                contributors.insert(id);
            }
        }
        result["active_language_extensions"] =
            std::vector<string>(m.owners.begin() + 1, m.owners.end());
        result["used_language_extensions"] = contributors;
        result["used_language_forms"] = forms;
        result["language_forms"] = all;
    }
    return result;
}
Json run(const Model &model, const string &text) {
    require(model.sealed, "Unsealed reader");
    if (text.empty() || text.size() > 3200)
        return nullptr;
    Input in(text);
    if (in.chars.back() > 800)
        return nullptr;
    auto parts = split(in);
    if (!parts)
        return nullptr;
    for (bool base : {true, false}) {
        if (!base && model.owners.size() == 1)
            break;
        try {
            auto q = question(parts->first, model, base);
            Forms used = q.forms;
            auto fs = facts(in, parts->second, model, base, used);
            auto groups = group_facts(fs);
            auto d = select(groups, q.r);
            return trace(in, parts->first, q, fs, groups, d, used, model, base);
        } catch (const Miss &) {
        }
    }
    return nullptr;
}
int reply(const Json &result, char **out) {
    if (result.is_null())
        return 0;
    auto text = result.dump();
    auto memory = static_cast<char *>(std::malloc(text.size() + 1));
    if (!memory)
        throw std::bad_alloc();
    std::memcpy(memory, text.c_str(), text.size() + 1);
    *out = memory;
    return 1;
}
template <class F> int guarded(F f) {
    try {
        error.clear();
        return f();
    } catch (const std::exception &e) {
        error = e.what();
        return -1;
    } catch (...) {
        error = "Native race error";
        return -1;
    }
}
} // namespace

extern "C" void *anpm_race_new(void) {
    try {
        return new Model;
    } catch (...) {
        return nullptr;
    }
}
extern "C" int anpm_race_add(void *ptr, const char *owner, const char *bytes, size_t len) {
    return guarded([&] {
        require(ptr && owner && bytes && len <= 65536, "Invalid race record");
        auto &m = *static_cast<Model *>(ptr);
        auto p = Json::parse(bytes, bytes + len);
        bool base = !*owner;
        require(p.is_array() && p.size() == 2 &&
                    p[0] == (base ? "event-order.v1" : "event-language.v1") && p[1].is_string() &&
                    base == !m.base_added,
                "Unexpected race checkpoint format");
        uint16_t index = 0;
        if (!base) {
            string digest(owner);
            require(digest.size() == 64 &&
                        digest.find_first_not_of("0123456789abcdef") == string::npos &&
                        m.owners.size() < 2048 &&
                        std::find(m.owners.begin(), m.owners.end(), digest) == m.owners.end(),
                    "Invalid language owner");
            index = m.owners.size();
            m.owners.push_back(owner);
        }
        m.add(Json::parse(unpack(p[1].get_ref<const string &>())), index);
        m.base_added = true;
        return 1;
    });
}
extern "C" int anpm_race_seal(void *ptr) {
    return guarded([&] {
        require(ptr, "Missing reader");
        static_cast<Model *>(ptr)->seal();
        return 1;
    });
}
extern "C" int anpm_race_ask(void *ptr, const char *p, size_t n, char **out) {
    return guarded([&] {
        require(ptr && p && out, "Invalid native race request");
        *out = nullptr;
        if (n > 3200)
            return 0;
        return reply(run(*static_cast<Model *>(ptr), string(p, n)), out);
    });
}
extern "C" void anpm_race_free_text(char *out) { std::free(out); }
extern "C" void anpm_race_delete(void *ptr) { delete static_cast<Model *>(ptr); }
extern "C" const char *anpm_race_error(void) { return error.c_str(); }
extern "C" int anpm_race_preview(const char *p, size_t n, const char *text, size_t t, char **out) {
    return guarded([&] {
        require(p && text && out && n <= 1024 * 1024, "Invalid race lesson preview");
        *out = nullptr;
        Model m;
        m.add(Json::parse(p, p + n), 0);
        m.base_added = true;
        m.seal();
        if (t > 3200)
            return 0;
        return reply(run(m, string(text, t)), out);
    });
}

namespace anpm {
std::string deflate_bytes(std::string_view raw, int level) {
    uLongf len = compressBound(raw.size());
    string packed(len, '\0');
    require(compress2(reinterpret_cast<Bytef *>(packed.data()), &len,
                      reinterpret_cast<const Bytef *>(raw.data()), raw.size(), level) == Z_OK,
            "Cannot compress race checkpoint");
    packed.resize(len);
    return packed;
}
std::string prepare_race_delta(void *reader, const Json &delta) {
    auto &live = *static_cast<Model *>(reader);
    require(live.sealed && delta.is_object(), "Missing sealed race reader or typed lesson");
    Model preview(live);
    preview.sealed = false;
    preview.owners.emplace_back("candidate");
    preview.add(delta, static_cast<uint16_t>(preview.owners.size() - 1));
    preview.seal();
    Json novel = Json::object();
    for (auto bank : {Questions, Placings, Frames}) {
        auto entries = delta.find(names[bank]);
        if (entries == delta.end())
            continue;
        for (auto &[word, reading] : entries->items())
            if (!live.find(bank, word, false))
                novel[names[bank]][word] = reading;
    }
    for (auto &[bank, value] : delta.items())
        require(bank == names[Questions] || bank == names[Placings] || bank == names[Frames],
                "Expected a stage-and-measurement lesson");
    if (novel.empty())
        return {};
    auto bytes = deflate_bytes(novel.dump(-1, ' ', true), 9);
    constexpr std::string_view alphabet =
        "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!#$%&()*+-;<=>?@^_`{|}~";
    string encoded;
    for (size_t offset = 0; offset < bytes.size(); offset += 4) {
        size_t n = std::min(size_t(4), bytes.size() - offset);
        uint32_t word = 0;
        for (size_t i = 0; i < 4; ++i)
            word = (word << 8) | (i < n ? static_cast<unsigned char>(bytes[offset + i]) : 0);
        char group[5];
        for (int i = 4; i >= 0; --i) {
            group[i] = alphabet[word % 85];
            word /= 85;
        }
        encoded.append(group, n + 1);
    }
    return Json::array({"event-language.v1", encoded}).dump();
}
} // namespace anpm

#include "semantic_contracts.hpp"
namespace anpm::semantic {
// The semantic front end supplies grounded roles. Keep the same selector and
// partial-answer semantics as the published race reader.
Json select_positions(const Json &facts, const Json &query) {
    auto reading = [](const Json &v) {
        return Reading{rank_of(v.at("rank")), read_enum<Stage>(v.at("scope"), stages),
                       read_enum<Basis>(v.at("basis"), bases)};
    };
    try {
        std::vector<Fact> items;
        for (const auto &f : facts) {
            items.push_back(Fact{f.at("actor"),
                                 f.at("predicate"),
                                 f.at("span").get<Range>(),
                                 f.at("evidence_span").get<Range>(),
                                 reading(f),
                                 {},
                                 f.at("sentence"),
                                 {}});
            if (f.contains("markers"))
                for (const auto &m : f.at("markers"))
                    items.back().marks.push_back(Mark{nullptr, m.at("phrase"), m.at("span").get<Range>(),
                                                      read_enum<Stage>(m.at("scope"), stages), Any});
        }
        const auto groups = group_facts(items);
        const auto request = reading(query);
        const auto decision = select(groups, request);
        return {{"outcome", decision.kind},
                {"reason", decision.reason},
                {"graph_contract_id", selector_id},
                {"reader_contract_id", reader_id},
                {"answer", report(decision, groups.at(decision.observed), request)},
                {"selected_span", decision.value ? Json(decision.value->name_pos) : Json(nullptr)}};
    } catch (const Miss &) {
        return {{"outcome", "contradiction"}};
    }
}
} // namespace anpm::semantic
