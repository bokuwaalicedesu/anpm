#pragma once
#include <filesystem>
#include <nlohmann/json.hpp>
namespace anpm::learning {
nlohmann::json cycle(const std::filesystem::path &, bool automatic = false,
                     const std::string &only = "*");
nlohmann::json status(const std::filesystem::path &);
} // namespace anpm::learning
