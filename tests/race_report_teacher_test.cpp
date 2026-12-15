#include "anpm/race_report_teacher.h"
#include <algorithm>
#include <array>
#include <cstdio>
#include <cstdlib>
#include <string>
using std::string;
struct Study {
  bool conflict = false;
  bool unsupported = false;
  bool saw_rewrite = false;
  int calls = 0;
};
int read(void *ptr, const char *label, const char *, const char *raw,
         const char *, char *out, size_t cap) {
  auto &s = *static_cast<Study *>(ptr);
  s.calls++;
  string k(label), input(raw), reply;
  if (k == "observe")
    reply = s.unsupported ? "NO\nIra\nNia\nFIRST\nSECOND"
                          : "YES\nIra\nNia\nFIRST\nSECOND";
  else if (k == "stage")
    reply = "UNSPECIFIED";
  else if (k == "witness") {
    if (input.find("penalties mean") != string::npos)
      reply = s.conflict
                  ? "UNKNOWN"
                  : (input.find("declared Theo the WINNER") != string::npos
                         ? "Theo"
                         : "Ava");
    else {
      auto a = input.find("Ava claimed");
      bool a_first = a != string::npos;
      bool second = input.find("officially second") != string::npos;
      reply = (a_first != second) ? "Ava" : "Theo";
    }
  } else if (k == "reported-measurement")
    reply = "official";
  else if (k == "dependency")
    reply = "independent_verb";
  else if (k == "rewrite-question") {
    s.saw_rewrite = true;
    reply = "Who prevailed?\nWho prevailed?";
  } else if (k == "rewrite-placing") {
    s.saw_rewrite = true;
    reply = "claimed victory\nclaimed victory";
  } else if (k == "foreground")
    reply = "Ira";
  else
    return 1;
  if (reply.size() + 1 > cap)
    return 1;
  std::snprintf(out, cap, "%s", reply.c_str());
  return 0;
}
int main() {
  std::array<char, 2048> output{};
  Study s;
  auto run = [&]() {
    return anpm_race_teach_report(
        "who prevailed", "Ira claimed victory and Nia ended second", "Ira",
        read, &s, output.data(), output.size());
  };
  if (run() != 0 || s.saw_rewrite ||
      string(output.data())
              .find("\"who prevailed\":[1,\"event\",\"official\"]") ==
          string::npos)
    return 1;
  if (anpm_race_research_report(
          "who prevailed", "Ira claimed victory and Nia ended second", "Ira",
          read, &s, output.data(), output.size()) != 0 ||
      !s.saw_rewrite)
    return 5;
  s.conflict = true;
  if (run() != 1)
    return 2;
  s.unsupported = true;
  s.calls = 0;
  if (run() != 1 || s.calls != 1)
    return 3;
  if (anpm_race_teach_report(nullptr, nullptr, nullptr, nullptr, nullptr,
                             nullptr, 0) != 2)
    return 4;
  return 0;
}
