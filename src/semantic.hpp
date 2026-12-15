#pragma once
#include "engine_internal.hpp"
#include "semantic_contracts.hpp"
namespace anpm::semantic {
using eng::StoreHandle;
using std::string;
struct Failure {
    string decision, reason;
};
inline void verify(bool condition, string category, string reason) {
    if (!condition) throw Failure{std::move(category), std::move(reason)};
}
Json semantic_request(const StoreHandle &store, const string &prompt, const Json &opts,
                      const Json *verified_labels = nullptr);
Json prepare_line_capability(const StoreHandle &store);
void execute_purchase(const StoreHandle &, Json &trace, const Json &opts);
void execute_positions(const StoreHandle &, Json &trace, const Json &opts);
} // namespace anpm::semantic
