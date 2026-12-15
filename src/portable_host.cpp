#include "anpm/portable_host.h"
#include "portable_server_policy.hpp"
#include "anpm/induced.h"
#include "anpm/purchase.h"
#include "anpm/ram_guard.h"
#include "anpm/graph_codec.h"
#include "anpm/transport.h"

#include <nlohmann/json.hpp>

#include <cstdlib>
#include <cstring>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {
using json = nlohmann::json;
using FreeText = void (*)(void *);

json decode(char *raw, FreeText release) {
    std::unique_ptr<char, FreeText> owned(raw, release);
    if (!raw) throw std::runtime_error("Missing domain response");
    return json::parse(raw);
}

int reply(const json &value, char **out) {
    *out = ::strdup(value.dump().c_str());
    return *out ? 1 : -1;
}

int describe(const char *store, void *, char **out) noexcept {
    try {
        char *raw = nullptr;
        if (anpm_induced_active_records(store, &raw) != 1) return -1;
        json concepts = json::array();
        for (const auto &row : decode(raw, anpm_induced_free)) {
            json fields;
            for (const char *name : {"id", "aliases", "input_port", "output_port", "domain"})
                fields[name] = row.at(name);
            concepts.push_back(std::move(fields));
        }
        return reply(concepts, out);
    } catch (...) {
        return -1;
    }
}

int lesson_result(const char *store, const char *lesson_id, void *, char **out) noexcept {
    try {
        char *raw = nullptr;
        if (anpm_induced_discovery_status(store, lesson_id, &raw) != 1) return -1;
        return reply(decode(raw, anpm_induced_free), out);
    } catch (...) {
        return -1;
    }
}

// Give the ordinary portable purchase verifier the first opportunity to bind
// taxes. A price for a learned group is ambiguous until the price basis is clear.
int offline_query(const char *store, const std::string &prompt, char **out) {
    char *raw = nullptr;
    int rc = anpm_portable_bind_purchase(prompt.c_str(), &raw);
    if (rc < 0) return -1;
    if (rc == 1) {
        auto item = decode(raw, anpm_portable_free).at("item").get<std::string>();
        rc = anpm_induced_contains_quantity_unit(store, item.c_str());
        if (rc <= 0) return rc;
        return reply({{"status","deferred"}, {"answer",nullptr}, {"teacher_calls",0},
                      {"pathways",json::array()}, {"connections",json::array()},
                      {"outputs",json::object()},
                      {"reason","Specify an item-price calculation for this learned unit. The taxed pricing basis is unresolved."}},
                     out);
    }
    json request, evidence;
    rc = anpm_induced_bind(prompt.c_str(), &raw);
    if (rc < 0) return -1;
    if (rc == 1) {
        request = decode(raw, anpm_induced_free);
    } else {
        rc = anpm_purchase_wording_learned_binding(store, prompt.c_str(), &raw);
        if (rc <= 0) return rc;
        auto binding = decode(raw, anpm_purchase_free);
        request = binding.at("request");
        evidence = binding.at("evidence");
    }
    raw = nullptr;
    rc = anpm_induced_route(store, request.dump().c_str(), &raw);
    if (rc < 0) return -1;
    auto result = decode(raw, anpm_induced_free);
    if (!evidence.is_null()) result["wording"] = std::move(evidence);
    return reply(result, out);
}

bool valid_text(const json &value) {
    return value.is_string() && value.get_ref<const std::string &>().find('\0') == std::string::npos;
}

int discovery(const char *store, const char *method, const char *route, const char *input,
              void *, int *status, char **out) noexcept {
    try {
        *status = 200;
        std::string_view path(route);
        char *raw = nullptr;
        int rc = 0;
        FreeText release = anpm_induced_free;
        if (std::string_view(method) == "GET") {
            constexpr std::string_view prefix = "/v1/discover/";
            constexpr std::string_view suffix = "/evidence";
            if (!path.starts_with(prefix) || !path.ends_with(suffix)) return 0;
            std::string id(path.substr(prefix.size(), path.size()-prefix.size()-suffix.size()));
            rc = anpm_induced_export_evidence(store, id.c_str(), &raw);
        } else {
            const auto body = json::parse(input);
            if (path == "/v1/ask") {
                if (!valid_text(body.at("prompt"))) return -1;
                return offline_query(store, body.at("prompt").get_ref<const std::string &>(), out);
            }
            if (path == "/v1/discover/import") {
                rc = anpm_induced_import_evidence(store, input, &raw);
            } else if (path == "/v1/discover/wording") {
                if (!valid_text(body.at("lesson_id")) || !valid_text(body.at("graph_id")) ||
                    !body.at("prompts").is_array()) return -1;
                release = anpm_purchase_free;
                rc = anpm_purchase_wording_teach(store, input, &raw);
            } else if (path == "/v1/discover") {
                if (!valid_text(body.at("lesson_id")) || !valid_text(body.at("lesson"))) return -1;
                // Pass only a quoted string: the domain ABI also accepts *trusted*
                // identity overrides, which an inbound client may never supply.
                rc = anpm_induced_discover(store, body.at("lesson_id").get_ref<const std::string &>().c_str(),
                                           body.at("lesson").dump().c_str(), nullptr, nullptr, &raw);
            } else {
                return 0;
            }
        }
        if (rc != 1) {
            release(raw);
            if (release == anpm_induced_free && anpm_induced_last_errno()) {
                *status = 503;
                return reply({{"error","Teaching store or verifier unavailable"}}, out);
            }
            return -1;
        }
        return reply(decode(raw, release), out);
    } catch (...) {
        return -1;
    }
}

int configured_teacher(const char *messages, const char *schema, int budget, void *, char **out) noexcept {
    try {
        char *snapshot = nullptr;
        const int allowed = anpm_ram_require_headroom(10,1,&snapshot);
        anpm_store_free(snapshot);
        if (allowed != 1) return -1;
        json req = {{"messages",json::parse(messages)}, {"response_schema",json::parse(schema)},
                    {"max_tokens",budget}, {"require_messages",true}};
        char *raw = nullptr, *incomplete = nullptr;
        int rc = anpm_teacher_complete(req.dump().c_str(),nullptr,nullptr,&raw,&incomplete);
        anpm_transport_free(incomplete);
        if (rc != 1) {
            anpm_transport_free(raw);
            return -1;
        }
        return reply(decode(raw,anpm_transport_free),out);
    } catch (...) {
        return -1;
    }
}
} // namespace

extern "C" int anpm_portable_host_start(const char *store, const char *host, uint16_t port,
                                        anpm_portable_server **out, uint16_t *bound) {
    const anpm_portable_server_hooks hooks{discovery, describe, lesson_result, nullptr};
    return anpm::portable_detail::start_server(store, host, port, &hooks, out, bound, true);
}

extern "C" int anpm_portable_host_teach(const char *store, const char *capability,
                                        const char *id, char **out) {
    if (!store || !capability || !id || !out) return -1;
    *out = nullptr;
    try {
        char *identity = nullptr;
        if (anpm_teacher_configuration(&identity) != 1) return -1;
        json req = {{"capability",capability}, {"lesson_id",id},
                    {"teacher_identity",decode(identity,anpm_transport_free)}};
        return anpm_portable_teach_capability(store,req.dump().c_str(),configured_teacher,nullptr,out);
    } catch (...) {
        return -1;
    }
}
