#include "semantic_teaching.hpp"
#include "anpm/graph_codec.h"
#include "anpm/links.h"
#include "anpm/race.h"
#include "anpm/race_store.h"
#include "anpm/store.h"

#include <algorithm>
#include <memory>

namespace anpm::workers_detail {
namespace {
using Buffer = std::unique_ptr<char, decltype(&anpm_store_free)>;
using Reader = std::unique_ptr<anpm_race_store, decltype(&anpm_race_store_close)>;

std::string identity(const json &value) {
    char digest[65]{};
    if (anpm_contract_id(value.dump().c_str(), digest) != 1)
        throw std::runtime_error("Cannot hash lesson identity");
    return digest;
}

json provenance_for(const fs::path &store, const std::string &id) {
    if (!is_hex64(id))
        throw std::invalid_argument("Invalid language contract ID");
    char *raw = nullptr;
    auto path = store / (id + ".apm");
    int rc = anpm_store_checkpoint_read(path.c_str(), id.c_str(), &raw);
    Buffer checkpoint(raw, anpm_store_free);
    if (rc != 1 || !checkpoint)
        throw std::runtime_error("Missing language checkpoint");
    auto row = json::parse(checkpoint.get());
    Bytes encoded;
    if (!from_hex(row.at("provenance_hex").get<std::string>(), encoded))
        throw std::runtime_error("Bad language evidence encoding");
    raw = nullptr;
    rc = anpm_store_evidence_unpack(encoded.data(), encoded.size(), &raw);
    Buffer evidence(raw, anpm_store_free);
    if (rc != 1 || !evidence)
        throw std::runtime_error("Cannot decode language evidence");
    return json::parse(evidence.get());
}

fs::path sample_path(const fs::path &store, const json &item) {
    // An observation's identity is local to its evidence and active teacher. An answer is never
    // retrieved here. Every reuse re-executes the unassisted, currently linked program.
    json key = json::array({"anpm.language-example.v1", current_teacher_config(), item.at("prompt"),
                            item.at("teacher_answer")});
    return store / "semantic-examples.v1" / (identity(key) + ".json");
}

json verified_sample(const fs::path &store, const json &item, const std::string &id) {
    const auto prov = provenance_for(store, id);
    const auto proof = verify_language_proof(store, prov);
    const std::string prompt = item.at("prompt");
    const auto &source = proof.contains("prompt") ? proof.at("prompt") : proof.at("source");
    if (source != prompt || proof.at("teacher") != current_teacher_config() ||
        prov.at("teacher_answer_sha256") !=
            sha256_hex(item.at("teacher_answer").get<std::string>()))
        throw std::runtime_error("Observed source or teacher changed");

    Reader reader(anpm_race_store_open(store.c_str()), anpm_race_store_close);
    if (!reader)
        throw std::runtime_error("Language reader unavailable");
    char *raw = nullptr;
    int rc = anpm_race_store_ask(reader.get(), prompt.c_str(), prompt.size(), &raw);
    std::unique_ptr<char, decltype(&anpm_race_free_text)> answer(raw, anpm_race_free_text);
    if (rc != 1 || !answer)
        throw std::runtime_error("Unassisted evidence replay failed");
    auto trace = json::parse(answer.get());
    const auto &used = trace.at("used_language_extensions");
    if (std::find(used.begin(), used.end(), id) == used.end())
        throw std::runtime_error("Replay did not use the verified extension");
    // The existing reader reports Unicode scalar indices. Training needs UTF-8 byte offsets.
    std::vector<size_t> offsets;
    for (size_t i = 0; i < prompt.size(); ++i)
        if ((static_cast<unsigned char>(prompt[i]) & 0xc0) != 0x80)
            offsets.push_back(i);
    offsets.push_back(prompt.size());
    auto byte_span = [&](const json &span) {
        size_t begin = span.at(0), end = span.at(1);
        if (begin >= end || end >= offsets.size())
            throw std::runtime_error("Bad evidence span");
        return json::array({offsets[begin], offsets[end]});
    };
    json facts = json::array();
    for (const auto &fact : trace.at("facts")) {
        const auto actor = byte_span(fact.at("span"));
        size_t start = actor.at(0), end = actor.at(1);
        if (prompt.substr(start, end - start) != fact.at("actor").get<std::string>())
            throw std::runtime_error("Actor does not match source span");
        facts.push_back({{"entity", actor},
                         {"evidence", byte_span(fact.at("evidence_span"))},
                         {"rank", fact.at("rank")},
                         {"scope", fact.at("scope")},
                         {"basis", fact.at("basis")}});
    }
    if (facts.empty())
        throw std::runtime_error("No grounded relationships");
    return {{"schema", "anpm.language-example.v1"},
            {"contract", id},
            {"proof", prov.at("proof")},
            {"source_sha256", sha256_hex(prompt)},
            {"reader", trace.at("reader_contract_id")},
            {"selector", trace.at("graph_contract_id")},
            {"origin", "verified_unassisted_replay"},
            {"offsets", "utf8_bytes"},
            {"query",
             {{"rank", trace.at("requested_rank")},
              {"scope", trace.at("requested_scope")},
              {"basis", trace.at("requested_basis")}}},
            {"facts", facts}};
}
} // namespace

json verify_language_proof(const fs::path &root, const json &prov) {
    const std::string kind = prov.at("source");
    const bool report = kind == "event-report-lesson.v1";
    if (!report && kind != "event-reader-extension.v1")
        throw std::runtime_error("Unknown event language evidence version");
    const fs::path rel(prov.at("source_path").get<std::string>());
    if (rel.is_absolute() || rel.empty() || *rel.begin() != kind ||
        std::distance(rel.begin(), rel.end()) != 3 || !is_hex64(rel.filename().string()) ||
        !is_hex64(rel.parent_path().filename().string()))
        throw std::runtime_error("Invalid evidence address");
    auto checked = [&](const fs::path &name) {
        auto file = fs::canonical(root / rel / name);
        if (file != fs::canonical(root) / rel / name)
            throw std::runtime_error("Redirected evidence file");
        return read_json_file(file);
    };
    json proof = checked("proof.json");
    if (identity(proof) != prov.at("proof").get<std::string>() || proof.at("schema") != kind ||
        proof.at(report ? "teacher_id" : "source_id") != prov.at("teacher_request_id") ||
        proof.at(report ? "visible_sha256" : "source_sha256") != prov.at("teacher_answer_sha256"))
        throw std::runtime_error("Event language checkpoint and teacher proof disagree");
    const auto &receipts = proof.at("receipts");
    if (!receipts.is_object() || receipts.empty())
        throw std::runtime_error("Event language proof lacks teacher receipts");
    for (auto it = receipts.begin(); it != receipts.end(); ++it) {
        fs::path name(it.key());
        if (name.has_parent_path() || name.extension() != ".json" || name == "proof.json" ||
            checked(name).at("native").at("id") != it.value())
            throw std::runtime_error("Teacher receipt identity mismatch");
    }
    return proof;
}

std::optional<json> replay_language_example(const fs::path &store, const json &item) {
    if (item.value("kind", "") != "request" || item.value("image_present", false) ||
        item.contains("review_key") || item.value("execution_status", "") == "error")
        return std::nullopt;
    const auto file = sample_path(store, item);
    if (!fs::is_regular_file(file))
        return std::nullopt;
    try {
        auto saved = read_json_file(file);
        auto id = saved.at("contract").get<std::string>();
        auto checked = verified_sample(store, item, id);
        if (checked != saved)
            throw std::runtime_error("Inconsistent language example");
        return json{{"decision", "verified"},
                    {"reuse", "prior_verified_language"},
                    {"rules", json::array()},
                    {"contract_id", id},
                    {"parent", checked.at("reader")},
                    {"reason", "Existing evidence and current unassisted replay agree."}};
    } catch (const std::exception &exc) {
        return json{{"decision", "withheld"},
                    {"rules", json::array()},
                    {"teaching_issue", "invalid_dependency"},
                    {"reason", exc.what()}};
    }
}

void retain_language_example(const fs::path &store, const json &item, json &result) {
    if (result.value("decision", "") != "admitted" ||
        result.value("proposed_domain", "") != "event_scope" || !result.contains("parent") ||
        !result.contains("contract_id"))
        return;
    auto example = verified_sample(store, item, result.at("contract_id").get<std::string>());
    auto prov = provenance_for(store, result.at("contract_id").get<std::string>());
    auto proof = verify_language_proof(store, prov);
    const auto dir = store / prov.at("source_path").get<std::string>();
    json probes = json::array();
    for (const auto &[name, teacher_id] : proof.at("receipts").items()) {
        auto native = read_json_file(dir / name).at("native");
        probes.push_back({{"request_id", teacher_id},
                          {"prompt_rows", native.value("prompt_rows", json(nullptr))},
                          {"decode_rows", native.value("decode_rows", json(nullptr))}});
    }
    result["language_probe_count"] = probes.size();
    result["language_probes"] = std::move(probes);
    const auto file = sample_path(store, item);
    ensure_dir(file.parent_path());
    write_json_durable(file, example);
    result["verified_example"] = file.filename().string();
}
} // namespace anpm::workers_detail

extern "C" int anpm_router_cycle_verified_example(const char *store_path, const char *example_id,
                                                  char **json_out) {
    using namespace anpm::workers_detail;
    clear_error();
    if (json_out)
        *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !example_id || !is_hex64(example_id) || !json_out)
            throw std::invalid_argument("Invalid verified language example request");
        const fs::path root(store_path);
        const fs::path file = root / "semantic-examples.v1" / (std::string(example_id) + ".json");
        const auto saved = read_json_file(file);
        const auto contract = saved.at("contract").get<std::string>();
        const auto prov = provenance_for(root, contract);
        const auto teacher_id = prov.at("teacher_request_id").get<std::string>();
        const auto job = sha256_hex(std::string("request\0", 8) + teacher_id);
        const auto receipt = read_json_file(journal_dir(root) / "done" / (job + ".json"));
        if (receipt.at("decision") != "admitted" || receipt.at("teacher_id") != teacher_id ||
            receipt.at("contract_id") != contract ||
            receipt.at("verified_example") != file.filename().string() ||
            sample_path(root, receipt) != file || verified_sample(root, receipt, contract) != saved)
            throw std::runtime_error("Inconsistent verified language example or receipt");
        auto result = saved;
        result["prompt"] = receipt.at("prompt");
        assign_json(json_out, result);
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}
