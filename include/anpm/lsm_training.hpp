#pragma once
#include "anpm/lsm.hpp"
#include <functional>

namespace anpm::lsm {
// Trusted in-process boundary for supervision already checked by a native verifier.
// Do not expose this call as an unvalidated teacher, HTTP or desktop submission.
// Each row supplies prompt, spans with [begin,end) UTF-8 byte offsets and label,
// lower-case SHA-256 proof, optional directed relations by span index and split
// (train or retention). An omitted relations field derives the schema's defaults.
// Learns from all prior committed rows and verified race examples in this store.
// Exceptions leave the previously committed generation available.
nlohmann::json learn(const std::string &store, const std::string &data,
                     const nlohmann::json &verified);
// The gate runs synchronously on the reloaded candidate, before any publication.
// Its predictor is scoped to this call. Do not retain it or recursively train.
using Predictor = std::function<nlohmann::json(const std::string &)>;
using Gate = std::function<nlohmann::json(const Predictor &)>;
nlohmann::json learn(const std::string &store, const std::string &data,
                     const nlohmann::json &verified, const Gate &gate);
} // namespace anpm::lsm
