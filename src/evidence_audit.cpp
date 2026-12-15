#include "workers_internal.hpp"
#include "semantic_teaching.hpp"

#include "anpm/graph_codec.h"
#include "anpm/links.h"
#include "anpm/portable.h"
#include "anpm/store.h"
#include "anpm/teaching_claims.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <map>
#include <set>
#include <string>
#include <vector>

namespace anpm::workers_detail {

namespace {

uint32_t read_u32le(const uint8_t *p) {
    return static_cast<uint32_t>(p[0]) |
           (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) |
           (static_cast<uint32_t>(p[3]) << 24);
}

/* Exact parity with moc_evidence.case_status(row) */
std::string evidence_case_status(const json &row) {
    if (row.contains("outcome") && row["outcome"].is_string() && !row["outcome"].get<std::string>().empty()) {
        return row["outcome"].get<std::string>();
    }
    if (!row.contains("correct") || !row["correct"].is_boolean()) {
        return "Recorded";
    }
    bool correct = row["correct"].get<bool>();
    json expected = row.contains("expected") ? row["expected"] : json(nullptr);
    json predicted = row.contains("predicted") ? row["predicted"] : json(nullptr);
    bool empty_pred = predicted.is_null() ||
                      (predicted.is_array() && predicted.empty()) ||
                      (predicted.is_string() && predicted.get<std::string>().empty());
    if (empty_pred) {
        return correct ? "Correct abstention" : "Abstained";
    }
    if (correct) return "Correct";
    if (expected.is_array() && predicted.is_array()) {
        std::set<std::string> eset;
        for (const auto &v : expected) eset.insert(v.dump());
        for (const auto &v : predicted) {
            if (eset.count(v.dump())) return "Partial";
        }
    }
    return "Incorrect";
}

json verify_desktop_study_manifest(const json &data, const std::string &source_path) {
    std::vector<std::string> errors;
    if (!data.is_object() || data.value("schema", "") != "anpm.desktop-study.v1") {
        errors.push_back("Unrecognized desktop study schema");
        return {{"valid", false}, {"tampered", true}, {"kind", "study_manifest"},
                {"path", source_path}, {"errors", errors}};
    }
    if (!data.contains("title") || !data["title"].is_string() ||
        !data.contains("description") || !data["description"].is_string()) {
        errors.push_back("Missing study title or description");
    }
    auto check_table = [&](const char *key, const std::vector<const char *> &req) {
        if (!data.contains(key) || !data[key].is_array()) {
            errors.push_back(std::string("Invalid study field: ") + key);
            return;
        }
        for (const auto &row : data[key]) {
            if (!row.is_object()) {
                errors.push_back(std::string("Invalid study field: ") + key);
                return;
            }
            for (const char *rk : req) {
                if (!row.contains(rk)) {
                    errors.push_back(std::string("Invalid study field: ") + key);
                    return;
                }
            }
        }
    };
    check_table("metrics", {"label", "value", "scope"});
    check_table("cases", {"name", "group", "expected", "predicted", "correct"});
    check_table("method", {"label", "value"});

    std::string iteration = "unassigned";
    if (data.contains("iteration")) {
        if (!data["iteration"].is_string()) errors.push_back("Invalid study overview or architecture");
        else iteration = data["iteration"].get<std::string>();
    }
    if (data.contains("overview")) {
        if (!data["overview"].is_object()) {
            errors.push_back("Invalid study overview or architecture");
        } else {
            for (auto it = data["overview"].begin(); it != data["overview"].end(); ++it) {
                if (!it.value().is_string()) {
                    errors.push_back("Invalid study overview or architecture");
                    break;
                }
            }
        }
    }
    if (data.contains("arm_names")) {
        if (!data["arm_names"].is_array() || data["arm_names"].size() != 2 ||
            !data["arm_names"][0].is_string() || !data["arm_names"][1].is_string()) {
            errors.push_back("Two named comparison arms are required");
        }
    }
    if (data.contains("pairs")) {
        if (!data["pairs"].is_array()) {
            errors.push_back("Invalid timing pairs");
        } else {
            for (const auto &pair : data["pairs"]) {
                if (!pair.is_object() || !pair.contains("name") || !pair.contains("id") ||
                    !pair.contains("baseline") || !pair["baseline"].is_object() ||
                    !pair.contains("candidate") || !pair["candidate"].is_object()) {
                    errors.push_back("Invalid timing pairs");
                    break;
                }
                for (const char *arm_k : {"baseline", "candidate"}) {
                    const auto &arm = pair[arm_k];
                    if (arm.contains("elapsed_ms") && !arm["elapsed_ms"].is_null()) {
                        if (!arm["elapsed_ms"].is_number() ||
                            !std::isfinite(arm["elapsed_ms"].get<double>())) {
                            errors.push_back("Invalid elapsed time");
                        }
                    }
                }
            }
        }
    }
    if (!data.contains("sources") || !data["sources"].is_array()) {
        errors.push_back("Invalid study field: sources");
    }

    json case_statuses = json::object();
    int cases_n = 0;
    if (data.contains("cases") && data["cases"].is_array()) {
        cases_n = static_cast<int>(data["cases"].size());
        for (const auto &c : data["cases"]) {
            if (c.is_object()) {
                std::string st = evidence_case_status(c);
                case_statuses[st] = case_statuses.value(st, 0) + 1;
            }
        }
    }
    bool ok = errors.empty();
    return {
        {"valid", ok},
        {"tampered", !ok},
        {"kind", "study_manifest"},
        {"path", source_path},
        {"title", data.value("title", "")},
        {"iteration", iteration},
        {"cases_count", cases_n},
        {"case_statuses", case_statuses},
        {"errors", errors}
    };
}

json verify_checkpoint_file(const fs::path &file_path) {
    std::string stem = file_path.stem().string();
    std::vector<std::string> errors;
    if (!is_hex64(stem)) {
        errors.push_back("Checkpoint filename stem is not a 64-char hex digest");
        return {{"valid", false}, {"tampered", true}, {"kind", "checkpoint"},
                {"id", stem}, {"path", file_path.string()}, {"errors", errors}};
    }
    char *out_c = nullptr;
    int rc = anpm_store_checkpoint_read(file_path.c_str(), stem.c_str(), &out_c);
    if (rc != 1 || !out_c) {
        errors.push_back(std::string("Checkpoint verification failed: ") + anpm_store_last_error());
        return {{"valid", false}, {"tampered", true}, {"kind", "checkpoint"},
                {"id", stem}, {"path", file_path.string()}, {"errors", errors}};
    }
    json rec = json::parse(out_c);
    anpm_store_free(out_c);

    std::string domain = "unknown";
    std::string operation;
    std::string computed_cid;
    json contract_obj;
    if (rec.contains("contract_hex") && rec["contract_hex"].is_string()) {
        Bytes cb;
        if (!from_hex(rec["contract_hex"].get<std::string>(), cb)) {
            errors.push_back("Invalid contract_hex in checkpoint");
        } else {
            try {
                contract_obj = json::parse(cb.begin(), cb.end());
            } catch (const std::exception &e) {
                errors.push_back(std::string("Malformed contract JSON: ") + e.what());
            }
        }
    } else if (rec.contains("contract") && rec["contract"].is_object()) {
        contract_obj = rec["contract"];
    }

    if (contract_obj.is_object()) {
        domain = contract_obj.value("domain", "unknown");
        operation = contract_obj.value("operation", "");
        char cid[65]{};
        if (anpm_contract_id(contract_obj.dump().c_str(), cid) == 1) {
            computed_cid = cid;
            if (computed_cid != stem) {
                errors.push_back("Contract digest mismatch: expected " + stem + ", got " + computed_cid);
            }
        } else {
            errors.push_back("Failed hashing contract");
        }
    } else {
        errors.push_back("Checkpoint missing contract object");
    }

    bool numeric_qual = false;
    json prov = json::object();
    if (rec.contains("provenance_hex") && rec["provenance_hex"].is_string()) {
        Bytes pb;
        if (!from_hex(rec["provenance_hex"].get<std::string>(), pb)) {
            errors.push_back("Invalid provenance_hex in checkpoint");
        } else if (!pb.empty()) {
            char *pjson_c = nullptr;
            if (anpm_store_evidence_unpack(pb.data(), pb.size(), &pjson_c) == 1 && pjson_c) {
                try {
                    prov = json::parse(pjson_c);
                    numeric_qual = (anpm_store_numeric_qualified(pjson_c) == 1);
                } catch (const std::exception &e) {
                    errors.push_back(std::string("Corrupt unpacked provenance: ") + e.what());
                }
                anpm_store_free(pjson_c);
            } else {
                errors.push_back(std::string("Failed unpacking checkpoint provenance: ") + anpm_store_last_error());
            }
        }
    }

    bool language_proof = false;
    if (domain == "event_scope" && operation == "extend_language") {
        try {
            verify_language_proof(file_path.parent_path(), prov);
            language_proof = true;
        } catch (const std::exception &e) {
            errors.push_back(std::string("Language proof verification failed: ") + e.what());
        }
    }

    bool ok = errors.empty();
    return {
        {"valid", ok},
        {"tampered", !ok},
        {"kind", "checkpoint"},
        {"id", stem},
        {"contract_id", computed_cid},
        {"path", file_path.string()},
        {"domain", domain},
        {"operation", operation},
        {"numeric_qualified", numeric_qual},
        {"language_proof_verified", language_proof},
        {"provenance_present", prov.is_object() && !prov.empty()},
        {"errors", errors}
    };
}

json verify_router_bank_file(const fs::path &file_path) {
    std::vector<std::string> errors;
    int64_t generation = 0;
    int rules_n = 0;
    int conflicts_n = 0;
    try {
        Bytes blob = read_bytes_file(file_path);
        json model = router_bank_unpack(blob.data(), blob.size());
        generation = model.value("generation", int64_t(0));
        rules_n = static_cast<int>(model["rules"].size());
        conflicts_n = static_cast<int>(model["conflicts"].size());

        std::set<std::pair<std::string, std::string>> conflict_keys;
        for (const auto &c : model["conflicts"]) {
            if (!c.is_array() || c.size() != 2 || !c[0].is_string() || !c[1].is_string()) {
                errors.push_back("Malformed conflict tuple in router bank");
            } else {
                conflict_keys.insert({c[0].get<std::string>(), c[1].get<std::string>()});
            }
        }
        std::set<std::pair<std::string, std::string>> seen_rules;
        for (const auto &r : model["rules"]) {
            if (!r.is_object()) {
                errors.push_back("Non-object rule entry in router bank");
                continue;
            }
            if (r.contains("proof")) {
                errors.push_back("Cold proof leaked into hot router bank");
            }
            if (!r.contains("key") || !r["key"].is_string() ||
                !r.contains("label") || !r["label"].is_string()) {
                errors.push_back("Rule missing string key or label");
                continue;
            }
            std::pair<std::string, std::string> rk{r.value("family", "request"), r["key"].get<std::string>()};
            if (seen_rules.count(rk)) errors.push_back("Duplicate rule key in router bank: " + rk.second);
            seen_rules.insert(rk);
            if (conflict_keys.count(rk)) errors.push_back("Conflicted rule remained active: " + rk.second);
        }
    } catch (const std::exception &e) {
        errors.push_back(e.what());
    }
    bool ok = errors.empty();
    return {
        {"valid", ok},
        {"tampered", !ok},
        {"kind", "router_bank"},
        {"path", file_path.string()},
        {"generation", generation},
        {"rules", rules_n},
        {"conflicts", conflicts_n},
        {"errors", errors}
    };
}

json verify_claim_witness_file(const fs::path &file_path) {
    std::vector<std::string> errors;
    std::string stem = file_path.stem().string();
    std::string domain, relation, source_id;
    try {
        json proof = read_json_file(file_path);
        std::string computed = digest_json(proof);
        if (is_hex64(stem) && computed != stem) {
            errors.push_back("Witness digest mismatch: filename " + stem + " != computed " + computed);
        }
        if (!proof.is_object()) {
            errors.push_back("Witness is not a JSON object");
        } else {
            domain = proof.value("domain", "");
            relation = proof.value("relation", "");
            source_id = proof.value("source_id", "");
            if (domain.empty() || relation.empty() || source_id.empty()) {
                errors.push_back("Witness missing required domain/relation/source_id");
            }
            if (!proof.contains("teacher_id") || !proof["teacher_id"].is_string() ||
                proof["teacher_id"].get<std::string>().empty()) {
                errors.push_back("Witness missing teacher_id");
            }
            if (!proof.contains("checks") || !proof["checks"].is_object() ||
                !proof["checks"].contains("target") || !proof["checks"].contains("control")) {
                errors.push_back("Witness missing target/control checks");
            }
        }
    } catch (const std::exception &e) {
        errors.push_back(std::string("Corrupt witness JSON: ") + e.what());
    }
    bool ok = errors.empty();
    return {
        {"valid", ok},
        {"tampered", !ok},
        {"kind", "claim_witness"},
        {"id", stem},
        {"path", file_path.string()},
        {"domain", domain},
        {"relation", relation},
        {"source_id", source_id},
        {"errors", errors}
    };
}

json verify_claim_index_file(const fs::path &index_path,
                             int *witnesses_checked_out = nullptr,
                             int *witnesses_invalid_out = nullptr) {
    std::vector<std::string> errors;
    uint32_t count = 0;
    uint32_t known = 0;
    uint8_t flags = 0;
    int w_checked = 0;
    int w_invalid = 0;
    try {
        Bytes payload = read_bytes_file(index_path);
        constexpr size_t kHdr = 13;
        constexpr size_t kEntry = 65;
        constexpr size_t kCrc = 4;
        if (payload.size() < kHdr + kCrc) {
            errors.push_back("Incomplete teaching index");
        } else if (std::memcmp(payload.data(), "ATC1", 4) != 0) {
            errors.push_back("Invalid teaching index magic");
        } else {
            flags = payload[4];
            count = read_u32le(payload.data() + 5);
            known = read_u32le(payload.data() + 9);
            uint64_t expected = static_cast<uint64_t>(kHdr) +
                                static_cast<uint64_t>(count) * kEntry + kCrc;
            if (flags > 2 || known > count || payload.size() != expected) {
                errors.push_back("Invalid teaching index header or size");
            } else {
                uint32_t stored_crc = read_u32le(payload.data() + payload.size() - kCrc);
                uint32_t actual_crc = crc32_bytes(payload.data(), payload.size() - kCrc);
                if (stored_crc != actual_crc) {
                    errors.push_back("Teaching index CRC32 checksum mismatch");
                } else {
                    Digest prev_src{};
                    bool has_prev = false;
                    fs::path claim_dir = index_path.parent_path();
                    for (uint32_t i = 0; i < count; ++i) {
                        const uint8_t *row = payload.data() + kHdr + i * kEntry;
                        Digest src{};
                        std::memcpy(src.data(), row, 32);
                        uint8_t outcome = row[32];
                        Digest wit{};
                        std::memcpy(wit.data(), row + 33, 32);
                        if (has_prev && !(prev_src < src)) {
                            errors.push_back("Teaching index entries are not strictly sorted");
                        }
                        if (outcome < 1 || outcome > 3) {
                            errors.push_back("Invalid outcome byte in teaching index");
                        }
                        prev_src = src;
                        has_prev = true;
                        std::string whex = to_hex(wit);
                        fs::path wpath = claim_dir / (whex + ".json");
                        ++w_checked;
                        if (!fs::is_regular_file(wpath)) {
                            ++w_invalid;
                            errors.push_back("Missing referenced witness: " + whex);
                        } else {
                            json wr = verify_claim_witness_file(wpath);
                            if (!wr.value("valid", false)) {
                                ++w_invalid;
                                for (const auto &we : wr["errors"]) {
                                    errors.push_back("Witness " + whex + ": " + we.get<std::string>());
                                }
                            }
                        }
                    }
                }
            }
        }
    } catch (const std::exception &e) {
        errors.push_back(e.what());
    }
    if (witnesses_checked_out) *witnesses_checked_out = w_checked;
    if (witnesses_invalid_out) *witnesses_invalid_out = w_invalid;
    bool ok = errors.empty();
    return {
        {"valid", ok},
        {"tampered", !ok},
        {"kind", "claim_index"},
        {"path", index_path.string()},
        {"flags", static_cast<int>(flags)},
        {"count", count},
        {"known", known},
        {"witnesses_checked", w_checked},
        {"witnesses_invalid", w_invalid},
        {"errors", errors}
    };
}

json verify_router_receipt_file(const fs::path &file_path) {
    std::vector<std::string> errors;
    std::string stem = file_path.stem().string();
    std::string dir_name = file_path.parent_path().filename().string();
    try {
        json row = read_json_file(file_path);
        if (!row.is_object()) {
            errors.push_back("Receipt is not a JSON object");
        } else {
            if (is_hex64(stem) && row.contains("id") && row["id"].is_string() &&
                row["id"].get<std::string>() != stem) {
                errors.push_back("Receipt id field does not match filename stem");
            }
            if (dir_name == "pending" || dir_name == "done") {
                std::string kind = row.value("kind", "");
                if (kind.empty()) {
                    errors.push_back("Router receipt missing kind");
                } else {
                    bool is_agenda = (kind == "facet" || kind == "inquiry" ||
                                      kind == "boundary" || kind == "component");
                    std::string identity;
                    if (is_agenda && row.contains("agenda_key") && row["agenda_key"].is_string()) {
                        identity = row["agenda_key"].get<std::string>();
                    } else if (row.contains("review_key") && row["review_key"].is_string()) {
                        identity = row["review_key"].get<std::string>();
                    } else if (row.contains("teacher_id") && row["teacher_id"].is_string()) {
                        identity = row["teacher_id"].get<std::string>();
                    }
                    if (!identity.empty() && is_hex64(stem)) {
                        std::string pre = kind;
                        pre.push_back('\0');
                        pre += identity;
                        std::string want = sha256_hex(pre);
                        if (want != stem) {
                            errors.push_back("Router receipt ID digest mismatch: expected " + want);
                        }
                    }
                }
            }
        }
    } catch (const std::exception &e) {
        errors.push_back(std::string("Corrupt router receipt JSON: ") + e.what());
    }
    bool ok = errors.empty();
    return {
        {"valid", ok},
        {"tampered", !ok},
        {"kind", "router_receipt"},
        {"id", stem},
        {"state", dir_name},
        {"path", file_path.string()},
        {"errors", errors}
    };
}

void scan_desktop_studies(const fs::path &archive_root, json &studies_out, json &study_errors_out) {
    if (!fs::is_directory(archive_root)) return;
    std::vector<fs::path> found;
    auto collect = [&](const fs::path &dir, int depth) {
        std::error_code ec;
        for (const auto &e : fs::directory_iterator(dir, ec)) {
            if (e.is_regular_file() && e.path().filename() == "desktop-study.json") {
                found.push_back(e.path());
            } else if (e.is_directory() && depth < 3) {
                std::error_code ec2;
                for (const auto &e2 : fs::directory_iterator(e.path(), ec2)) {
                    if (e2.is_regular_file() && e2.path().filename() == "desktop-study.json") {
                        found.push_back(e2.path());
                    } else if (e2.is_directory() && depth + 1 < 3) {
                        std::error_code ec3;
                        for (const auto &e3 : fs::directory_iterator(e2.path(), ec3)) {
                            if (e3.is_regular_file() && e3.path().filename() == "desktop-study.json") {
                                found.push_back(e3.path());
                            }
                        }
                    }
                }
            }
        }
    };
    collect(archive_root, 0);
    std::sort(found.begin(), found.end(), std::greater<fs::path>());
    for (const auto &p : found) {
        try {
            json data = read_json_file(p);
            json res = verify_desktop_study_manifest(data, p.string());
            if (res.value("valid", false)) {
                studies_out.push_back(res);
            } else {
                std::string msg = p.filename().string() + ": " +
                                  (res["errors"].empty() ? "invalid" : res["errors"][0].get<std::string>());
                study_errors_out.push_back(msg);
            }
        } catch (const std::exception &e) {
            study_errors_out.push_back(p.filename().string() + ": " + e.what());
        }
    }
}

} // namespace

} // namespace anpm::workers_detail

/* ============================================================================
 * Public C ABI Implementation — Evidence Audit & Record Verification
 * ============================================================================ */

using namespace anpm::workers_detail;

extern "C" {

int anpm_evidence_verify_record(const char *store_path,
                                const char *record_or_path_json,
                                char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!record_or_path_json || !*record_or_path_json) {
        set_error("Invalid record_or_path_json");
        return -1;
    }
    try {
        std::string raw = trim_ascii(record_or_path_json);
        std::string kind;
        fs::path file_path;
        json inline_obj;

        if (!raw.empty() && raw.front() == '{') {
            json req = json::parse(raw);
            if (req.value("schema", "") == "anpm.desktop-study.v1") {
                json res = verify_desktop_study_manifest(req, "<inline>");
                assign_json(json_out, res);
                return res.value("valid", false) ? 1 : 0;
            }
            kind = req.value("kind", "");
            if (req.contains("path") && req["path"].is_string()) {
                file_path = resolve_path(req["path"].get<std::string>());
            } else if (req.contains("id") && req["id"].is_string() && store_path && *store_path) {
                file_path = resolve_path(store_path) / (req["id"].get<std::string>() + ".apm");
                if (kind.empty()) kind = "checkpoint";
            } else if (req.contains("manifest") && req["manifest"].is_object()) {
                json res = verify_desktop_study_manifest(req["manifest"], "<inline>");
                assign_json(json_out, res);
                return res.value("valid", false) ? 1 : 0;
            } else {
                set_error("Record descriptor requires 'path', 'id', or desktop study manifest");
                return -1;
            }
        } else if (is_hex64(raw) && store_path && *store_path) {
            file_path = resolve_path(store_path) / (raw + ".apm");
            kind = "checkpoint";
        } else {
            file_path = resolve_path(raw);
        }

        if (kind.empty()) {
            std::string fname = file_path.filename().string();
            std::string ext = file_path.extension().string();
            std::string parent_name = file_path.parent_path().filename().string();
            if (ext == ".apm") kind = "checkpoint";
            else if (fname == "model.bin") kind = "router_bank";
            else if (fname == "index.bin") kind = "claim_index";
            else if (fname == "state.bin") kind = "explanation_state";
            else if (fname == "desktop-study.json") kind = "study_manifest";
            else if (ext == ".json" && (parent_name == "pending" || parent_name == "done" || parent_name == "unanswered"))
                kind = "router_receipt";
            else if (ext == ".json") kind = "claim_witness";
            else {
                set_error("Cannot infer evidence record kind for " + file_path.string());
                return -1;
            }
        }

        if (!fs::is_regular_file(file_path)) {
            set_error("Evidence file not found: " + file_path.string());
            return -1;
        }

        json res;
        if (kind == "checkpoint") {
            res = verify_checkpoint_file(file_path);
        } else if (kind == "router_bank") {
            res = verify_router_bank_file(file_path);
        } else if (kind == "claim_index") {
            res = verify_claim_index_file(file_path);
        } else if (kind == "claim_witness") {
            res = verify_claim_witness_file(file_path);
        } else if (kind == "router_receipt") {
            res = verify_router_receipt_file(file_path);
        } else if (kind == "explanation_state") {
            json rep;
            std::vector<std::string> errs;
            bool ok = explanation_verify_state_bin(file_path.parent_path(), rep, errs);
            res = {{"valid", ok}, {"tampered", !ok}, {"kind", "explanation_state"},
                   {"path", file_path.string()}, {"details", rep}, {"errors", errs}};
        } else if (kind == "study_manifest") {
            json data = read_json_file(file_path);
            res = verify_desktop_study_manifest(data, file_path.string());
        } else {
            set_error("Unsupported evidence kind: " + kind);
            return -1;
        }

        assign_json(json_out, res);
        return res.value("valid", false) ? 1 : 0;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_evidence_audit_store(const char *store_path,
                              const char *options_json_or_null,
                              char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path) {
        set_error("Invalid store_path");
        return -1;
    }
    try {
        fs::path root = resolve_path(store_path);
        if (!fs::is_directory(root)) {
            set_error("Store directory does not exist: " + root.string());
            return -1;
        }
        json opts = json::object();
        if (options_json_or_null && *options_json_or_null) {
            opts = json::parse(options_json_or_null);
        }
        bool include_records = opts.value("include_records", false);

        json issues = json::array();
        json domains = json::object();
        json records_list = json::array();

        /* 1. Root .apm checkpoints */
        int language_proofs = 0;
        int ckpt_total = 0, ckpt_valid = 0, ckpt_invalid = 0, ckpt_numeric = 0;
        {
            std::vector<fs::path> apms;
            std::error_code ec;
            for (const auto &e : fs::directory_iterator(root, ec)) {
                if (e.is_regular_file() && e.path().extension() == ".apm") apms.push_back(e.path());
            }
            std::sort(apms.begin(), apms.end());
            for (const auto &p : apms) {
                ++ckpt_total;
                json r = verify_checkpoint_file(p);
                if (r.value("valid", false)) {
                    ++ckpt_valid;
                    if (r.value("language_proof_verified", false)) ++language_proofs;
                    std::string dom = r.value("domain", "unknown");
                    domains[dom] = domains.value(dom, 0) + 1;
                    if (r.value("numeric_qualified", false)) ++ckpt_numeric;
                } else {
                    ++ckpt_invalid;
                    issues.push_back({{"kind", "checkpoint"}, {"path", p.string()}, {"errors", r["errors"]}});
                }
                if (include_records) records_list.push_back(r);
            }
        }

        /* 2. Router teaching bank & receipts */
        fs::path rdir = root / kRouterFolder;
        bool bank_present = false;
        bool bank_valid = true;
        int64_t router_gen = 0;
        int router_rules = 0;
        int router_conflicts = 0;
        int router_pending = 0, router_done = 0, router_unanswered = 0, router_receipts_invalid = 0;

        if (fs::is_directory(rdir)) {
            fs::path model_p = rdir / "model.bin";
            if (fs::is_regular_file(model_p)) {
                bank_present = true;
                json br = verify_router_bank_file(model_p);
                bank_valid = br.value("valid", false);
                router_gen = br.value("generation", int64_t(0));
                router_rules = br.value("rules", 0);
                router_conflicts = br.value("conflicts", 0);
                if (!bank_valid) {
                    issues.push_back({{"kind", "router_bank"}, {"path", model_p.string()}, {"errors", br["errors"]}});
                }
            }
            auto audit_qdir = [&](const char *sub, int &counter) {
                fs::path d = rdir / sub;
                if (!fs::is_directory(d)) return;
                std::error_code ec;
                for (const auto &e : fs::directory_iterator(d, ec)) {
                    if (!e.is_regular_file() || e.path().extension() != ".json") continue;
                    ++counter;
                    json rr = verify_router_receipt_file(e.path());
                    if (!rr.value("valid", false)) {
                        ++router_receipts_invalid;
                        issues.push_back({{"kind", "router_receipt"}, {"path", e.path().string()}, {"errors", rr["errors"]}});
                    }
                }
            };
            audit_qdir("pending", router_pending);
            audit_qdir("done", router_done);
            audit_qdir("unanswered", router_unanswered);
        }

        /* 3. Teaching claims & witness JSONs */
        int claims_total = 0, claims_valid = 0, claims_invalid = 0;
        int witnesses_total = 0, witnesses_valid = 0, witnesses_invalid = 0;
        fs::path claims_dir = root / "teaching-v1" / "claims";
        if (fs::is_directory(claims_dir)) {
            std::vector<fs::path> cdirs;
            std::error_code ec;
            for (const auto &e : fs::directory_iterator(claims_dir, ec)) {
                if (e.is_directory()) cdirs.push_back(e.path());
            }
            std::sort(cdirs.begin(), cdirs.end());
            for (const auto &cd : cdirs) {
                fs::path idx_p = cd / "index.bin";
                std::set<std::string> checked_witnesses;
                if (fs::is_regular_file(idx_p)) {
                    ++claims_total;
                    int wc = 0, wi = 0;
                    json cr = verify_claim_index_file(idx_p, &wc, &wi);
                    if (cr.value("valid", false)) {
                        ++claims_valid;
                    } else {
                        ++claims_invalid;
                        issues.push_back({{"kind", "claim_index"}, {"path", idx_p.string()}, {"errors", cr["errors"]}});
                    }
                }
                std::error_code ec2;
                for (const auto &we : fs::directory_iterator(cd, ec2)) {
                    if (!we.is_regular_file() || we.path().extension() != ".json") continue;
                    std::string stem = we.path().stem().string();
                    if (!is_hex64(stem)) continue;
                    ++witnesses_total;
                    json wr = verify_claim_witness_file(we.path());
                    if (wr.value("valid", false)) {
                        ++witnesses_valid;
                    } else {
                        ++witnesses_invalid;
                        issues.push_back({{"kind", "claim_witness"}, {"path", we.path().string()}, {"errors", wr["errors"]}});
                    }
                }
            }
        }

        /* 4. Explanations memory (explanations-v1/state.bin + proofs + answers) */
        json expl_rep;
        std::vector<std::string> expl_errs;
        bool expl_ok = explanation_verify_state_bin(root / kExplanationsDir, expl_rep, expl_errs);
        if (!expl_ok) {
            issues.push_back({{"kind", "explanations"},
                              {"path", (root / kExplanationsDir / "state.bin").string()},
                              {"errors", expl_errs}});
        }

        /* 5. Portable lessons credential screening */
        int portable_total = 0;
        bool portable_clean = true;
        fs::path portable_dir = root / "portable-v1" / "lessons";
        if (fs::is_directory(portable_dir)) {
            std::error_code ec;
            for (const auto &e : fs::directory_iterator(portable_dir, ec)) {
                if (!e.is_regular_file() || e.path().extension() != ".json") continue;
                ++portable_total;
                try {
                    Bytes b = read_bytes_file(e.path());
                    std::string s(b.begin(), b.end());
                    if (anpm_portable_no_transport_secrets(s.c_str()) != 1) {
                        portable_clean = false;
                        issues.push_back({{"kind", "portable_lesson"}, {"path", e.path().string()},
                                          {"errors", json::array({"Transport secret key detected"})}});
                    }
                } catch (const std::exception &ex) {
                    portable_clean = false;
                    issues.push_back({{"kind", "portable_lesson"}, {"path", e.path().string()},
                                      {"errors", json::array({ex.what()})}});
                }
            }
        }

        /* 6. Links inventory check (read-only) */
        int links_total = 0;
        {
            char *inv_c = nullptr;
            int rc = anpm_link_inventory(root.c_str(), &inv_c);
            try {
                if (rc != 1 || !inv_c) throw std::runtime_error(anpm_store_last_error());
                json inv = json::parse(inv_c);
                if (!inv.at("links").is_array() || !inv.at("errors").is_array())
                    throw std::runtime_error("Malformed link inventory");
                links_total = static_cast<int>(inv.at("links").size());
                if (!inv.at("errors").empty())
                    issues.push_back({{"kind", "dendrite"}, {"errors", inv.at("errors")}});
            } catch (const std::exception &e) {
                issues.push_back({{"kind", "dendrite"}, {"errors", json::array({e.what()})}});
            }
            if (inv_c) anpm_store_free(inv_c);
        }

        /* 7. Optional desktop studies archive validation (moc_evidence.load_studies parity) */
        json studies = json::array();
        json study_errors = json::array();
        if (opts.contains("archive_dir") && opts["archive_dir"].is_string() &&
            !opts["archive_dir"].get<std::string>().empty()) {
            scan_desktop_studies(resolve_path(opts["archive_dir"].get<std::string>()), studies, study_errors);
        } else {
            scan_desktop_studies(root, studies, study_errors);
        }
        for (const auto &se : study_errors) {
            issues.push_back({{"kind", "study_manifest"}, {"errors", json::array({se})}});
        }

        bool valid = issues.empty();
        json report = {
            {"schema", "anpm.evidence-audit.v1"},
            {"store", root.string()},
            {"audited_at", utc_iso8601()},
            {"valid", valid},
            {"tamper_detected", !valid},
            {"summary", {
                {"checkpoints_total", ckpt_total},
                {"checkpoints_valid", ckpt_valid},
                {"checkpoints_invalid", ckpt_invalid},
                {"checkpoints_numeric_qualified", ckpt_numeric},
                {"links_total", links_total},
                {"language_proofs_verified", language_proofs},
                {"claims_total", claims_total},
                {"claims_valid", claims_valid},
                {"claims_invalid", claims_invalid},
                {"witnesses_total", witnesses_total},
                {"witnesses_valid", witnesses_valid},
                {"witnesses_invalid", witnesses_invalid},
                {"router_bank_present", bank_present},
                {"router_bank_valid", bank_valid},
                {"router_generation", router_gen},
                {"router_rules", router_rules},
                {"router_conflicts", router_conflicts},
                {"router_pending", router_pending},
                {"router_done", router_done},
                {"router_unanswered", router_unanswered},
                {"router_receipts_invalid", router_receipts_invalid},
                {"explanations_present", expl_rep.value("present", false)},
                {"explanations_valid", expl_ok},
                {"explanations_topics", expl_rep.value("topics", 0)},
                {"explanations_proofs", expl_rep.value("proofs", 0)},
                {"portable_lessons_total", portable_total},
                {"portable_secrets_clean", portable_clean},
                {"studies_loaded", static_cast<int>(studies.size())},
                {"studies_errors", static_cast<int>(study_errors.size())}
            }},
            {"domains", domains},
            {"issues", issues},
            {"studies", studies}
        };
        if (include_records) report["records"] = records_list;

        assign_json(json_out, report);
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
