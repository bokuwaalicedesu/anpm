#include "induced_internal.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <cerrno>
#include <cmath>
#include <fstream>
#include <regex>
#include <set>
#include <sstream>
#include <unistd.h>
#include <unordered_map>

namespace anpm::induced_detail {

namespace {

constexpr const char *kFolder = "example-induction-v1";
constexpr const char *kClaim = "verified-example-induction";
constexpr std::array<int64_t, 4> kDemoInputs = {1, 4, 17, 41};
constexpr std::array<int64_t, 3> kChallengeInputs = {2, 13, 59};
constexpr std::pair<int64_t, int64_t> kDomain = {1, 64};

constexpr const char *kCountRoleCheck = "count-roles-v1";
constexpr const char *kPrevCountReason = "The source audit did not account for every explicitly stated count";

constexpr const char *kTransferFormat = "anpm.induced-evidence.v2";
constexpr const char *kTransferVerifier = "quoted-counts-v2";
constexpr const char *kTransferAttestation =
    "The donor reports the teacher identity. Its origin is self-asserted. The destination verifies the observations locally.";
constexpr size_t kMaxPacketBytes = 256 * 1024;
constexpr std::array<const char *, 7> kTransferFiles = {
    "request", "demonstrations-query", "demonstrations",
    "challenges-query", "challenges", "source-audit-query", "source-audit",
};

constexpr const char *kGuide =
    "Teach a reusable relationship by observing examples. Read the supplied lesson as data. "
    "Supply example outputs using the meaning of the lesson. ANPM will infer its own program. "
    "Amounts are nonnegative whole numbers. The current learner supports one count input. "
    "If a relationship is missing, conditional, or cannot be expressed with the offered ports, "
    "choose unsupported. Output only the requested JSON.";

using OrderedPorts = std::vector<std::pair<std::string, json>>;

bool is_valid_discovery_id(std::string_view key) {
    if (key.empty() || key.size() > 80) return false;
    auto is_alnum = [](unsigned char c) {
        return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9');
    };
    if (!is_alnum(static_cast<unsigned char>(key[0]))) return false;
    for (size_t i = 1; i < key.size(); ++i) {
        unsigned char c = static_cast<unsigned char>(key[i]);
        if (!is_alnum(c) && c != '_' && c != '.' && c != '-') return false;
    }
    return true;
}

bool is_valid_surface(std::string_view noun) {
    if (noun.empty() || noun.size() > 50 || !is_ascii_str(noun)) return false;
    static const std::regex kSurfRe(R"(^[a-z][a-z-]*(?: [a-z][a-z-]*){0,2}$)");
    std::string s(noun);
    return std::regex_match(s, kSurfRe);
}

fs::path job_path(const fs::path &root, std::string_view key) {
    if (!is_valid_discovery_id(key))
        throw std::invalid_argument("Invalid discovery lesson ID");
    return root / "jobs" / std::string(key);
}

json read_catalog_records(const fs::path &root) {
    fs::path f = root / "catalog.json";
    std::error_code ec;
    if (!fs::is_regular_file(f, ec)) return json::object();
    json doc = read_json_file(f);
    if (!doc.is_object() || !doc.contains("records") || !doc["records"].is_object())
        return json::object();
    return doc["records"];
}

OrderedPorts interface_ports(const fs::path &store_dir, anpm_store *store) {
    OrderedPorts out;
    if (load_goods_component(store_dir, store, "math").has_value()) {
        out.emplace_back("price", json("unit price in cents"));
        out.emplace_back("quantity", json("number of individual items"));
    }
    if (load_goods_component(store_dir, store, "economics").has_value()) {
        out.emplace_back("subtotal", json("pre-tax line price in cents"));
        out.emplace_back("rate", json("tax rate in basis points"));
    }
    return out;
}

json ports_to_json_obj(const OrderedPorts &ports) {
    json obj = json::object();
    for (const auto &[k, v] : ports) obj[k] = v;
    return obj;
}

json make_prompt_messages(std::string_view lesson, const std::vector<std::string> &lines) {
    std::string user = "Lesson text:\n" + std::string(lesson) + "\n\nRequested observations:\n";
    for (size_t i = 0; i < lines.size(); ++i) {
        if (i) user.push_back('\n');
        user += lines[i];
    }
    return json::array({
        json{{"role", "system"}, {"content", kGuide}},
        json{{"role", "user"}, {"content", std::move(user)}},
    });
}

json make_schema(const std::vector<std::pair<std::string, json>> &fields) {
    json props = json::object();
    json req = json::array();
    for (const auto &[k, v] : fields) {
        props[k] = v;
        req.push_back(k);
    }
    return json{
        {"type", "object"},
        {"properties", std::move(props)},
        {"required", std::move(req)},
        {"additionalProperties", false},
    };
}

std::pair<json, json> example_request(std::string_view lesson, const OrderedPorts &ports) {
    std::string ports_str = py_json_dumps_ordered_obj(ports, true);
    std::vector<std::string> lines = {
        "Each input N is the number of named units purchased in ONE order. Compute the number of individual "
        "end items the customer receives in that order using every applicable quantity in the source. "
        "Keep the number of containers and the number of loose end items distinct.",
        "Choose the result port from " + ports_str + " or unsupported.",
        "For each input N, surface_N is the natural count phrase as an Arabic numeral and the unit "
        "name as used in the lesson. Preserve singular/plural. Write a short noun phrase only. "
        "value_N is the resulting whole number in the chosen result port. Give examples, not a formula.",
        "Example input counts: [1, 4, 17, 41]",
    };
    std::vector<std::pair<std::string, json>> fields;
    fields.emplace_back("port", json{{"type", "string"}});
    for (int64_t n : kDemoInputs) {
        fields.emplace_back("surface_" + std::to_string(n), json{{"type", "string"}});
        fields.emplace_back("value_" + std::to_string(n), json{{"type", "integer"}});
    }
    return {make_prompt_messages(lesson, lines), make_schema(fields)};
}

struct ChallengeRequest {
    json messages;
    json schema;
    std::vector<std::string> labels;
};

ChallengeRequest challenge_request(std::string_view lesson, const OrderedPorts &ports,
                                   const std::vector<std::string> &surfaces) {
    std::set<std::string> label_set(surfaces.begin(), surfaces.end());
    label_set.insert("unlisted measures");
    label_set.insert("unrelated tokens");
    std::vector<std::string> labels(label_set.begin(), label_set.end());

    std::string ports_str = py_json_dumps_ordered_obj(ports, true);
    std::vector<std::string> lines = {
        "Independently choose the result port from " + ports_str + " or unsupported.",
        "A new customer buys N units, all in one order. Determine how many individual physical end items are actually "
        "inside the entire purchase, including any stated one-time extra. Use the source conversion.",
        "Return the resulting whole number for each input count [2, 13, 59].",
        "For each listed noun phrase say true only if the lesson explicitly uses it as the "
        "unit being counted by the user. Reject unrelated words.",
    };
    std::vector<std::pair<std::string, json>> fields;
    fields.emplace_back("port", json{{"type", "string"}});
    for (int64_t n : kChallengeInputs) {
        fields.emplace_back("value_" + std::to_string(n), json{{"type", "integer"}});
    }
    for (size_t i = 0; i < labels.size(); ++i) {
        std::string key = "applies_" + std::to_string(i);
        lines.push_back(key + " = " + py_repr_str(labels[i]));
        fields.emplace_back(std::move(key), json{{"type", "boolean"}});
    }
    return ChallengeRequest{make_prompt_messages(lesson, lines), make_schema(fields), std::move(labels)};
}

bool lesson_contains_literal_noun(std::string_view lesson, std::string_view noun) {
    std::string low_lesson = unicode_casefold(lesson);
    std::string low_noun = unicode_casefold(noun);
    Utf8View lv(low_lesson);
    size_t pos = 0;
    while (pos + low_noun.size() <= low_lesson.size()) {
        size_t found = low_lesson.find(low_noun, pos);
        if (found == std::string::npos) break;
        size_t ca = lv.byte_to_cp(found);
        size_t cb = lv.byte_to_cp(found + low_noun.size());
        bool left_bad = (ca > 0 && (is_unicode_word_cp(lv.cps[ca - 1]) || lv.cps[ca - 1] == U'-'));
        bool right_bad = (cb < lv.len() && (is_unicode_word_cp(lv.cps[cb]) || lv.cps[cb] == U'-'));
        if (!left_bad && !right_bad) return true;
        pos = found + 1;
    }
    return false;
}

std::vector<std::string> extract_surfaces(std::string_view lesson, const json &examples) {
    std::set<std::string> aliases;
    for (int64_t value : kDemoInputs) {
        std::string key = "surface_" + std::to_string(value);
        if (!examples.contains(key) || !examples[key].is_string())
            throw std::invalid_argument("The example count and its source phrase do not agree");
        std::string surface = collapse_ws(ascii_lower(examples[key].get_ref<const std::string &>()));
        std::string prefix = std::to_string(value) + " ";
        if (surface.rfind(prefix, 0) != 0)
            throw std::invalid_argument("The example count and its source phrase do not agree");
        std::string noun = surface.substr(prefix.size());
        if (!is_valid_surface(noun) || !lesson_contains_literal_noun(lesson, noun))
            throw std::invalid_argument("The teacher's binding lacks a literal unit witness in the lesson");
        aliases.insert(std::move(noun));
    }
    return std::vector<std::string>(aliases.begin(), aliases.end());
}

json observed_source_check(const json &request, const json &demonstration,
                           const std::vector<std::string> &aliases,
                           const json &audit, const Bytes &code) {
    std::string surf1 = collapse_ws(ascii_lower(
        demonstration.at("structured").at("surface_1").get_ref<const std::string &>()));
    if (surf1.rfind("1 ", 0) == 0) surf1.erase(0, 2);
    return check_source_cpp(request.at("lesson").get_ref<const std::string &>(),
                            audit.at("structured"), code, kDomain, surf1, aliases);
}

struct QualifiedResult {
    Bytes code;
    json stats;
    json contract;
    std::string source_id;
};

QualifiedResult qualify_observations(const json &request, const json &demonstration,
                                     const json &challenge,
                                     const std::vector<std::string> &aliases,
                                     const std::vector<std::string> &labels,
                                     const json &audit) {
    std::set<std::string> receipt_ids;
    for (const json *r : {&demonstration, &challenge, &audit}) {
        if (!r->is_object() || !r->contains("id") || !(*r)["id"].is_string())
            throw std::invalid_argument("Three distinct teacher request IDs must establish the source");
        const std::string &id = (*r)["id"].get_ref<const std::string &>();
        if (!has_non_space(id) || !is_unicode_printable_str(id) || utf8_codepoints(id) > 256)
            throw std::invalid_argument("Three distinct teacher request IDs must establish the source");
        receipt_ids.insert(id);
    }
    if (receipt_ids.size() != 3)
        throw std::invalid_argument("Three distinct teacher request IDs must establish the source");

    const json &demo = demonstration.at("structured");
    const json &held = challenge.at("structured");
    if (!demo.contains("port") || !demo["port"].is_string() ||
        !held.contains("port") || !held["port"].is_string()) {
        throw std::invalid_argument("The teacher did not independently bind an available count-valued consumer port");
    }
    const std::string &port = demo["port"].get_ref<const std::string &>();
    if (!request.at("ports").contains(port) ||
        held["port"].get_ref<const std::string &>() != port ||
        port != "quantity") {
        throw std::invalid_argument("The teacher did not independently bind an available count-valued consumer port");
    }

    std::set<std::string> alias_set(aliases.begin(), aliases.end());
    if (alias_set.count("unlisted measures") || alias_set.count("unrelated tokens"))
        throw std::invalid_argument("Changed wording controls did not confirm the same unit boundaries");
    for (size_t i = 0; i < labels.size(); ++i) {
        std::string key = "applies_" + std::to_string(i);
        if (!held.contains(key) || !held[key].is_boolean() ||
            held[key].get<bool>() != (alias_set.count(labels[i]) > 0)) {
            throw std::invalid_argument("Changed wording controls did not confirm the same unit boundaries");
        }
    }

    json given = json::array();
    for (int64_t x : kDemoInputs) {
        given.push_back(json::array({x, demo.at("value_" + std::to_string(x))}));
    }
    json changed = json::array();
    for (int64_t x : kChallengeInputs) {
        changed.push_back(json::array({x, held.at("value_" + std::to_string(x))}));
    }
    auto [code, stats] = synthesize_program_cpp(given, changed, kDomain.first, kDomain.second);
    observed_source_check(request, demonstration, aliases, audit, code);

    std::string concept_name = *std::min_element(
        aliases.begin(), aliases.end(), [](const std::string &a, const std::string &b) {
            if (a.size() != b.size()) return a.size() < b.size();
            return a < b;
        });
    json contract = {
        {"domain", "induced_count"},
        {"operation", concept_name},
        {"policy", "source-grounded-integers-v2"},
        {"input_port", "unit_count"},
        {"output_port", port},
        {"range", json::array({kDomain.first, kDomain.second})},
    };
    std::string source = json_digest(json::array({request, demonstration, challenge, audit}));
    return QualifiedResult{std::move(code), std::move(stats), std::move(contract), std::move(source)};
}

json observe_step(const fs::path &job, const std::string &name,
                  const json &messages, const json &schema,
                  const json &identity, const std::optional<json> &active_identity_override,
                  anpm_induced_teacher_cb teacher_cb, void *ctx, bool existing_only) {
    json expected = {{"messages", messages}, {"schema", schema}};
    fs::path query = job / (name + "-query.json");
    fs::path path = job / (name + ".json");
    std::error_code ec;
    if (existing_only && !(fs::is_regular_file(query, ec) && fs::is_regular_file(path, ec)))
        throw std::invalid_argument("Offline requalification requires the original query and response");
    if (fs::is_regular_file(query, ec)) {
        if (!json_same(read_json_file(query), expected))
            throw std::invalid_argument("A saved teaching query differs from the current attempt");
    } else {
        save_json_atomic(query, expected);
    }
    if (!fs::is_regular_file(path, ec)) {
        check_ram_headroom(10);
        json active_id = active_identity_override.has_value() ? *active_identity_override
                                                              : teacher_configuration_cpp();
        if (!json_same(active_id, identity))
            throw std::invalid_argument("The active teacher differs from the pinned discovery lesson");
        json raw = call_teacher_cpp(messages, &schema, 900, teacher_cb, ctx);
        if (!raw.is_object() || !raw.contains("teacher_identity") ||
            !json_same(raw["teacher_identity"], identity) ||
            !raw.contains("finish_reason") || !raw["finish_reason"].is_string() ||
            (raw["finish_reason"] != "eos" && raw["finish_reason"] != "stop")) {
            throw std::invalid_argument("An incomplete or unpinned teacher response cannot supply evidence");
        }
        json observed = json::object();
        for (const char *k : {"id", "teacher_identity", "answer", "structured", "usage", "elapsed_ms", "finish_reason"}) {
            if (!raw.contains(k))
                throw std::invalid_argument(std::string("Teacher response missing required field: ") + k);
            observed[k] = raw[k];
        }
        save_json_atomic(path, observed);
        check_ram_headroom(10);
    }
    json observed = read_json_file(path);
    if (!observed.is_object() ||
        !observed.contains("teacher_identity") || !json_same(observed["teacher_identity"], identity) ||
        !observed.contains("finish_reason") || !observed["finish_reason"].is_string() ||
        (observed["finish_reason"] != "eos" && observed["finish_reason"] != "stop") ||
        !observed.contains("id") || !observed["id"].is_string() || observed["id"].get_ref<const std::string &>().empty() ||
        !observed.contains("answer") || !observed["answer"].is_string() ||
        !observed.contains("structured")) {
        throw std::invalid_argument("Stored observation differs from its teacher receipt");
    }
    json parsed_ans = json::parse(observed["answer"].get_ref<const std::string &>());
    if (!json_same(parsed_ans, observed["structured"]))
        throw std::invalid_argument("Stored observation differs from its teacher receipt");
    teacher_validate_structured_cpp(observed["structured"], schema);
    return observed;
}

json publish_lesson(const fs::path &store_dir, anpm_store *store,
                    const std::string &key, const json &request,
                    const json &demonstration, const json &challenge,
                    const std::vector<std::string> &aliases,
                    const std::vector<std::string> &labels,
                    const json &audit) {
    auto qual = qualify_observations(request, demonstration, challenge, aliases, labels, audit);
    std::string graph = json_digest(qual.contract);
    std::string code_hex = to_hex(qual.code);
    std::string code_sha = to_hex(sha256_bytes(qual.code.data(), qual.code.size()));
    fs::path root = store_dir / kFolder;

    json meta = {
        {"verification", kTransferVerifier},
        {"contract", qual.contract},
        {"aliases", aliases},
        {"domain", json::array({kDomain.first, kDomain.second})},
        {"source_id", qual.source_id},
        {"code_sha256", code_sha},
        {"input_port", qual.contract.at("input_port")},
        {"output_port", qual.contract.at("output_port")},
        {"lesson_id", key},
    };

    FileLock pub_lock(root / "publish.lock");
    json catalog = read_catalog_records(root);
    std::set<std::string> alias_set(aliases.begin(), aliases.end());
    for (auto it = catalog.begin(); it != catalog.end(); ++it) {
        if (it.key() == graph) continue;
        if (it.value().contains("aliases") && it.value()["aliases"].is_array()) {
            for (const auto &a : it.value()["aliases"]) {
                if (a.is_string() && alias_set.count(a.get_ref<const std::string &>())) {
                    throw std::invalid_argument("Another learned concept already owns one of the proposed surfaces");
                }
            }
        }
    }
    if (catalog.contains(graph) && !json_same(catalog[graph], meta)) {
        throw std::invalid_argument("A different source already owns the concept. Serving state was preserved.");
    }

    store_admit_cpp(
        store, qual.contract, json::array({qual.source_id, code_hex}),
        json{
            {"teacher_request_id", demonstration.at("id")},
            {"teacher_identity", request.at("teacher")},
            {"validation_request_id", challenge.at("id")},
            {"source_audit_request_id", audit.at("id")},
            {"discovery_lesson", key},
            {"source_id", qual.source_id},
            {"verification", kClaim},
        });
    store_flush_cpp(store, qual.contract);

    json trial = {
        {"domain", kClaim},
        {"relation", graph},
        {"source_id", qual.source_id},
        {"teacher_id", demonstration.at("id")},
        {"checks", {{"target", true}, {"control", true}}},
        {"evidence",
         {
             {"observations", json::array({demonstration.at("id"), challenge.at("id"), audit.at("id")})},
             {"source", qual.source_id},
             {"code_sha256", code_sha},
             {"aliases", aliases},
             {"port", meta.at("output_port")},
         }},
    };
    json witness = claims_record_trial_cpp(store_dir, trial);
    if (!witness.value("active", false))
        throw std::invalid_argument("The source did not acquire an active verification claim");

    catalog[graph] = meta;
    save_json_atomic(root / "catalog.json", json{{"version", 1}, {"records", catalog}});

    json calls = json::array();
    for (const json *r : {&demonstration, &challenge, &audit}) {
        calls.push_back(json{
            {"id", r->at("id")},
            {"usage", r->at("usage")},
            {"elapsed_ms", r->at("elapsed_ms")},
        });
    }
    return json{
        {"status", "admitted"},
        {"lesson_id", key},
        {"graph_id", graph},
        {"source_id", qual.source_id},
        {"aliases", aliases},
        {"input_port", meta.at("input_port")},
        {"output_port", meta.at("output_port")},
        {"domain", json::array({kDomain.first, kDomain.second})},
        {"program", describe_program_cpp(qual.code)},
        {"code_bytes", qual.code.size()},
        {"search", std::move(qual.stats)},
        {"source_check", observed_source_check(request, demonstration, aliases, audit, qual.code)},
        {"evidence_id", witness.at("evidence_id")},
        {"teacher_identity", request.at("teacher")},
        {"calls", std::move(calls)},
    };
}

/* ---------- moc_induced_transfer.py helpers ---------- */

void require_exact_keys(const json &value, const std::vector<std::string> &names) {
    if (!value.is_object() || value.size() != names.size())
        throw std::invalid_argument("Unexpected fields in induced transfer evidence");
    for (const auto &k : names) {
        if (!value.contains(k))
            throw std::invalid_argument("Unexpected fields in induced transfer evidence");
    }
}

void check_bounded_packet(const json &packet) {
    int64_t budget = static_cast<int64_t>(kMaxPacketBytes);
    size_t nodes = 0;
    auto visit = [&](auto &&self, const json &v, size_t depth) -> void {
        ++nodes;
        if (depth > 16 || nodes > 4096)
            throw std::invalid_argument("Induced transfer evidence is too deeply nested or large");
        if (v.is_string()) {
            budget -= static_cast<int64_t>(utf8_codepoints(v.get_ref<const std::string &>()) + 2);
        } else if (v.is_array()) {
            if (v.size() > 1024)
                throw std::invalid_argument("Induced transfer evidence contains an oversized collection");
            for (const auto &el : v) self(self, el, depth + 1);
        } else if (v.is_object()) {
            if (v.size() > 1024)
                throw std::invalid_argument("Induced transfer evidence contains an oversized collection");
            for (auto it = v.begin(); it != v.end(); ++it) {
                ++nodes;
                if (depth + 1 > 16 || nodes > 4096)
                    throw std::invalid_argument("Induced transfer evidence is too deeply nested or large");
                budget -= static_cast<int64_t>(utf8_codepoints(it.key()) + 2);
                if (budget < 0)
                    throw std::invalid_argument("Invalid induced evidence checksum, version or size");
                self(self, it.value(), depth + 1);
            }
        } else if (v.is_number_float()) {
            if (!std::isfinite(v.get<double>()))
                throw std::invalid_argument("Invalid transfer evidence type");
        } else if (!v.is_null() && !v.is_boolean() && !v.is_number_integer() && !v.is_number_unsigned()) {
            throw std::invalid_argument("Invalid transfer evidence type");
        }
        if (budget < 0)
            throw std::invalid_argument("Invalid induced evidence checksum, version or size");
    };
    visit(visit, packet, 0);
}

fs::path checked_transfer_job(const fs::path &store_dir, std::string_view key) {
    fs::path parent = store_dir / kFolder;
    fs::path job = job_path(parent, key);
    std::error_code ec;
    fs::path resolved = fs::weakly_canonical(job, ec);
    if (ec || resolved != job ||
        fs::is_symlink(job, ec) ||
        fs::is_symlink(job / "job.lock", ec) ||
        fs::is_symlink(parent / "import.lock", ec)) {
        throw std::invalid_argument("Linked discovery job or lock directory");
    }
    return job;
}

bool valid_transfer_text(const json &v, size_t limit) {
    if (!v.is_string()) return false;
    const std::string &s = v.get_ref<const std::string &>();
    size_t n = utf8_codepoints(s);
    return n > 0 && n <= limit && is_unicode_printable_str(s) && has_non_space(s);
}

json read_bounded_strict_json(const fs::path &p) {
    std::error_code ec;
    auto st = fs::symlink_status(p, ec);
    if (ec || !fs::is_regular_file(st) || fs::is_symlink(st))
        throw std::invalid_argument("Missing, linked or oversized local evidence");
    auto sz = fs::file_size(p, ec);
    if (ec || sz > kMaxPacketBytes)
        throw std::invalid_argument("Missing, linked or oversized local evidence");
    std::ifstream in(p, std::ios::binary);
    if (!in) throw std::invalid_argument("Missing, linked or oversized local evidence");
    std::string raw(sz + 1, '\0');
    in.read(raw.data(), static_cast<std::streamsize>(sz + 1));
    size_t got = static_cast<size_t>(in.gcount());
    if (got > kMaxPacketBytes)
        throw std::invalid_argument("Oversized local evidence");
    raw.resize(got);
    return strict_json_parse(raw);
}

void validate_transfer_identity(const json &v) {
    if (!v.is_object() || !v.contains("model") || !v.contains("adapter"))
        throw std::invalid_argument("Invalid donor-reported teacher identity");
    for (auto it = v.begin(); it != v.end(); ++it) {
        if (it.key() != "model" && it.key() != "adapter" &&
            it.key() != "endpoint_sha256" && it.key() != "revision") {
            throw std::invalid_argument("Invalid donor-reported teacher identity");
        }
    }
    if (!valid_transfer_text(v["model"], 256) || !valid_transfer_text(v["adapter"], 256))
        throw std::invalid_argument("Invalid donor-reported teacher identity");
    if (v.contains("revision") && !v["revision"].is_null() && !valid_transfer_text(v["revision"], 256))
        throw std::invalid_argument("Invalid donor-reported teacher identity");
    if (v.contains("endpoint_sha256") && !v["endpoint_sha256"].is_null()) {
        if (!v["endpoint_sha256"].is_string() ||
            !is_hex64(v["endpoint_sha256"].get_ref<const std::string &>())) {
            throw std::invalid_argument("Only a digest of the teaching endpoint may travel in a receipt");
        }
    }
}

void validate_transfer_observation(const json &v, const json &identity, const json &schema) {
    require_exact_keys(v, {"id", "teacher_identity", "answer", "structured", "usage", "elapsed_ms", "finish_reason"});
    if (!valid_transfer_text(v["id"], 256) ||
        !json_same(v["teacher_identity"], identity) ||
        !v["finish_reason"].is_string() ||
        (v["finish_reason"] != "stop" && v["finish_reason"] != "eos") ||
        !v["answer"].is_string()) {
        throw std::invalid_argument("Incomplete or inconsistent teacher observation");
    }
    const std::string &ans = v["answer"].get_ref<const std::string &>();
    size_t ans_len = utf8_codepoints(ans);
    if (ans_len == 0 || ans_len > 16384 || !json_same(strict_json_parse(ans), v["structured"]))
        throw std::invalid_argument("Incomplete or inconsistent teacher observation");

    teacher_validate_structured_cpp(v["structured"], schema);

    const json &el = v["elapsed_ms"];
    if (el.is_boolean() || !el.is_number())
        throw std::invalid_argument("Invalid observation duration");
    double elapsed = el.get<double>();
    if (!std::isfinite(elapsed) || elapsed < 0.0 || elapsed > 86400000.0)
        throw std::invalid_argument("Invalid observation duration");

    const json &usage = v["usage"];
    require_exact_keys(usage, {"kind", "input", "output", "total"});
    if (!usage["kind"].is_string())
        throw std::invalid_argument("Observed usage kind and counts disagree");
    const std::string &kind = usage["kind"].get_ref<const std::string &>();

    std::array<std::optional<int64_t>, 3> fields;
    const char *fnames[3] = {"input", "output", "total"};
    bool all_null = true;
    bool any_null = false;
    for (int i = 0; i < 3; ++i) {
        const json &fv = usage[fnames[i]];
        if (fv.is_null()) {
            any_null = true;
        } else {
            all_null = false;
            int64_t n = 0;
            if (!is_strict_int64(fv, n) || n < 0 || n > kProgramLimit)
                throw std::invalid_argument("Invalid observed teacher usage counts");
            fields[i] = n;
        }
    }
    const std::string &adapter = identity.at("adapter").get_ref<const std::string &>();
    bool kind_ok = false;
    if (adapter == "native") kind_ok = (kind == "native_positions");
    else if (adapter == "http") kind_ok = (kind == "provider_tokens" || kind == "unavailable");
    else kind_ok = (kind == "adapter_reported");

    if (!kind_ok ||
        ((kind == "unavailable") != all_null) ||
        (adapter != "http" && (any_null || *fields[0] == 0)) ||
        (!any_null && (*fields[0] + *fields[1] != *fields[2]))) {
        throw std::invalid_argument("Observed usage kind and counts disagree");
    }
}

json build_packet(const json &files, const json &proof) {
    json body = {
        {"format", kTransferFormat},
        {"verifier", kTransferVerifier},
        {"attestation", kTransferAttestation},
        {"observations", files},
        {"proof", proof},
    };
    json packet = body;
    packet["sha256"] = json_digest(body);
    if (canonical_json(packet).size() > kMaxPacketBytes)
        throw std::invalid_argument("Induced evidence exceeds the packet byte limit");
    return packet;
}

std::pair<json, json> build_proof_and_witness(const json &request, const Bytes &code,
                                              const json &contract, const std::string &source,
                                              const json &demo, const json &challenge,
                                              const json &audit,
                                              const std::vector<std::string> &aliases) {
    std::string graph = json_digest(contract);
    std::string code_hash = to_hex(sha256_bytes(code.data(), code.size()));
    json checks = {{"target", true}, {"control", true}};
    json evidence = {
        {"observations", json::array({demo.at("id"), challenge.at("id"), audit.at("id")})},
        {"source", source},
        {"code_sha256", code_hash},
        {"aliases", aliases},
        {"port", contract.at("output_port")},
    };
    json witness = {
        {"domain", kClaim},
        {"relation", graph},
        {"source_id", source},
        {"teacher_id", demo.at("id")},
        {"checks", checks},
        {"challenge", nullptr},
        {"evidence", evidence},
    };
    json proof = {
        {"lesson_id", request.at("lesson_id")},
        {"contract", contract},
        {"graph_id", graph},
        {"source_id", source},
        {"code_sha256", code_hash},
        {"evidence_id", json_digest(witness)},
        {"checks", checks},
    };
    return {std::move(proof), std::move(witness)};
}

struct VerifiedPacket {
    Bytes code;
    json stats;
    std::vector<std::string> aliases;
    std::vector<std::string> labels;
    json witness;
};

VerifiedPacket verify_packet(const fs::path &store_dir, anpm_store *store, const json &packet) {
    check_bounded_packet(packet);
    require_exact_keys(packet, {"format", "verifier", "attestation", "observations", "proof", "sha256"});
    json body = packet;
    body.erase("sha256");
    if (packet["format"] != kTransferFormat ||
        packet["verifier"] != kTransferVerifier ||
        packet["attestation"] != kTransferAttestation ||
        canonical_json(packet).size() > kMaxPacketBytes ||
        !packet["sha256"].is_string() ||
        json_digest(body) != packet["sha256"].get_ref<const std::string &>()) {
        throw std::invalid_argument("Invalid induced evidence checksum, version or size");
    }
    const json &files = packet["observations"];
    require_exact_keys(files, std::vector<std::string>(kTransferFiles.begin(), kTransferFiles.end()));
    const json &request = files["request"];
    require_exact_keys(request, {"protocol", "lesson_id", "lesson", "teacher", "ports", "domain"});
    if (!request["lesson_id"].is_string())
        throw std::invalid_argument("Invalid discovery lesson ID");
    (void)job_path(store_dir / kFolder, request["lesson_id"].get_ref<const std::string &>());
    if (request["protocol"] != "anpm.example-induction.v2" ||
        !request["lesson"].is_string() ||
        !json_same(request["domain"], json::array({kDomain.first, kDomain.second}))) {
        throw std::invalid_argument("Invalid source lesson or input domain");
    }
    size_t trimmed_len = utf8_codepoints(trim_ws(request["lesson"].get_ref<const std::string &>()));
    if (trimmed_len < 1 || trimmed_len > 4000)
        throw std::invalid_argument("Invalid source lesson or input domain");
    validate_transfer_identity(request["teacher"]);

    OrderedPorts available = interface_ports(store_dir, store);
    json avail_obj = ports_to_json_obj(available);
    const json &ports = request["ports"];
    if (!ports.is_object() || !ports.contains("quantity"))
        throw std::invalid_argument("The destination lacks a matching verified consumer interface");
    for (auto it = ports.begin(); it != ports.end(); ++it) {
        if (!avail_obj.contains(it.key()) || avail_obj[it.key()] != it.value())
            throw std::invalid_argument("The destination lacks a matching verified consumer interface");
    }
    OrderedPorts ordered;
    for (const auto &[k, v] : available) {
        if (ports.contains(k)) ordered.emplace_back(k, v);
    }

    const std::string &lesson = request["lesson"].get_ref<const std::string &>();
    const json &demo = files["demonstrations"];
    const json &held = files["challenges"];
    const json &audit = files["source-audit"];

    auto [demo_msgs, demo_schema] = example_request(lesson, ordered);
    if (!json_same(files["demonstrations-query"], json{{"messages", demo_msgs}, {"schema", demo_schema}}))
        throw std::invalid_argument("Demonstration query differs from the locally reconstructed query");
    validate_transfer_observation(demo, request["teacher"], demo_schema);

    auto aliases = extract_surfaces(lesson, demo["structured"]);
    auto ch_req = challenge_request(lesson, ordered, aliases);
    if (!json_same(files["challenges-query"], json{{"messages", ch_req.messages}, {"schema", ch_req.schema}}))
        throw std::invalid_argument("Challenge query differs from the locally reconstructed query");
    validate_transfer_observation(held, request["teacher"], ch_req.schema);

    auto [aud_msgs, aud_schema] = audit_request_cpp(lesson);
    if (!json_same(files["source-audit-query"], json{{"messages", aud_msgs}, {"schema", aud_schema}}))
        throw std::invalid_argument("Source audit query differs from the locally reconstructed query");
    validate_transfer_observation(audit, request["teacher"], aud_schema);

    std::set<std::string> ids = {
        demo["id"].get<std::string>(),
        held["id"].get<std::string>(),
        audit["id"].get<std::string>(),
    };
    if (ids.size() != 3)
        throw std::invalid_argument("Independent observations must have distinct teacher request IDs");

    auto qual = qualify_observations(request, demo, held, aliases, ch_req.labels, audit);
    auto [proof, witness] = build_proof_and_witness(
        request, qual.code, qual.contract, qual.source_id, demo, held, audit, aliases);
    if (!json_same(packet["proof"], proof))
        throw std::invalid_argument("Replayed graph, source, checks or evidence witness differs from the packet");

    return VerifiedPacket{
        std::move(qual.code),
        std::move(qual.stats),
        std::move(aliases),
        std::move(ch_req.labels),
        std::move(witness),
    };
}

void verify_installed(const fs::path &store_dir, anpm_store *store,
                      const json &packet, const VerifiedPacket &verified, const json &result) {
    const json &proof = packet.at("proof");
    std::string graph = proof.at("graph_id").get<std::string>();
    std::string source = proof.at("source_id").get<std::string>();
    const json &contract = proof.at("contract");
    const json &files = packet.at("observations");
    std::string key = files.at("request").at("lesson_id").get<std::string>();
    const json &identity = files.at("request").at("teacher");

    json status = claims_status_cpp(store_dir, kClaim, graph, source);
    auto [_, folder] = claims_where_cpp(store_dir, kClaim, graph);
    auto record = store_lookup_cpp(store, contract);

    json expected_meta = {
        {"verification", kTransferVerifier},
        {"contract", contract},
        {"aliases", verified.aliases},
        {"domain", json::array({kDomain.first, kDomain.second})},
        {"source_id", source},
        {"code_sha256", proof.at("code_sha256")},
        {"input_port", contract.at("input_port")},
        {"output_port", contract.at("output_port")},
        {"lesson_id", key},
    };
    const json &obs0 = files.at("demonstrations");
    const json &obs1 = files.at("challenges");
    const json &obs2 = files.at("source-audit");
    json source_check = observed_source_check(files.at("request"), obs0, verified.aliases, obs2, verified.code);
    json calls = json::array();
    for (const json *r : {&obs0, &obs1, &obs2}) {
        calls.push_back(json{
            {"id", r->at("id")},
            {"usage", r->at("usage")},
            {"elapsed_ms", r->at("elapsed_ms")},
        });
    }
    json expected_result = {
        {"status", "admitted"},
        {"lesson_id", key},
        {"graph_id", graph},
        {"source_id", source},
        {"aliases", verified.aliases},
        {"input_port", contract.at("input_port")},
        {"output_port", contract.at("output_port")},
        {"domain", json::array({kDomain.first, kDomain.second})},
        {"program", describe_program_cpp(verified.code)},
        {"code_bytes", verified.code.size()},
        {"search", verified.stats},
        {"source_check", std::move(source_check)},
        {"evidence_id", proof.at("evidence_id")},
        {"teacher_identity", identity},
        {"calls", std::move(calls)},
    };
    json catalog = read_catalog_records(store_dir / kFolder);
    json cat_entry = catalog.contains(graph) ? catalog[graph] : json(nullptr);
    std::string ev_id = proof.at("evidence_id").get<std::string>();
    json disk_witness = read_bounded_strict_json(folder / (ev_id + ".json"));

    if (!json_same(result, expected_result) ||
        !status.value("active", false) ||
        status.value("evidence_id", "") != ev_id ||
        !json_same(cat_entry, expected_meta) ||
        !record.has_value() ||
        !json_same((*record)["program"], json::array({source, to_hex(verified.code)})) ||
        !json_same(disk_witness, verified.witness)) {
        throw std::invalid_argument("The installed result, graph, catalog or verification claim differs from its source");
    }

    json provenance = {
        {"teacher_request_id", obs0.at("id")},
        {"teacher_identity", identity},
        {"validation_request_id", obs1.at("id")},
        {"source_audit_request_id", obs2.at("id")},
        {"discovery_lesson", key},
        {"source_id", source},
        {"verification", kClaim},
    };
    if (!json_same((*record)["provenance"], provenance))
        throw std::invalid_argument("Graph provenance differs from its observed source");
}

void check_import_collisions(const fs::path &store_dir, anpm_store *store,
                             const json &packet, const std::vector<std::string> &aliases) {
    const json &proof = packet.at("proof");
    const json &files = packet.at("observations");
    const json &teacher = files.at("request").at("teacher");
    std::set<std::string> ids = {
        files.at("demonstrations").at("id").get<std::string>(),
        files.at("challenges").at("id").get<std::string>(),
        files.at("source-audit").at("id").get<std::string>(),
    };
    std::set<std::string> alias_set(aliases.begin(), aliases.end());

    json catalog = read_catalog_records(store_dir / kFolder);
    for (auto it = catalog.begin(); it != catalog.end(); ++it) {
        const std::string &graph = it.key();
        const json &row = it.value();
        if (graph == proof.at("graph_id").get_ref<const std::string &>()) {
            if (row.at("source_id") != proof.at("source_id") ||
                row.at("lesson_id") != proof.at("lesson_id")) {
                throw std::invalid_argument("An existing concept has different recorded evidence");
            }
            continue;
        }
        if (row.contains("aliases") && row["aliases"].is_array()) {
            for (const auto &a : row["aliases"]) {
                if (a.is_string() && alias_set.count(a.get_ref<const std::string &>()))
                    throw std::invalid_argument("Another learned concept owns this surface");
            }
        }
        auto other = store_lookup_cpp(store, row.at("contract"));
        if (other.has_value() && other->contains("provenance") && (*other)["provenance"].is_object()) {
            const json &p = (*other)["provenance"];
            if (p.contains("teacher_identity") && json_same(p["teacher_identity"], teacher)) {
                for (const char *rk : {"teacher_request_id", "validation_request_id", "source_audit_request_id"}) {
                    if (p.contains(rk) && p[rk].is_string() &&
                        ids.count(p[rk].get_ref<const std::string &>())) {
                        throw std::invalid_argument("This teacher observation ID was already used for another lesson");
                    }
                }
            }
        }
    }

    json status = claims_status_cpp(store_dir, kClaim,
                                    proof.at("graph_id").get<std::string>(),
                                    proof.at("source_id").get<std::string>());
    if (status.contains("evidence_id") && status["evidence_id"].is_string() &&
        !status["evidence_id"].get_ref<const std::string &>().empty() &&
        status["evidence_id"] != proof.at("evidence_id")) {
        throw std::invalid_argument("An existing claim has different evidence");
    }
}

json install_packet_locked(const fs::path &store_dir, anpm_store *store,
                           const fs::path &job, const json &packet) {
    auto verified = verify_packet(store_dir, store, packet);
    const json &files = packet.at("observations");
    if (job.filename().string() != files.at("request").at("lesson_id").get_ref<const std::string &>())
        throw std::invalid_argument("A staged packet names another lesson");

    std::set<std::string> existing;
    std::error_code ec;
    for (const char *name : kTransferFiles) {
        fs::path p = job / (std::string(name) + ".json");
        if (fs::exists(p, ec)) {
            if (!json_same(read_bounded_strict_json(p), files.at(name)))
                throw std::invalid_argument("An existing job contains different observations");
            existing.insert(name);
        }
    }

    fs::path journal = job / "import-pending.json";
    if (fs::exists(journal, ec) && !json_same(read_bounded_strict_json(journal), packet))
        throw std::invalid_argument("A different import is already staged");

    fs::path marker = job / "imported-evidence.json";
    json attribution = {
        {"format", kTransferFormat},
        {"verifier", kTransferVerifier},
        {"sha256", packet.at("sha256")},
        {"teacher_identity_attestation", kTransferAttestation},
        {"destination_teacher_calls", 0},
    };
    if (fs::exists(marker, ec) && !json_same(read_bounded_strict_json(marker), attribution))
        throw std::invalid_argument("A different transfer was previously recorded for this lesson");

    fs::path result_file = job / "result.json";
    json result;
    if (fs::exists(result_file, ec)) {
        if (existing.size() != kTransferFiles.size())
            throw std::invalid_argument("An existing result is missing source evidence");
        result = read_bounded_strict_json(result_file);
        verify_installed(store_dir, store, packet, verified, result);
    } else {
        check_import_collisions(store_dir, store, packet, verified.aliases);
        check_ram_headroom(10);
        if (!fs::exists(journal, ec)) save_json_atomic(journal, packet);
        for (const char *name : kTransferFiles) {
            if (!existing.count(name))
                save_json_atomic(job / (std::string(name) + ".json"), files.at(name));
        }
        check_ram_headroom(10);
        result = publish_lesson(store_dir, store, job.filename().string(),
                                files.at("request"), files.at("demonstrations"),
                                files.at("challenges"), verified.aliases, verified.labels,
                                files.at("source-audit"));
        verify_installed(store_dir, store, packet, verified, result);
        save_json_atomic(result_file, result);
    }

    if (fs::exists(journal, ec)) {
        if (!fs::exists(marker, ec)) save_json_atomic(marker, attribution);
        if (::unlink(journal.c_str()) != 0 && errno != ENOENT)
            throw OsError(errno, "Failed to unlink import-pending.json");
        fsync_dir(job);
    }
    return result;
}

json recover_import_locked(const fs::path &store_dir, anpm_store *store,
                           const fs::path &job, std::string_view expected_lesson) {
    FileLock imp_lock(store_dir / kFolder / "import.lock");
    check_ram_headroom(10);
    json packet = read_bounded_strict_json(job / "import-pending.json");
    if (!packet.is_object() || !packet.contains("observations") ||
        !packet["observations"].is_object() || !packet["observations"].contains("request") ||
        !packet["observations"]["request"].is_object() ||
        packet["observations"]["request"].value("lesson", "") != expected_lesson) {
        throw std::invalid_argument("A different original lesson is staged under this ID");
    }
    return install_packet_locked(store_dir, store, job, packet);
}

} // namespace

/* ---------- Public C++ internal entry points ---------- */

std::vector<ActiveInducedRecord> active_records_cpp(const fs::path &store_dir) {
    std::vector<ActiveInducedRecord> records;
    json catalog = read_catalog_records(store_dir / kFolder);
    if (catalog.empty()) return records;

    StoreGuard store(store_dir, 0);
    for (auto it = catalog.begin(); it != catalog.end(); ++it) {
        const std::string &graph_id = it.key();
        const json &meta = it.value();
        if (!meta.is_object() || meta.value("verification", "") != kTransferVerifier) continue;
        if (!meta.contains("source_id") || !meta["source_id"].is_string() ||
            !meta.contains("code_sha256") || !meta["code_sha256"].is_string()) {
            continue;
        }
        auto binary = store_lookup_execution_id_cpp(store.handle, graph_id);
        if (!binary.has_value()) continue;
        std::string source_id = meta["source_id"].get<std::string>();
        json cstat = claims_status_cpp(store_dir, kClaim, graph_id, source_id);
        if (!cstat.value("active", false)) continue;
        if (!binary->contains("program") || !(*binary)["program"].is_array() ||
            (*binary)["program"].size() != 2 ||
            !(*binary)["program"][0].is_string() || !(*binary)["program"][1].is_string()) {
            continue;
        }
        std::string src = (*binary)["program"][0].get<std::string>();
        std::string code_hex = (*binary)["program"][1].get<std::string>();
        Bytes prog;
        if (src != source_id || !from_hex(code_hex, prog)) continue;
        if (to_hex(sha256_bytes(prog.data(), prog.size())) != meta["code_sha256"].get_ref<const std::string &>())
            continue;
        records.push_back(ActiveInducedRecord{meta, graph_id, std::move(prog)});
    }
    return records;
}

json discovery_status_cpp(const fs::path &store_dir, std::string_view lesson_id) {
    fs::path job = job_path(store_dir / kFolder, lesson_id);
    std::error_code ec;
    if (fs::is_regular_file(job / "result.json", ec))
        return read_json_file(job / "result.json");
    bool pending = fs::is_regular_file(job / "request.json", ec);
    return json{
        {"lesson_id", std::string(lesson_id)},
        {"status", pending ? "pending" : "unknown"},
    };
}

json discover_cpp(const fs::path &store_dir, std::string_view lesson_id,
                  std::string_view lesson,
                  const std::optional<json> &active_identity_override,
                  anpm_induced_teacher_cb teacher_cb, void *ctx) {
    size_t trimmed_len = utf8_codepoints(trim_ws(lesson));
    if (trimmed_len < 1 || trimmed_len > 4000)
        throw std::invalid_argument("Discovery requires a short nonempty lesson");

    StoreGuard store(store_dir, 0);
    fs::path job = job_path(store_dir / kFolder, lesson_id);
    FileLock jlock(job / "job.lock");

    std::error_code ec;
    if (fs::is_regular_file(job / "import-pending.json", ec))
        return recover_import_locked(store_dir, store.handle, job, lesson);

    fs::path req_file = job / "request.json";
    json request;
    bool replay_only = false;
    if (fs::is_regular_file(req_file, ec)) {
        request = read_json_file(req_file);
        if (request.value("protocol", "") != "anpm.example-induction.v2")
            throw std::invalid_argument("Historical discovery requires fresh source-grounded qualification");
        if (request.value("lesson", "") != lesson)
            throw std::invalid_argument("This lesson ID already names a different lesson");
        fs::path res_file = job / "result.json";
        if (fs::is_regular_file(res_file, ec)) {
            json previous = read_json_file(res_file);
            replay_only = (previous.value("status", "") == "withheld" &&
                           previous.value("reason", "") == kPrevCountReason &&
                           previous.value("source_verifier", "") != kCountRoleCheck);
            if (!replay_only) return previous;
            fs::path prior_file = job / "before-count-roles-v1.json";
            if (!fs::exists(prior_file, ec)) save_json_atomic(prior_file, previous);
        }
    } else {
        json active_id = active_identity_override.has_value() ? *active_identity_override
                                                              : teacher_configuration_cpp();
        OrderedPorts ports = interface_ports(store_dir, store.handle);
        request = json{
            {"protocol", "anpm.example-induction.v2"},
            {"lesson_id", std::string(lesson_id)},
            {"lesson", std::string(lesson)},
            {"teacher", std::move(active_id)},
            {"ports", ports_to_json_obj(ports)},
            {"domain", json::array({kDomain.first, kDomain.second})},
        };
        save_json_atomic(req_file, request);
    }

    check_ram_headroom(10);
    json result;
    if (!request.contains("ports") || !request["ports"].is_object() ||
        !request["ports"].contains("quantity")) {
        result = json{
            {"status", "withheld"},
            {"lesson_id", std::string(lesson_id)},
            {"reason", "No admitted consumer with a count input"},
        };
    } else {
        try {
            // Reconstruct ordered ports in canonical interface order matching request["ports"]
            OrderedPorts ordered;
            const std::array<const char *, 4> kPortOrder = {"price", "quantity", "subtotal", "rate"};
            for (const char *pk : kPortOrder) {
                if (request["ports"].contains(pk))
                    ordered.emplace_back(pk, request["ports"][pk]);
            }
            for (auto it = request["ports"].begin(); it != request["ports"].end(); ++it) {
                bool found = false;
                for (const auto &[ok, _] : ordered) {
                    if (ok == it.key()) { found = true; break; }
                }
                if (!found) ordered.emplace_back(it.key(), it.value());
            }

            auto [demo_msgs, demo_schema] = example_request(lesson, ordered);
            json demonstration = observe_step(job, "demonstrations", demo_msgs, demo_schema,
                                              request.at("teacher"), active_identity_override,
                                              teacher_cb, ctx, replay_only);
            auto aliases = extract_surfaces(lesson, demonstration.at("structured"));
            auto ch_req = challenge_request(lesson, ordered, aliases);
            json challenge = observe_step(job, "challenges", ch_req.messages, ch_req.schema,
                                          request.at("teacher"), active_identity_override,
                                          teacher_cb, ctx, replay_only);
            auto [aud_msgs, aud_schema] = audit_request_cpp(lesson);
            json audit = observe_step(job, "source-audit", aud_msgs, aud_schema,
                                      request.at("teacher"), active_identity_override,
                                      teacher_cb, ctx, replay_only);
            result = publish_lesson(store_dir, store.handle, std::string(lesson_id),
                                    request, demonstration, challenge, aliases, ch_req.labels, audit);
        } catch (const InductionError &ie) {
            result = json{
                {"status", "withheld"},
                {"lesson_id", std::string(lesson_id)},
                {"reason", ie.what()},
                {"search", ie.stats},
            };
        } catch (const std::invalid_argument &e) {
            result = json{
                {"status", "withheld"},
                {"lesson_id", std::string(lesson_id)},
                {"reason", e.what()},
                {"search", json::object()},
            };
        }
    }

    if (result.value("status", "") == "withheld" &&
        (replay_only || result.value("reason", "") == kPrevCountReason)) {
        result["source_verifier"] = kCountRoleCheck;
    }
    save_json_atomic(job / "result.json", result);
    return result;
}

json export_evidence_cpp(const fs::path &store_dir, std::string_view lesson_id) {
    StoreGuard store(store_dir, 0);
    fs::path root = store_dir / kFolder;
    fs::path job = checked_transfer_job(store_dir, lesson_id);
    std::error_code ec;
    if (!fs::is_regular_file(job / "result.json", ec))
        throw std::invalid_argument("Only an admitted example lesson can be transferred");

    FileLock jlock(job / "job.lock");
    FileLock plock(root / "publish.lock");

    json result = read_bounded_strict_json(job / "result.json");
    if (!result.is_object() || result.value("status", "") != "admitted")
        throw std::invalid_argument("Only an admitted example lesson can be transferred");

    json files = json::object();
    for (const char *name : kTransferFiles) {
        files[name] = read_bounded_strict_json(job / (std::string(name) + ".json"));
    }
    json catalog = read_catalog_records(root);
    std::string graph_id = result.at("graph_id").get<std::string>();
    if (!catalog.contains(graph_id))
        throw std::invalid_argument("Missing published lesson");
    const json &meta = catalog[graph_id];
    json proof = {
        {"lesson_id", result.at("lesson_id")},
        {"graph_id", result.at("graph_id")},
        {"source_id", result.at("source_id")},
        {"evidence_id", result.at("evidence_id")},
        {"contract", meta.at("contract")},
        {"code_sha256", meta.at("code_sha256")},
        {"checks", {{"target", true}, {"control", true}}},
    };
    json packet = build_packet(files, proof);
    auto verified = verify_packet(store_dir, store.handle, packet);
    verify_installed(store_dir, store.handle, packet, verified, result);
    return packet;
}

json import_evidence_cpp(const fs::path &store_dir, std::string_view evidence_json) {
    StoreGuard store(store_dir, 0);
    json packet = strict_json_parse(evidence_json);
    if (!packet.is_object() || !packet.contains("observations") || !packet["observations"].is_object())
        throw std::invalid_argument("Expected a versioned induced evidence packet");
    const json &obs = packet["observations"];
    if (!obs.contains("request") || !obs["request"].is_object())
        throw std::invalid_argument("Missing source lesson");
    const json &request = obs["request"];
    if (!request.contains("lesson_id") || !request["lesson_id"].is_string())
        throw std::invalid_argument("Invalid discovery lesson ID");

    fs::path root = store_dir / kFolder;
    fs::path job = checked_transfer_job(store_dir, request["lesson_id"].get_ref<const std::string &>());
    check_ram_headroom(10);
    FileLock jlock(job / "job.lock");
    FileLock ilock(root / "import.lock");
    return install_packet_locked(store_dir, store.handle, job, packet);
}

} // namespace anpm::induced_detail

/* ============================================================================
 * C ABI exports for Induced Teaching & Transfer
 * ============================================================================ */

extern "C" {

using namespace anpm::induced_detail;

int anpm_induced_active_records(const char *store_path, char **json_out) {
    clear_error();
    try {
        if (!store_path || !json_out) throw std::invalid_argument("Null argument");
        auto recs = active_records_cpp(expand_and_resolve(store_path));
        json arr = json::array();
        for (const auto &r : recs) {
            json row = r.meta;
            row["id"] = r.id;
            row["program"] = to_hex(r.program);
            arr.push_back(std::move(row));
        }
        *json_out = dup_string(arr.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_induced_discovery_status(const char *store_path, const char *lesson_id,
                                  char **json_out) {
    clear_error();
    try {
        if (!store_path || !lesson_id || !json_out) throw std::invalid_argument("Null argument");
        json out = discovery_status_cpp(expand_and_resolve(store_path), lesson_id);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_induced_discover(const char *store_path, const char *lesson_id,
                          const char *lesson_json,
                          anpm_induced_teacher_cb teacher_cb, void *ctx,
                          char **json_out) {
    clear_error();
    try {
        if (!store_path || !lesson_id || !lesson_json || !json_out)
            throw std::invalid_argument("Null argument");
        std::string lesson;
        std::optional<json> active_id_override;
        std::string_view raw(lesson_json);
        std::string trimmed = trim_ws(raw);
        if (!trimmed.empty() && (trimmed[0] == '{' || trimmed[0] == '"' || trimmed[0] == '[' ||
                                 trimmed == "null" || trimmed == "true" || trimmed == "false")) {
            json j = json::parse(raw);
            if (j.is_string()) {
                lesson = j.get<std::string>();
            } else if (j.is_object()) {
                if (!j.contains("lesson") || !j["lesson"].is_string())
                    throw std::invalid_argument("Discovery requires a short nonempty lesson");
                lesson = j["lesson"].get<std::string>();
                if (j.contains("teacher_identity") && !j["teacher_identity"].is_null()) {
                    if (!j["teacher_identity"].is_object())
                        throw std::invalid_argument("teacher_identity must be a JSON object");
                    active_id_override = j["teacher_identity"];
                }
            } else {
                throw std::invalid_argument("Discovery requires a short nonempty lesson");
            }
        } else {
            lesson = std::string(raw);
        }
        json out = discover_cpp(expand_and_resolve(store_path), lesson_id, lesson,
                                active_id_override, teacher_cb, ctx);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_induced_export_evidence(const char *store_path, const char *lesson_id,
                                 char **json_out) {
    clear_error();
    try {
        if (!store_path || !lesson_id || !json_out) throw std::invalid_argument("Null argument");
        json out = export_evidence_cpp(expand_and_resolve(store_path), lesson_id);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_induced_import_evidence(const char *store_path, const char *evidence_json,
                                 char **json_out) {
    clear_error();
    try {
        if (!store_path || !evidence_json || !json_out) throw std::invalid_argument("Null argument");
        json out = import_evidence_cpp(expand_and_resolve(store_path), evidence_json);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
