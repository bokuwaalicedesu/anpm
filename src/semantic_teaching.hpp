#pragma once
#include "workers_internal.hpp"

namespace anpm::workers_detail {
// Verify the durable proof and its declared subordinate teacher receipts, including old jobs.
json verify_language_proof(const fs::path &root, const json &provenance);
std::optional<json> replay_language_example(const fs::path &store, const json &item);
void retain_language_example(const fs::path &store, const json &item, json &decision);
} // namespace anpm::workers_detail
