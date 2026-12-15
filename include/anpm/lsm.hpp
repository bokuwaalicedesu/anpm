#pragma once
#include <nlohmann/json.hpp>
#include <string>

namespace anpm::lsm {
// Returns immutable UTF-8 byte ranges, learned roles, and directed links between span indices.
// Throws on a missing or invalid model. A resource limit produces an explicit, empty prediction.
nlohmann::json predict(const std::string &model_path, const std::string &text);
// Exact token boundaries for the verified teaching adapter. Offsets are UTF-8 bytes.
nlohmann::json tokens(const std::string &text);
// Returns "" when no local generation exists. Serving must then use the shared base.
std::string active_path(const std::string &store);
std::string model_id(const std::string &path);
} // namespace anpm::lsm
