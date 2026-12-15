#pragma once
#include "anpm/store.h"
#include <nlohmann/json.hpp>
#include <map>
#include <optional>
namespace anpm::scene {
using json = nlohmann::json;
using std::string;
string template_scene(const string &, int, int);
std::optional<int> paint(const string &);
bool matches(const string &, int);
std::optional<std::map<int, int>> bind(const string &, const json &, const string &);
json lower(const json &);
json pack(const json &);
json graph(anpm_store *, const string &, const string &, const std::map<int, int> &values = {});
string emit(const string &, const std::map<int, int> &);
} // namespace anpm::scene
