#pragma once
#include <nlohmann/json.hpp>
#include <array>

// Existing APMs use three distinct graph keys. Keep the actual key in traces
// and lease lookups. Never rewrite a receipt or relax the bank/operation pins.
namespace anpm::pct_keys {
inline constexpr auto schema = "anpm.expression-dag.v1";
inline constexpr auto policy = "percentage-equation-v1";
inline nlohmann::json canonical(nlohmann::json base) {
    base["graph_schema"] = schema;
    base["policy"] = policy;
    return base;
}
inline std::array<nlohmann::json,3> candidates(const nlohmann::json& base) {
    auto old = base;
    old["policy"] = "teacher-graph-v1";
    old["graph_schema"] = "numeric-dag-v1";
    auto worker = old;
    worker["graph_schema"] = "moc.numeric-graph.v1";
    return {canonical(base), std::move(old), std::move(worker)};
}
} // namespace anpm::pct_keys
