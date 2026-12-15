#pragma once
#include <nlohmann/json.hpp>
#include <functional>
#include <optional>
#include <string>
#include <vector>
namespace anpm::scene {
using Nominate = std::function<std::string(const std::string &, const std::vector<std::string> &)>;
std::optional<nlohmann::json> review_scene(const std::string &, const nlohmann::json &, const Nominate &);
} // namespace anpm::scene
