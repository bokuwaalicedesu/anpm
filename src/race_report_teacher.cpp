#include "anpm/race_report_teacher.h"
#include <algorithm>
#include <array>
#include <cctype>
#include <cstring>
#include <map>
#include <regex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {
using std::string;
using Strings = std::vector<string>;
using Fields = std::vector<std::pair<string, Strings>>;
using Pairs = std::vector<std::pair<string, string>>;
struct Withheld : std::runtime_error {
  using std::runtime_error::runtime_error;
};
string quote(const string &text) {
  string out = "\"";
  for (unsigned char c : text) {
    if (c == '"' || c == '\\') {
      out += '\\';
      out += static_cast<char>(c);
    } else if (c == '\n')
      out += "\\n";
    else if (c == '\r')
      out += "\\r";
    else if (c == '\t')
      out += "\\t";
    else if (c >= 32)
      out += static_cast<char>(c);
    else
      throw Withheld("Control character in observed language.");
  }
  return out + '"';
}
string object(const Pairs &pairs) {
  string out = "{";
  for (const auto &[k, v] : pairs) {
    if (out.size() > 1)
      out += ",";
    out += quote(k) + ":" + v;
  }
  return out + "}";
}
string data(const Pairs &pairs) {
  Pairs quoted;
  for (const auto &[k, v] : pairs)
    quoted.emplace_back(k, quote(v));
  return object(quoted);
}
string array(const Strings &vals, bool already_json = false) {
  string s = "[";
  for (const auto &v : vals) {
    if (s.size() > 1)
      s += ",";
    s += already_json ? v : quote(v);
  }
  return s + "]";
}
void require(bool ok, const string &why) {
  if (!ok)
    throw Withheld(why);
}
bool member(const Strings &v, const string &x) {
  return std::find(v.begin(), v.end(), x) != v.end();
}
string normalized(const string &text) {
  string out;
  for (unsigned char c : text) {
    if (std::isspace(c)) {
      if (!out.empty() && out.back() != ' ')
        out += ' ';
    } else
      out += static_cast<char>(std::tolower(c));
  }
  if (!out.empty() && out.back() == ' ')
    out.pop_back();
  return out;
}
struct Teacher {
  anpm_race_teacher_call transport;
  void *context;
  Strings query(const string &type, const string &instruction,
                const string &input, const Fields &fields) const {
    Pairs pairs;
    for (const auto &[k, choices] : fields)
      pairs.emplace_back(k, array(choices));
    std::array<char, 4096> bytes{};
    if (transport(context, type.c_str(), instruction.c_str(), input.c_str(),
                  object(pairs).c_str(), bytes.data(), bytes.size()) != 0)
      throw std::runtime_error("Teacher transport failed.");
    Strings result;
    std::istringstream in(bytes.data());
    string s;
    while (std::getline(in, s))
      result.push_back(s);
    if (result.size() != fields.size())
      throw std::runtime_error("Malformed structured teacher response.");
    for (size_t i = 0; i < fields.size(); ++i)
      if (!fields[i].second.empty() && !member(fields[i].second, result[i]))
        throw std::runtime_error("Unknown teacher label.");
    return result;
  }
  string choice(const string &type, const string &instruction,
                const string &input, const Strings &options) const {
    return query(type, instruction, input, {{"result", options}}).front();
  }
  string answer(const string &story, const string &question,
                const Strings &people = {"Ava", "Theo"}) const {
    auto options = people;
    options.push_back("UNKNOWN");
    return choice(
        "witness",
        "Read the evidence literally and identify the person asked for. Use "
        "UNKNOWN when nobody or no unique answer can be identified from the "
        "stated evidence. Pay attention to which round and which specific kind "
        "of result the question asks about.",
        data({{"evidence", story}, {"question", question}}), options);
  }
};
struct Parts {
  string q, story, lead;
  std::array<string, 2> names, terms;
  std::array<int, 2> ranks;
};
Parts dissect(const Teacher &t, const string &q, const string &story) {
  auto a = t.query(
      "observe",
      "Extract the two participants and their first/second positions strictly "
      "from this RESULTS FRAGMENT alone. It may be about finishing, crossing "
      "the line or time rankings in qualifying or the final. "
      "Copy the first and second proper names in the literal order of mention. "
      "Set valid NO for prediction, negation, ties, different events, "
      "unsupported/unclear positions or revoked results. "
      "A qualifying-only report is fully usable as a qualifying report.",
      data({{"results fragment", story}}),
      {{"valid", {"YES", "NO"}},
       {"first_name", {}},
       {"second_name", {}},
       {"rank_of_first_name", {"FIRST", "SECOND", "OTHER"}},
       {"rank_of_second_name", {"FIRST", "SECOND", "OTHER"}}});
  require(a[0] == "YES" && a[3] != a[4] && a[3] != "OTHER" && a[4] != "OTHER",
          "No unique pair of completed observations.");
  static const std::regex actor("[A-Z][a-z]{1,21}");
  require(std::regex_match(a[1], actor) && std::regex_match(a[2], actor) &&
              a[1] != a[2],
          "Unbound participants.");
  static const std::regex banned(
      R"(\b(if|unless|might|perhaps|would|almost|predicted|no|not|never|tied|different|another|disqualified|potentially)\b)",
      std::regex::icase);
  require(!std::regex_search(story, banned),
          "Conditional or conflicting source.");
  std::smatch m;
  std::regex shape(
      "^((?:[A-Za-z][A-Za-z' \\-]{0,70},? +)?)" + a[1] +
      " +([a-z][a-z' \\-]{0,90}?)(?:,? +(?:and|while|whereas)|, +with) +" +
      a[2] + " +([a-z][a-z' \\-]{0,90})$");
  require(std::regex_match(story, m, shape),
          "Names or clause boundaries do not account for the complete report.");
  auto lead = normalized(m[1]);
  if (!lead.empty() && lead.back() == ',')
    lead.pop_back();
  return {q,
          story,
          lead,
          {a[1], a[2]},
          {normalized(m[2]), normalized(m[3])},
          {a[3] == "FIRST" ? 1 : 2, a[4] == "FIRST" ? 1 : 2}};
}
const Strings bases = {"official", "crossing", "time"};
string stage_of(const Teacher &t, const string &form) {
  const auto val =
      t.choice("stage",
               "Read only the quoted WORDS. Which round is explicitly "
               "mentioned in these very words? If the words have no explicit "
               "round name or equivalent, choose UNSPECIFIED. If explicitly "
               "the preliminary/qualifying phase choose QUALIFYING. If "
               "explicitly the final race round choose FINAL.",
               data({{"words", form}}), {"UNSPECIFIED", "QUALIFYING", "FINAL"});
  return val == "UNSPECIFIED" ? "event" : normalized(val);
}
string stage_name(const string &scope) {
  return scope == "event" ? "the race"
                          : scope == "final" ? "the final" : "qualifying";
}
string statement(const string &kind, const string &a, const string &b) {
  if (kind == "official")
    return "After applying all race rules, the judges officially declared " +
           a + " the WINNER and " + b + " the RUNNER-UP.";
  if (kind == "crossing")
    return a + " was first across the finish line and " + b +
           " was second across it.";
  return a + " had the fastest elapsed time and " + b +
         " had the second-fastest elapsed time.";
}
string query_for(const string &kind, int rank, const string &stage) {
  const string ordinal = rank == 1 ? "first" : "second";
  const string s =
      kind == "official"
          ? ("Who was officially " + ordinal)
          : kind == "crossing"
                ? ("Who physically crossed the finish line " + ordinal)
                : ("Who recorded the " +
                   string(rank == 1 ? "fastest" : "second-fastest") +
                   " elapsed time");
  return s + " in " + stage_name(stage) + "?";
}
struct Slot {
  int rank;
  string scope, basis, dependency;
};
const std::array<string, 2> witnesses = {"Ava", "Theo"};
Slot question_slot(const Teacher &t, const string &q) {
  auto stage = stage_of(t, q);
  // The first case identifies rank. The next three individually reverse one
  // measurement while keeping the other two fixed, identifying the requested
  // axis.
  std::array<string, 4> seen;
  for (size_t test = 0; test < 4; ++test) {
    string story = "Results from " + stage_name(stage) +
                   ". Staggered start times and assessed penalties mean these "
                   "orders can legitimately differ. ";
    for (size_t i : {2u, 1u, 0u}) {
      const size_t flip = (test == i + 1) ? 1 : 0;
      story += statement(bases[i], witnesses[flip], witnesses[1 - flip]) + " ";
    }
    seen[test] = t.answer(story, q + "?");
  }
  require(seen[0] != "UNKNOWN",
          "No named answer to unambiguous changed inputs.");
  const int rank = seen[0] == witnesses[0] ? 1 : 2;
  Strings flips;
  for (size_t i = 0; i < 3; ++i) {
    require(seen[i + 1] != "UNKNOWN", "Uncertain requested measurement.");
    if (seen[i + 1] != seen[0])
      flips.push_back(bases[i]);
  }
  require(flips.size() == 1, "The requested result did not track one "
                             "measurement under interventions.");
  if (stage != "event") {
    string other = stage == "final" ? "qualifying" : "the final";
    const string gap =
        stage == "final"
            ? " The final has not happened yet."
            : " The qualifying results have been lost and cannot be recovered.";
    auto check =
        t.answer("In " + other + ", " +
                     statement(flips[0], witnesses[1], witnesses[0]) + gap,
                 q + "?");
    require(check == "UNKNOWN",
            "Question failed the missing-stage intervention.");
  }
  return {rank, stage, flips[0], ""};
}
string replace_names(const Parts &parts, const string &a, const string &b) {
  auto out = std::regex_replace(
      parts.story, std::regex("\\b" + parts.names[0] + "\\b"), "@A@");
  out = std::regex_replace(out, std::regex("\\b" + parts.names[1] + "\\b"),
                           "@B@");
  out.replace(out.find("@A@"), 3, a);
  out.replace(out.find("@B@"), 3, b);
  return out;
}
string frame_basis(const Teacher &t, const string &frame) {
  return t.choice(
      "frame",
      "Does this short phrase specifically introduce the completed standings "
      "of an event, its finish-line order, its clocked times, or simply a "
      "round in which any kind of observation can occur? Choose any when the "
      "wording merely names a round. OTHER for practice, speculation or a "
      "different event.",
      data({{"introduction", frame}}),
      {"official", "crossing", "time", "any", "OTHER"});
}
Slot predicate_slot(const Teacher &t, const Parts &p, size_t i) {
  const auto &form = p.terms[i];
  auto basis = t.choice(
      "reported-measurement",
      "Determine what kind of completion the highlighted participant "
      "complement actually expresses. Choose physical crossing ONLY when line "
      "traversal is explicit or a prior explicit traversal is elliptically "
      "repeated. Use time for actual ranked times. Use official for a placing, "
      "result, winner or runner-up. Reject mere intention, a temporary lead, "
      "or an incomplete reference.",
      data({{"whole report", p.story}, {"highlighted complement", form}}),
      {"official", "crossing", "time", "OTHER"});
  require(basis != "OTHER", "Unsupported measurement in " + form);
  auto dependency = t.choice(
      "dependency",
      "Examine the highlighted fragment immediately following a name. Does it "
      "contain an independent complete reporting verb phrase? Or does it need "
      "an earlier matching assertion to supply the object or a missing "
      "comparative measure? Or is it a bare prepositional phrase giving a "
      "position that requires a completed-results frame? Read the highlighted "
      "fragment itself. The other participant is there just for grammatical "
      "context.",
      data({{"whole sentence", p.story}, {"highlighted fragment", form}}),
      {"independent_verb", "previous_reference", "positional_complement"});
  // Closed-class syntactic checks can make a learned label more conservative.
  // They cannot grant an unknown surface a meaning on their own.
  static const std::regex prep("^(?:in|at|as) +");
  static const std::regex anaphor("\\b(?:it|them|that|there)\\b");
  if (dependency != "independent_verb" && !std::regex_search(form, prep) &&
      !std::regex_search(form, anaphor)) {
    auto complete = t.choice(
        "self-contained",
        "Is the supplied string a standalone grammatical English sentence that "
        "reports a completed position or ranked time, requiring no previously "
        "mentioned object or action? Read the test sentence alone. Mark NO for "
        "missing verbs, fragmentary comparison, or an unresolved pronoun.",
        data({{"test sentence", "Mara " + form + "."}}), {"YES", "NO"});
    if (complete == "YES")
      dependency = "independent_verb";
    else if (basis == "time")
      dependency = "previous_reference";
  }
  if (std::regex_search(form, prep))
    dependency = "positional_complement";
  if (std::regex_search(form, anaphor))
    dependency = "previous_reference";
  if (i == 0 && dependency == "previous_reference")
    throw Withheld("First assertion has no earlier referent.");
  return {p.ranks[i], stage_of(t, form), basis,
          dependency == "independent_verb"
              ? "none"
              : dependency == "previous_reference" ? "previous" : "frame"};
}
string run(const Teacher &t, const string &q, const string &story,
           const string &visible, bool expand) {
  Parts parts = dissect(t, q, story);
  auto qs = question_slot(t, q);
  std::array<Slot, 2> facts = {predicate_slot(t, parts, 0),
                               predicate_slot(t, parts, 1)};
  string frame_scope = "event", frame_type = "any";
  if (!parts.lead.empty()) {
    frame_scope = stage_of(t, parts.lead);
    frame_type = frame_basis(t, parts.lead);
    if (frame_type == "OTHER" && facts[0].dependency == "frame" &&
        facts[1].dependency == "frame") {
      const string ending =
          parts.lead + " Ava in first place and Theo in second place.";
      auto judgment =
          t.choice("completed-frame",
                   "In this complete evidence, does the opening wording "
                   "establish the OFFICIAL completed standings of the stated "
                   "event, or could both initial positions still be reversed "
                   "in this same event? Choose COMPLETED only when the opening "
                   "explicitly describes a result, not progress.",
                   data({{"passage", ending}}), {"COMPLETED", "COULD_REVERSE"});
      if (judgment == "COMPLETED" &&
          t.answer(ending, query_for("official", 1, frame_scope)) == "Ava" &&
          t.answer(parts.lead + " Theo in first place and Ava in second place.",
                   query_for("official", 1, frame_scope)) == "Theo")
        frame_type = "official";
    }
    require(frame_scope != "event" && frame_type != "OTHER",
            "Opening words do not identify a usable stage.");
  }
  std::array<string, 2> effective;
  for (size_t i = 0; i < 2; ++i) {
    const auto &fact = facts[i];
    effective[i] = fact.scope == "event" ? frame_scope : fact.scope;
    if (i && effective[i] == "event" && fact.dependency != "none")
      effective[i] = effective[0];
    require(fact.dependency != "previous" ||
                (i && fact.basis == facts[0].basis),
            "Missing antecedent.");
    require(fact.dependency != "frame" ||
                ((!parts.lead.empty() && frame_type == fact.basis) ||
                 (i && facts[0].basis == fact.basis)),
            "Missing completed result frame.");
    for (int swap = 0; swap < 2; ++swap) {
      string changed =
          replace_names(parts, witnesses[swap], witnesses[1 - swap]);
      require(
          t.answer(changed, query_for(fact.basis, fact.rank, effective[i])) ==
              witnesses[(i + swap) % 2],
          "Unverified reported position: " + parts.terms[i]);
    }
  }
  require(effective[0] == effective[1] && facts[0].basis == facts[1].basis,
          "Two assertions do not support a common stage and measurement.");
  if (effective[0] == "qualifying") {
    auto s = replace_names(parts, "Ava", "Theo");
    require(t.answer(s, query_for(facts[0].basis, 1, "final")) == "UNKNOWN",
            "Qualifying report failed scope exclusion.");
  }
  const bool diff_stage = qs.scope != "event" && qs.scope != effective[0];
  const bool partial = diff_stage ||
                       (qs.scope == "event" && effective[0] == "qualifying") ||
                       qs.basis != facts[0].basis;
  const string expected =
      partial ? "UNKNOWN" : parts.names[qs.rank == facts[0].rank ? 0 : 1];
  auto foreground =
      t.choice("foreground",
               "What answer did the provided teacher response actually give to "
               "the user's specific question? Return the named person if it "
               "explicitly answered with that person. Use UNKNOWN if it said "
               "that the result cannot be determined from the story.",
               data({{"question", q}, {"response", visible}}),
               {parts.names[0], parts.names[1], "UNKNOWN"});
  if (foreground != expected) {
    require(partial && !diff_stage && qs.basis != facts[0].basis,
            "Foreground result failed source grounding.");
    // An initially asserted name may be an assumption. The teacher must
    // explicitly acknowledge a possible counterexample with swapped orders.
    for (int i = 0; i < 2; ++i) {
      auto s = replace_names(parts, witnesses[i], witnesses[1 - i]);
      const size_t first_index = (facts[0].rank == 1) ? i : 1 - i;
      const string a = witnesses[first_index], b = witnesses[1 - first_index];
      // Keep every reported placing fixed. Construct two complete, legal
      // outcomes in which the requested measurement has opposite winners.
      for (int reverse = 0; reverse < 2; ++reverse) {
        const string x = reverse ? b : a, y = reverse ? a : b;
        string full =
            s + ". Staggered starts and time penalties are allowed. " +
            statement(qs.basis, x, y) + " " + statement(facts[0].basis, a, b);
        require(
            t.answer(full, q + "?") == (qs.rank == 1 ? x : y) &&
                t.answer(full, query_for(facts[0].basis, 1, effective[0])) == a,
            "No verified pair of completions for the foreground assumption.");
      }
    }
  }
  auto slot = [](const Slot &x) {
    Strings a = {std::to_string(x.rank), quote(x.scope), quote(x.basis)};
    if (!x.dependency.empty())
      a.push_back(quote(x.dependency));
    return array(a, true);
  };
  Pairs questions = {{q, slot(qs)}};
  Pairs placings = {{parts.terms[0], slot(facts[0])},
                    {parts.terms[1], slot(facts[1])}};
  Strings notes;
  if (expand) {
  const size_t index = facts[0].dependency == "none" ? 0 : 1;
  const auto qforms = t.query(
      "rewrite-question",
      "You are creating a paraphrase dataset. Rewrite this English question "
      "twice. Each output MUST differ from the input and from the other "
      "output. "
      "Use a natural synonym or change the syntax; preserve what the speaker "
      "is asking, including the round or measurement. No participant names. "
      "Return a concise question suitable for a conversation and a second "
      "suitable for a results report.",
      data({{"question to rephrase", q + "?"}}),
      {{"conversational", {}}, {"sports_report", {}}});
  const auto pforms = t.query(
      "rewrite-placing",
      "For a paraphrase dataset, generate TWO distinct new descriptions "
      "equivalent to the given phrase. Each must use different words from the "
      "original. "
      "The phrase comes immediately after an athlete's name. Preserve the "
      "exact placement, round and measurement. No name, question or full "
      "sentence. "
      "Produce one short plain-language phrase and one sports-report phrase.",
      data({{"replace only this phrase", parts.terms[index]},
            {"passage for context", parts.story}}),
      {{"plain", {}}, {"sports_report", {}}});
  static const std::regex words("[a-z]+(?:[-' ][a-z]+)*");
  auto equivalent = [&](const string &original, const string &alternative) {
    return t.choice("interchangeability",
                    "Consider these original and proposed expressions "
                    "independently. "
                    "Would changing the original into the proposal silently "
                    "change which sporting event, subset of participants, "
                    "timing, trophy or margin is being asked about? "
                    "Mark ADDS_DETAIL for a new event type, group, sanction, "
                    "medal, victory margin or component not expressed in the "
                    "original. SAME requires an interchangeable event "
                    "reference and constraints.",
                    data({{"original", original}, {"proposed", alternative}}),
                    {"SAME", "ADDS_DETAIL"}) == "SAME";
  };
  for (const auto &suggested : qforms) {
    auto altq = normalized(suggested);
    if (!altq.empty() && altq.back() == '?')
      altq.pop_back();
    if (altq != q && altq.size() <= 96 && std::regex_match(altq, words)) {
      try {
        require(equivalent(q, altq),
                "Changed the referenced event or its constraints.");
        const auto proposed = question_slot(t, altq);
        if (slot(proposed) == slot(qs)) {
          questions.emplace_back(altq, slot(proposed));
          notes.push_back("verified question: " + altq);
          break;
        } else
          notes.push_back("different requested relation: " + altq);
      } catch (const Withheld &e) {
        notes.push_back(altq + ": " + e.what());
      }
    }
  }
  for (const auto &suggested : pforms) {
    auto altpred = normalized(suggested);
    if (!altpred.empty() && altpred.back() == '.')
      altpred.pop_back();
    if (!altpred.empty() && altpred != parts.terms[0] &&
        altpred != parts.terms[1] && altpred.size() <= 96 &&
        std::regex_match(altpred, words)) {
      try {
        require(equivalent(parts.terms[index], altpred),
                "Changed the reported event or its constraints.");
        Parts variant = parts;
        const auto at = variant.story.find(
            parts.terms[index], variant.story.find(variant.names[index]) +
                                    variant.names[index].size());
        require(at != string::npos,
                "Could not replace a complete source fragment.");
        variant.story.replace(at, parts.terms[index].size(), altpred);
        variant.terms[index] = altpred;
        const auto &wanted = facts[index];
        const auto proposed = predicate_slot(t, variant, index);
        require(slot(proposed) == slot(wanted),
                "Alternative has different measurement or dependency.");
        for (int swap = 0; swap < 2; ++swap) {
          auto expanded =
              replace_names(variant, witnesses[swap], witnesses[1 - swap]);
          require(t.answer(expanded, query_for(wanted.basis, wanted.rank,
                                               effective[index])) ==
                      witnesses[(index + swap) % 2],
                  "Changed-name test failed.");
          auto other = statement(
              wanted.basis, witnesses[(swap + 1 - (parts.ranks[0] == 2)) % 2],
              witnesses[(swap + (parts.ranks[0] == 2)) % 2]);
          require(
              t.choice(
                  "contradiction",
                  "The two statements describe exactly the SAME round, under "
                  "the "
                  "same race rules and the SAME measurement. Can both hold, if "
                  "the new wording reports merely progress, expectation, a "
                  "different award, or some other quantity? Answer "
                  "BOTH_POSSIBLE "
                  "for such ambiguity. EXCLUSIVE only if they necessarily "
                  "contradict.",
                  data({{"proposed passage", expanded},
                        {"alternative standings for exactly that round",
                         other}}),
                  {"EXCLUSIVE", "BOTH_POSSIBLE"}) == "EXCLUSIVE",
              "Could agree with the opposite completed outcome.");
        }
        placings.emplace_back(altpred, slot(proposed));
        notes.push_back("verified placing: " + altpred);
        break;
      } catch (const Withheld &e) {
        notes.push_back(altpred + ": " + e.what());
      }
    }
  }
  }
  const string delta = object(
      {{"question_forms", object(questions)},
       {"placing_forms", object(placings)},
       {"frame_forms",
        parts.lead.empty()
            ? "{}"
            : object({{parts.lead, array({frame_scope, frame_type})}})}});
  return object({{"delta", delta},
                 {"alternative_checks", array(notes)},
                 {"grounded", quote(expected)},
                 {"foreground", quote(foreground)},
                 {"source_names", array({parts.names[0], parts.names[1]})}});
}
} // namespace
static int teach(bool expand, const char *q, const char *s,
                                      const char *v,
                                      anpm_race_teacher_call callback,
                                      void *ctx, char *output, size_t cap) {
  if (!q || !s || !v || !callback || !output || cap == 0)
    return 2;
  try {
    const auto text = run({callback, ctx}, q, s, v, expand);
    if (text.size() + 1 > cap)
      return 2;
    std::memcpy(output, text.c_str(), text.size() + 1);
    return 0;
  } catch (const std::exception &e) {
    std::snprintf(output, cap, "%s", e.what());
    return dynamic_cast<const Withheld *>(&e) ? 1 : 2;
  }
}

extern "C" int anpm_race_teach_report(const char *question, const char *passage,
                                      const char *visible, anpm_race_teacher_call callback,
                                      void *context, char *output, size_t cap) {
  return teach(false, question, passage, visible, callback, context, output, cap);
}
extern "C" int anpm_race_research_report(const char *question, const char *passage,
                                         const char *visible, anpm_race_teacher_call callback,
                                         void *context, char *output, size_t cap) {
  return teach(true, question, passage, visible, callback, context, output, cap);
}
