#pragma once
#include <nlohmann/json.hpp>
#include "anpm/store.h"

namespace anpm::semantic {
using Json = nlohmann::json;
// A checked read-only projection of a published reader, shared with the fixture builder.
Json purchase_capability(anpm_store *store, const Json &fields);
Json select_positions(const Json &facts, const Json &query);
} // namespace anpm::semantic
