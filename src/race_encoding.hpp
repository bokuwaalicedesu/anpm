#pragma once
#include <nlohmann/json.hpp>
#include <string>
namespace anpm {
std::string prepare_race_delta(void *sealed_reader, const nlohmann::json &delta);
std::string deflate_bytes(std::string_view data, int level);
} // namespace anpm
