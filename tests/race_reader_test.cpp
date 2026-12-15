#include "anpm/race.h"

#include <cstring>
#include <iostream>
#include <nlohmann/json.hpp>
#include <stdexcept>
#include <string>

using json = nlohmann::json;

static void check(bool accepted, const char *message) {
    if (!accepted)
        throw std::runtime_error(message);
}
static json eval(const json &model, const std::string &prompt) {
    char *out = nullptr;
    const auto wire = model.dump();
    int status = anpm_race_preview(wire.data(), wire.size(), prompt.data(), prompt.size(), &out);
    if (status < 0)
        throw std::invalid_argument(anpm_race_error());
    if (!status)
        return nullptr;
    const std::string response(out);
    anpm_race_free_text(out);
    return json::parse(response);
}
int main() {
    try {
        json model = {{"topic", "test rankings"},
                      {"pred", {{"placed first", 1}, {"placed second", 2}}},
                      {"scopes", {{"in qualifying", "qualifying"}, {"in the final", "final"}}},
                      {"q", {{"who won", {1, "event"}}, {"who won the final", {1, "final"}}}},
                      {"question_forms", {{"who crossed first", {1, "event", "crossing"}}}},
                      {"placing_forms",
                       {{"crossed first", {1, "event", "crossing", "none"}},
                        {"crossed it second", {2, "event", "crossing", "previous"}},
                        {"was quickest", {1, "event", "time", "none"}},
                        {"the next quickest", {2, "event", "time", "previous"}},
                        {"in second", {2, "event", "official", "frame"}}}},
                      {"frame_forms", {{"the final ended with", {"final", "official"}}}}};
        auto crossing =
            eval(model, "Who crossed first? Bo crossed first and Mary crossed it second.");
        check(crossing["value"] == "Bo" && crossing["observed_basis"] == "crossing",
              "crossing order");
        auto bounded = eval(model, "Who crossed first? Bo placed first and Mary placed second.");
        check(bounded["value"].is_null() && bounded["outcome"] == "basis_only",
              "official cannot prove crossing");
        auto timed = eval(
            model, "Who won the final? In qualifying, Bo was quickest and Mary the next quickest.");
        check(timed["outcome"] == "scope_only" && timed["observed_basis"] == "time",
              "qualifying time");
        check(
            eval(model, "Who crossed first? Bo placed first and Mary crossed it second.").is_null(),
            "dangling anaphor");
        check(eval(model, "Who won? Bo might have placed first and Mary placed second.").is_null(),
              "hypothetical");
        check(eval(model, "Who won? Bo placed first and Mary placed first.").is_null(),
              "conflicting ranks");
        check(eval(model, "Who won? In second and Mary placed first.").is_null(),
              "incomplete subject");
        check(eval(model,
                   "Who won the final? The final ended with Bo in second and Mary placed first.")
                      ["value"] == "Mary",
              "bound frame");
        auto reversed = eval(
            model, "In the final, Bo placed second and Mary placed first — Who won the final?");
        check(reversed["value"] == "Mary" && reversed["native_backend"] == "cpp-event-v1",
              "evidence first");
        auto bad = model;
        bad["question_forms"]["who won"] = {2, "event", "time"};
        try {
            eval(bad, "");
            throw std::runtime_error("conflicting incumbent accepted");
        } catch (const std::invalid_argument &) {
        }
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
