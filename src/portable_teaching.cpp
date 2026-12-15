#include "portable_internal.hpp"

#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <unistd.h>

namespace anpm::portable_detail {

namespace {

std::mutex g_trial_hook_mu;
anpm_portable_trial_hook_cb g_trial_hook = nullptr;
void *g_trial_hook_ctx = nullptr;

int invoke_trial_hook() {
    anpm_portable_trial_hook_cb fn = nullptr;
    void *ctx = nullptr;
    {
        std::lock_guard g(g_trial_hook_mu);
        fn = g_trial_hook;
        ctx = g_trial_hook_ctx;
    }
    return fn ? fn(ctx) : 0;
}

constexpr const char *kGuide =
    "ANPM stores validated executable relationships. Teach a reusable computation on typed inputs, "
    "using the requested proposal format and the listed operations. ANPM compiles your proposal, "
    "checks changed inputs and counterexamples, then admits or withholds it. Each lesson concerns "
    "one capability. Other capabilities can later consume its output. Return a proposal for this "
    "contract only. The verifier, its tests, the graph index and deployment decisions belong to ANPM.";

fs::path job_dir(const fs::path &root, std::string_view lesson_id) {
    if (!is_valid_lesson_id(lesson_id))
        throw std::invalid_argument("Invalid portable lesson ID");
    return root / "jobs" / std::string(lesson_id);
}

json read_catalog(const fs::path &root) {
    fs::path f = root / "catalog.json";
    if (fs::is_regular_file(f)) return read_json_file(f);
    return json{{"version", 1}, {"generation", 0}, {"lessons", json::object()}};
}

bool is_strict_int(const json &v) {
    return !v.is_boolean() && (v.is_number_integer() || v.is_number_unsigned());
}

bool is_strict_nonneg_int(const json &v, int64_t &out) {
    if (!is_strict_int(v)) return false;
    if (v.is_number_unsigned()) {
        uint64_t u = v.get<uint64_t>();
        if (u > static_cast<uint64_t>(std::numeric_limits<int64_t>::max())) return false;
        out = static_cast<int64_t>(u);
        return true;
    }
    int64_t s = v.get<int64_t>();
    if (s < 0) return false;
    out = s;
    return true;
}

bool agrees_program(const json &contract, const json &present, const json &candidate) {
    if (present == candidate) return true;
    std::string c = canonical_json(contract);
    std::string a = canonical_json(present);
    std::string b = canonical_json(candidate);
    return anpm_goods_verify_program(c.c_str(), a.c_str(), b.c_str()) == 1;
}

json normalize_observation(const json &proposal, const json &receipt, const json &identity) {
    if (!receipt.is_object())
        throw std::invalid_argument("The teacher receipt must be an object");
    if (!identity.is_object())
        throw std::invalid_argument("Teacher identity requires a named model");
    for (const char *k : {"adapter", "model"}) {
        auto it = identity.find(k);
        if (it == identity.end() || !it->is_string() ||
            !has_non_space(it->get_ref<const std::string &>()))
            throw std::invalid_argument("Teacher identity requires a named model");
    }
    auto id_it = receipt.find("id");
    auto ti_it = receipt.find("teacher_identity");
    if (id_it == receipt.end() || !id_it->is_string())
        throw std::invalid_argument("Teacher identity or request ID differs from the lesson");
    size_t id_len = utf8_codepoints(id_it->get_ref<const std::string &>());
    if (id_len == 0 || id_len > 256 || ti_it == receipt.end() || *ti_it != identity)
        throw std::invalid_argument("Teacher identity or request ID differs from the lesson");

    auto fr_it = receipt.find("finish_reason");
    if (fr_it == receipt.end() || !fr_it->is_string() ||
        (fr_it->get_ref<const std::string &>() != "stop" &&
         fr_it->get_ref<const std::string &>() != "eos")) {
        throw std::invalid_argument("The teacher response was incomplete");
    }

    if (auto el_it = receipt.find("elapsed_ms"); el_it != receipt.end() && !el_it->is_null()) {
        if (el_it->is_boolean() || !el_it->is_number())
            throw std::invalid_argument("Invalid elapsed time in teacher receipt");
        double v = el_it->get<double>();
        if (!std::isfinite(v) || v < 0.0)
            throw std::invalid_argument("Invalid elapsed time in teacher receipt");
    }

    if (auto u_it = receipt.find("usage"); u_it != receipt.end() && !u_it->is_null()) {
        if (!u_it->is_object())
            throw std::invalid_argument("Invalid token counts in teacher receipt");
        for (const char *uk : {"input", "output", "total"}) {
            auto kit = u_it->find(uk);
            if (kit != u_it->end() && !kit->is_null()) {
                int64_t val = 0;
                if (!is_strict_nonneg_int(*kit, val))
                    throw std::invalid_argument("Invalid token counts in teacher receipt");
            }
        }
    }

    std::string prop_canon = canonical_json(proposal);
    if (auto ans_it = receipt.find("answer"); ans_it != receipt.end() && !ans_it->is_null()) {
        if (!ans_it->is_string() || ans_it->get_ref<const std::string &>().size() > 131072)
            throw std::invalid_argument("Invalid teacher response payload");
        json parsed = strict_json_parse(ans_it->get_ref<const std::string &>());
        if (canonical_json(parsed) != prop_canon)
            throw std::invalid_argument("Teacher answer describes a different proposal");
    }

    if (auto st_it = receipt.find("structured"); st_it != receipt.end() && !st_it->is_null()) {
        if (canonical_json(*st_it) != prop_canon)
            throw std::invalid_argument("Normalized teacher response describes a different proposal");
    }

    json clean_receipt = json::object();
    for (const char *k : {"id", "teacher_identity", "finish_reason", "usage", "elapsed_ms", "answer"}) {
        auto it = receipt.find(k);
        clean_receipt[k] = (it != receipt.end()) ? *it : json(nullptr);
    }
    return json{{"proposal", proposal}, {"receipt", std::move(clean_receipt)}};
}

std::pair<Bytes, json> run_proof(const CapabilityInfo &cap, const json &observation) {
    if (!observation.is_object() || !observation.contains("proposal"))
        throw std::invalid_argument("Observation missing proposal");
    const json &proposal = observation["proposal"];
    validate_json_schema(proposal, cap.accepted_schema());
    if (canonical_json(proposal).size() > 65536)
        throw std::invalid_argument("Proposal exceeds the portable lesson limit");
    Bytes program = cap.compile_fn(proposal);
    if (program.empty() || program.size() > 65536)
        throw std::invalid_argument("The verifier must compile a bounded binary program");
    json checks = cap.check_fn(program);
    if (!checks.is_object() || !checks.contains("target") || !checks.contains("control"))
        throw std::invalid_argument("Incomplete target or control validation");
    std::vector<std::string> failed;
    for (auto it = checks.begin(); it != checks.end(); ++it) {
        if (!it.value().is_boolean())
            throw std::invalid_argument("Incomplete target or control validation");
        if (!it.value().get<bool>())
            failed.push_back(it.key());
    }
    if (!failed.empty()) {
        std::string msg = "The compiled proposal failed independent checks: ";
        for (size_t i = 0; i < failed.size(); ++i) {
            if (i) msg += ", ";
            msg += failed[i];
        }
        throw std::invalid_argument(msg);
    }
    return {std::move(program), std::move(checks)};
}

void check_ram_headroom_if_enabled() {
    const char *env = std::getenv("ANPM_RAM_GUARD");
    if (env && std::strcmp(env, "off") == 0) return;
    char *out = nullptr;
    int rc = anpm_ram_require_headroom(10, 0, &out);
    if (rc == 1) {
        if (out) anpm_store_free(out);
        return;
    }
    if (rc == 0 && out) {
        std::string msg = "Training stopped because RAM headroom was breached";
        try {
            json j = json::parse(out);
            if (j.is_object() && j.contains("message") && j["message"].is_string())
                msg = j["message"].get<std::string>();
        } catch (...) {
        }
        anpm_store_free(out);
        throw std::runtime_error(msg);
    }
    if (out) anpm_store_free(out);
    // If /proc/meminfo isn't readable, surface error honestly.
    throw std::runtime_error(std::string("Training stopped because RAM headroom could not be measured: ") +
                             anpm_store_last_error());
}

json commit_intent(const fs::path &store_dir, anpm_store *store, const json &intent) {
    fs::path root = store_dir / kPortableRoot;
    if (!intent.is_object() || !intent.contains("lesson_id") || !intent["lesson_id"].is_string() ||
        !intent.contains("observation_sha256") || !intent["observation_sha256"].is_string() ||
        !intent.contains("generation") || !is_strict_int(intent["generation"])) {
        throw std::invalid_argument("Invalid pending publication journal");
    }
    std::string lesson_id = intent["lesson_id"].get<std::string>();
    fs::path job = job_dir(root, lesson_id);
    json request = read_json_file(job / "request.json");
    json observation = read_json_file(job / "observation.json");
    CapabilityInfo cap = require_capability(request.at("capability").get<std::string>());

    std::string obs_hash = id_of(observation);
    if (intent["observation_sha256"].get<std::string>() != obs_hash ||
        request.value("verifier_version", "") != cap.version ||
        request.value("graph_id", "") != cap.graph_id) {
        throw std::invalid_argument(
            "Pending publication no longer matches its verifier or observed proposal");
    }

    const json &reply = observation.at("receipt");
    normalize_observation(observation.at("proposal"), reply, request.at("teacher_identity"));
    auto [blob, checks] = run_proof(cap, observation);

    std::string source = id_of(json::array(
        {cap.graph_id, cap.version, reply.at("teacher_identity"), observation.at("proposal")}));
    json value = json::array({source, to_hex(blob.data(), blob.size())});
    json evidence = {
        {"teacher_request_id", reply.at("id")},
        {"source_id", source},
        {"teacher_identity", reply.at("teacher_identity")},
        {"verification", cap.version},
        {"portable_lesson", request.at("lesson_id")},
    };

    try {
        store_admit_cpp(store, cap.contract, value, evidence);
        store_flush_cpp(store, cap.contract);
    } catch (const std::invalid_argument &) {
        auto current = store_lookup_id_cpp(store, cap.graph_id, true);
        if (!current.has_value() || !current->contains("program") ||
            agrees_program(cap.contract, (*current)["program"], value)) {
            throw;
        }
        json result = {
            {"status", "withheld"},
            {"lesson_id", request.at("lesson_id")},
            {"capability", cap.name},
            {"reason", "An independently admitted program already occupies this contract"},
        };
        save_json_atomic(job / "result.json", result);
        std::error_code ec;
        fs::remove(root / "installing.json", ec);
        fsync_dir(root);
        return result;
    }

    if (int hook_err = invoke_trial_hook(); hook_err != 0)
        throw OsError(hook_err > 0 ? hook_err : EIO, "Interrupted record_trial");

    json trial = claims_record_trial_cpp(
        store_dir,
        json{
            {"domain", cap.claim_domain},
            {"relation", cap.graph_id},
            {"source_id", source},
            {"teacher_id", reply.at("id")},
            {"checks", checks},
            {"evidence", {{"verifier", cap.version}, {"observation", obs_hash}}},
        });
    if (!trial.value("active", false))
        throw std::invalid_argument("The serving claim is inactive");

    json catalog = read_catalog(root);
    catalog["generation"] = intent["generation"];
    catalog["lessons"][request.at("lesson_id").get<std::string>()] = cap.name;
    save_json_atomic(root / "catalog.json", catalog);

    json result = {
        {"status", "admitted"},
        {"lesson_id", request.at("lesson_id")},
        {"capability", cap.name},
        {"verifier_version", cap.version},
        {"graph_id", cap.graph_id},
        {"source_id", source},
        {"claim_id", trial.at("claim_id")},
        {"evidence_id", trial.at("evidence_id")},
        {"teacher_id", reply.at("id")},
        {"teacher_identity", reply.at("teacher_identity")},
        {"usage", reply.at("usage")},
        {"checks", checks},
        {"code_bytes", blob.size()},
        {"observation_sha256", obs_hash},
        {"generation", catalog.at("generation")},
    };
    save_json_atomic(job / "result.json", result);
    if (::unlink((root / "installing.json").c_str()) != 0 && errno != ENOENT)
        throw OsError(errno, "Cannot remove installing.json");
    fsync_dir(root);
    return result;
}

std::optional<json> recover_with_store(const fs::path &store_dir, anpm_store *store) {
    fs::path root = store_dir / kPortableRoot;
    fs::path pending = root / "installing.json";
    if (!fs::is_regular_file(pending)) return std::nullopt;
    FileLock lock(root / "publish.lock");
    if (!fs::is_regular_file(pending)) return std::nullopt;
    return commit_intent(store_dir, store, read_json_file(pending));
}

json publish_lesson(const fs::path &store_dir, anpm_store *store, const json &request,
                    const json &observation) {
    CapabilityInfo cap = require_capability(request.at("capability").get<std::string>());
    fs::path root = store_dir / kPortableRoot;
    std::string lesson_id = request.at("lesson_id").get<std::string>();
    fs::path job = job_dir(root, lesson_id);

    Bytes blob;
    try {
        auto [compiled, checks] = run_proof(cap, observation);
        (void)checks;
        blob = std::move(compiled);
    } catch (const OsError &) {
        throw;
    } catch (const std::exception &exc) {
        json result = {
            {"status", "withheld"},
            {"lesson_id", lesson_id},
            {"capability", cap.name},
            {"reason", exc.what()},
            {"teacher_identity", request.at("teacher_identity")},
            {"observation_sha256", id_of(observation)},
        };
        save_json_atomic(job / "result.json", result);
        return result;
    }

    FileLock lock(root / "publish.lock");
    fs::path pending = root / "installing.json";
    if (fs::is_regular_file(pending))
        commit_intent(store_dir, store, read_json_file(pending));
    if (fs::is_regular_file(job / "result.json"))
        return read_json_file(job / "result.json");

    json catalog = read_catalog(root);
    const json &expected = request.at("expected_generation");
    if (!expected.is_null() && expected != catalog.at("generation")) {
        json result = {
            {"status", "withheld"},
            {"lesson_id", lesson_id},
            {"capability", cap.name},
            {"reason", "Stale ANPM generation"},
        };
        save_json_atomic(job / "result.json", result);
        return result;
    }

    auto prior = store_lookup_execution_cpp(store, cap.contract);
    std::string source = id_of(json::array({
        cap.graph_id,
        cap.version,
        observation.at("receipt").at("teacher_identity"),
        observation.at("proposal"),
    }));
    if (prior.has_value()) {
        json candidate = json::array({source, to_hex(blob.data(), blob.size())});
        json present = prior->contains("program") ? (*prior)["program"] : json(nullptr);
        if (!agrees_program(cap.contract, present, candidate)) {
            json result = {
                {"status", "withheld"},
                {"lesson_id", lesson_id},
                {"capability", cap.name},
                {"reason", "An independently admitted program already occupies this contract"},
            };
            save_json_atomic(job / "result.json", result);
            return result;
        }
    }

    int64_t next_gen = catalog.at("generation").get<int64_t>() + 1;
    json intent = {
        {"lesson_id", lesson_id},
        {"observation_sha256", id_of(observation)},
        {"generation", next_gen},
    };
    save_json_atomic(pending, intent);
    return commit_intent(store_dir, store, intent);
}

json build_feedback_messages(const fs::path &root, const CapabilityInfo &cap,
                             const std::string &previous_id, const json &identity) {
    fs::path previous = job_dir(root, previous_id);
    if (!fs::is_regular_file(previous / "result.json") ||
        !fs::is_regular_file(previous / "request.json") ||
        !fs::is_regular_file(previous / "observation.json")) {
        throw std::invalid_argument(
            "Revision needs a withheld proposal for this capability and teacher");
    }
    json result = read_json_file(previous / "result.json");
    json request = read_json_file(previous / "request.json");
    if (result.value("status", "") != "withheld" ||
        !result.contains("observation_sha256") || !result["observation_sha256"].is_string() ||
        result["observation_sha256"].get_ref<const std::string &>().empty() ||
        request.value("teacher_identity", json(nullptr)) != identity ||
        request.value("capability", "") != cap.name) {
        throw std::invalid_argument(
            "Revision needs a withheld proposal for this capability and teacher");
    }
    json observation = read_json_file(previous / "observation.json");
    if (id_of(observation) != result["observation_sha256"].get<std::string>())
        throw std::invalid_argument("Prior proposal does not match its recorded observation");

    std::string examples;
    for (size_t i = 0; i < cap.teaching_examples.size(); ++i) {
        if (i) examples += ' ';
        examples += cap.teaching_examples[i];
    }
    std::string diag = cap.has_diagnose ? cap.diagnose_fn(observation.at("proposal")) : "";
    std::string user_text =
        "The local verifier withheld that proposal. Diagnostic: " + result.value("reason", "") +
        ". Revise the implementation under the original contract. Respect its list of allowed operations. " +
        examples + " " + diag;

    return json::array({
        json{{"role", "assistant"}, {"content", observation.at("proposal").dump()}},
        json{{"role", "user"}, {"content", user_text}},
    });
}

struct ExternalInput {
    json proposal;
    json receipt;
};

struct TeacherInput {
    json identity;
    anpm_portable_teacher_cb cb = nullptr;
    void *ctx = nullptr;
};

json run_lesson(const fs::path &store_dir, anpm_store *store, const std::string &capability,
                const std::string &lesson_id, const json &expected_generation,
                const ExternalInput *external, const TeacherInput *teacher,
                const std::optional<std::string> &revise) {
    CapabilityInfo cap = require_capability(capability);
    if (!expected_generation.is_null()) {
        int64_t gen = 0;
        if (!is_strict_nonneg_int(expected_generation, gen))
            throw std::invalid_argument("Expected generation must be a nonnegative integer");
    }
    fs::path root = store_dir / kPortableRoot;
    fs::path job = job_dir(root, lesson_id);

    FileLock job_lock(job / "job.lock");
    std::string origin = external ? "external_submission" : "configured_teacher";
    fs::path request_file = job / "request.json";
    json request;

    if (fs::is_regular_file(request_file)) {
        request = read_json_file(request_file);
        json req_rev = request.contains("revision_of") ? request["revision_of"] : json(nullptr);
        json want_rev = revise.has_value() ? json(*revise) : json(nullptr);
        if (request.value("capability", "") != capability ||
            request.value("verifier_version", "") != cap.version ||
            request.value("graph_id", "") != cap.graph_id ||
            request.value("origin", "") != origin ||
            request.value("expected_generation", json(nullptr)) != expected_generation ||
            req_rev != want_rev) {
            throw std::invalid_argument("The lesson ID already names a different request");
        }
        if (external) {
            json incoming =
                normalize_observation(external->proposal, external->receipt, request.at("teacher_identity"));
            if (fs::is_regular_file(job / "observation.json") &&
                read_json_file(job / "observation.json") != incoming) {
                throw std::invalid_argument(
                    "The lesson ID already has a different teacher observation");
            }
        }
        if (fs::is_regular_file(job / "result.json")) {
            recover_with_store(store_dir, store);
            return read_json_file(job / "result.json");
        }
    } else {
        json identity;
        if (external) {
            if (!external->receipt.is_object())
                throw std::invalid_argument("The teacher receipt must be an object");
            identity = external->receipt.contains("teacher_identity")
                           ? external->receipt["teacher_identity"]
                           : json(nullptr);
            normalize_observation(external->proposal, external->receipt, identity);
        } else {
            if (!teacher || !teacher->cb)
                throw std::invalid_argument("Teacher callback is required");
            identity = teacher->identity;
            if (!identity.is_object())
                throw std::invalid_argument("Teacher identity requires a named model");
            for (const char *k : {"adapter", "model"}) {
                auto it = identity.find(k);
                if (it == identity.end() || !it->is_string() ||
                    !has_non_space(it->get_ref<const std::string &>()))
                    throw std::invalid_argument("Teacher identity requires a named model");
            }
        }

        std::string in_ports, out_ports;
        for (size_t i = 0; i < cap.inputs.size(); ++i) {
            if (i) in_ports += ", ";
            in_ports += cap.inputs[i];
        }
        for (size_t i = 0; i < cap.outputs.size(); ++i) {
            if (i) out_ports += ", ";
            out_ports += cap.outputs[i];
        }
        json messages = json::array({
            json{{"role", "system"}, {"content", kGuide}},
            json{{"role", "user"},
                 {"content", cap.instruction + "\nInput ports: " + in_ports +
                                 "\nOutput ports in order: " + out_ports}},
        });

        request = {
            {"protocol", "anpm.teaching.v1"},
            {"capability", cap.name},
            {"lesson_id", lesson_id},
            {"verifier_version", cap.version},
            {"origin", origin},
            {"graph_id", cap.graph_id},
            {"teacher_identity", identity},
            {"expected_generation", expected_generation},
            {"messages", std::move(messages)},
        };
        if (revise.has_value()) {
            if (*revise == lesson_id)
                throw std::invalid_argument("A revision must have a new lesson ID");
            json fb = build_feedback_messages(root, cap, *revise, identity);
            for (auto &m : fb) request["messages"].push_back(std::move(m));
            request["revision_of"] = *revise;
            if (cap.revision_schema.has_value()) {
                request["proposal_schema"] = *cap.revision_schema;
                request["messages"].back()["content"] =
                    request["messages"].back()["content"].get<std::string>() + "\n" +
                    cap.revision_instruction;
            }
        }
        save_json_atomic(request_file, request);
    }

    fs::path observed = job / "observation.json";
    json observation;
    if (fs::is_regular_file(observed)) {
        observation = read_json_file(observed);
    } else {
        if (external) {
            observation =
                normalize_observation(external->proposal, external->receipt, request.at("teacher_identity"));
            save_json_atomic(observed, observation);
        } else {
            if (!teacher || !teacher->cb)
                throw std::invalid_argument("Teacher callback is required");
            if (teacher->identity != request.at("teacher_identity"))
                throw std::invalid_argument("The pending lesson belongs to another teacher");
            check_ram_headroom_if_enabled();
            const json &schema = request.contains("proposal_schema")
                                     ? request["proposal_schema"]
                                     : cap.proposal_schema;
            std::string msgs_str = request.at("messages").dump();
            std::string schema_str = schema.dump();
            char *receipt_raw = nullptr;
            int rc = teacher->cb(msgs_str.c_str(), schema_str.c_str(), 1536, teacher->ctx, &receipt_raw);
            if (rc != 1 || !receipt_raw) {
                std::free(receipt_raw);
                throw std::runtime_error("Teacher callback failed to produce a lesson receipt");
            }
            std::string receipt_str(receipt_raw);
            std::free(receipt_raw);
            json receipt = strict_json_parse(receipt_str);
            if (!receipt.is_object())
                throw std::invalid_argument("The teacher receipt must be an object");
            json proposal;
            if (receipt.contains("structured") && !receipt["structured"].is_null()) {
                proposal = receipt["structured"];
            } else if (receipt.contains("answer") && receipt["answer"].is_string()) {
                proposal = strict_json_parse(receipt["answer"].get_ref<const std::string &>());
            } else {
                throw std::invalid_argument("Structured teacher response was empty or incomplete");
            }
            observation = normalize_observation(proposal, receipt, request.at("teacher_identity"));
            save_json_atomic(observed, observation);
            check_ram_headroom_if_enabled();
        }
    }

    check_ram_headroom_if_enabled();
    return publish_lesson(store_dir, store, request, observation);
}

} // namespace

json describe_cpp(const fs::path &store_dir) {
    StoreGuard store(store_dir, 0);
    recover_with_store(store_dir, store.handle);
    json catalog = read_catalog(store_dir / kPortableRoot);
    json capabilities = json::array();
    for (const auto &cap : get_registry_ordered()) {
        auto row = store_lookup_execution_cpp(store.handle, cap.contract);
        bool active = false;
        if (row.has_value() && row->contains("program") && (*row)["program"].is_array() &&
            !(*row)["program"].empty() && (*row)["program"][0].is_string()) {
            std::string src = (*row)["program"][0].get<std::string>();
            json st = claims_status_cpp(store_dir, cap.claim_domain, cap.graph_id, src);
            active = st.value("active", false);
        }
        json desc = cap.description();
        desc["installed"] = active;
        capabilities.push_back(std::move(desc));
    }
    return json{
        {"protocol", "anpm.teaching.v1"},
        {"guide", kGuide},
        {"generation", catalog.at("generation")},
        {"operations", json::array({"describe", "train", "teach", "submit", "result", "ask", "export", "import"})},
        {"capabilities", std::move(capabilities)},
        {"lessons", catalog.at("lessons")},
    };
}

std::optional<json> recover_cpp(const fs::path &store_dir) {
    StoreGuard store(store_dir, 0);
    return recover_with_store(store_dir, store.handle);
}

json get_result_cpp(const fs::path &store_dir, const std::string &lesson_id) {
    fs::path folder = job_dir(store_dir / kPortableRoot, lesson_id);
    if (fs::is_regular_file(folder / "result.json"))
        return read_json_file(folder / "result.json");
    if (fs::is_regular_file(folder / "request.json")) {
        std::string st = fs::is_regular_file(folder / "observation.json") ? "observed" : "pending";
        return json{{"status", st}, {"lesson_id", lesson_id}};
    }
    return json{{"status", "unknown"}, {"lesson_id", lesson_id}};
}

bool verify_installed_cpp(const fs::path &store_dir, const std::string &lesson_id) {
    StoreGuard store(store_dir, 0);
    fs::path root = store_dir / kPortableRoot;
    fs::path job = job_dir(root, lesson_id);
    json request = read_json_file(job / "request.json");
    json obs = read_json_file(job / "observation.json");
    json result = read_json_file(job / "result.json");
    CapabilityInfo cap = require_capability(request.at("capability").get<std::string>());

    const json &reply = obs.at("receipt");
    normalize_observation(obs.at("proposal"), reply, request.at("teacher_identity"));
    auto [blob, checks] = run_proof(cap, obs);

    std::string source = id_of(
        json::array({cap.graph_id, cap.version, reply.at("teacher_identity"), obs.at("proposal")}));
    auto record = store_lookup_cpp(store.handle, cap.contract);
    json trial = claims_status_cpp(store_dir, cap.claim_domain, cap.graph_id, source);
    std::string obs_hash = id_of(obs);

    json proof = {
        {"domain", cap.claim_domain},
        {"relation", cap.graph_id},
        {"source_id", source},
        {"teacher_id", reply.at("id")},
        {"checks", checks},
        {"challenge", nullptr},
        {"evidence", {{"verifier", cap.version}, {"observation", obs_hash}}},
    };
    std::string witness = id_of(proof);
    fs::path witness_path =
        store_dir / "teaching-v1" / "claims" / trial.at("claim_id").get<std::string>() /
        (witness + ".json");
    bool ev_id_matches = !result.contains("evidence_id") || result["evidence_id"] == witness;
    if (!ev_id_matches || !fs::is_regular_file(witness_path) || read_json_file(witness_path) != proof) {
        throw std::invalid_argument(
            "Independent teacher witness does not match the observed proposal");
    }

    json catalog = read_catalog(root);
    bool catalog_ok = catalog.is_object() && catalog.contains("lessons") &&
                      catalog["lessons"].is_object() &&
                      catalog["lessons"].value(lesson_id, "") == cap.name;

    json candidate_prog = json::array({source, to_hex(blob.data(), blob.size())});
    bool ok = request.value("lesson_id", "") == lesson_id &&
              request.value("verifier_version", "") == cap.version &&
              request.value("graph_id", "") == cap.graph_id &&
              result.value("status", "") == "admitted" &&
              result.value("lesson_id", "") == lesson_id &&
              result.value("capability", "") == cap.name &&
              result.value("verifier_version", "") == cap.version &&
              result.value("graph_id", "") == cap.graph_id &&
              result.value("source_id", "") == source &&
              result.value("claim_id", "") == trial.at("claim_id").get<std::string>() &&
              result.contains("teacher_id") && result["teacher_id"] == reply.at("id") &&
              result.contains("teacher_identity") &&
              result["teacher_identity"] == reply.at("teacher_identity") &&
              result.contains("checks") && result["checks"] == checks &&
              result.value("observation_sha256", "") == obs_hash &&
              trial.value("active", false) && record.has_value() &&
              record->contains("program") &&
              agrees_program(cap.contract, (*record)["program"], candidate_prog) &&
              record->contains("provenance") && (*record)["provenance"].is_object() &&
              (*record)["provenance"].value("teacher_identity", json(nullptr)) ==
                  reply.at("teacher_identity") &&
              catalog_ok;

    if (!ok) {
        throw std::invalid_argument(
            "Installed program, teaching receipt and active verifier do not agree");
    }
    return true;
}

json submit_lesson_cpp(const fs::path &store_dir, const json &submit_obj) {
    if (!submit_obj.is_object())
        throw std::invalid_argument("Submission must be a JSON object");
    if (!submit_obj.contains("capability") || !submit_obj["capability"].is_string())
        throw std::invalid_argument("Invalid capability name");
    if (!submit_obj.contains("lesson_id") || !submit_obj["lesson_id"].is_string())
        throw std::invalid_argument("Invalid portable lesson ID");
    if (!submit_obj.contains("proposal") || !submit_obj.contains("receipt"))
        throw std::invalid_argument("Submission requires proposal and receipt");

    std::string capability = submit_obj["capability"].get<std::string>();
    std::string lesson_id = submit_obj["lesson_id"].get<std::string>();
    json expected_gen = submit_obj.contains("expected_generation")
                            ? submit_obj["expected_generation"]
                            : json(nullptr);
    ExternalInput ext{submit_obj["proposal"], submit_obj["receipt"]};
    StoreGuard store(store_dir, 0);
    return run_lesson(store_dir, store.handle, capability, lesson_id, expected_gen, &ext, nullptr,
                      std::nullopt);
}

json teach_capability_cpp(const fs::path &store_dir, const json &req_obj,
                          anpm_portable_teacher_cb teacher_cb, void *ctx) {
    if (!req_obj.is_object())
        throw std::invalid_argument("Teach request must be a JSON object");
    if (!req_obj.contains("capability") || !req_obj["capability"].is_string())
        throw std::invalid_argument("Invalid capability name");
    if (!req_obj.contains("lesson_id") || !req_obj["lesson_id"].is_string())
        throw std::invalid_argument("Invalid portable lesson ID");
    if (!req_obj.contains("teacher_identity") || !req_obj["teacher_identity"].is_object())
        throw std::invalid_argument("Teacher identity requires a named model");

    std::string capability = req_obj["capability"].get<std::string>();
    std::string lesson_id = req_obj["lesson_id"].get<std::string>();
    json expected_gen = req_obj.contains("expected_generation")
                            ? req_obj["expected_generation"]
                            : json(nullptr);

    std::optional<std::string> initial_revise;
    if (auto rit = req_obj.find("revise"); rit != req_obj.end() && !rit->is_null()) {
        if (!rit->is_string())
            throw std::invalid_argument("Invalid revision lesson ID");
        initial_revise = rit->get<std::string>();
    }

    int64_t attempts = initial_revise.has_value() ? 1 : 3;
    if (auto ait = req_obj.find("attempts"); ait != req_obj.end() && !ait->is_null()) {
        if (!is_strict_nonneg_int(*ait, attempts) || attempts < 1 || attempts > 8)
            throw std::invalid_argument("Training allows one to eight attempts");
    }

    fs::path root = store_dir / kPortableRoot;
    if (attempts > 1)
        job_dir(root, lesson_id + "-r" + std::to_string(attempts));

    TeacherInput teacher{req_obj["teacher_identity"], teacher_cb, ctx};
    StoreGuard store(store_dir, 0);
    json history = json::array();
    for (int64_t attempt = 1; attempt <= attempts; ++attempt) {
        std::string key = (attempt == 1) ? lesson_id : (lesson_id + "-r" + std::to_string(attempt));
        std::optional<std::string> rev =
            (attempt == 1) ? initial_revise
                           : std::optional<std::string>(
                                 history.back().at("lesson_id").get<std::string>());
        json res = run_lesson(store_dir, store.handle, capability, key, expected_gen, nullptr,
                              &teacher, rev);
        history.push_back(res);
        bool has_obs = res.contains("observation_sha256") && res["observation_sha256"].is_string() &&
                       !res["observation_sha256"].get_ref<const std::string &>().empty();
        if (res.value("status", "") != "withheld" || !has_obs) break;
    }
    return json{
        {"status", history.back().at("status")},
        {"result", history.back()},
        {"attempts", history},
    };
}

} // namespace anpm::portable_detail

extern "C" {

using namespace anpm::portable_detail;

void anpm_portable_set_record_trial_hook(anpm_portable_trial_hook_cb hook, void *ctx) {
    std::lock_guard g(g_trial_hook_mu);
    g_trial_hook = hook;
    g_trial_hook_ctx = ctx;
}

int anpm_portable_describe(const char *store_path, char **json_out) {
    clear_error();
    try {
        if (!store_path || !json_out) throw std::invalid_argument("Null argument");
        json res = describe_cpp(expand_and_resolve(store_path));
        *json_out = dup_string(res.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_portable_recover(const char *store_path, char **json_out) {
    clear_error();
    try {
        if (!store_path) throw std::invalid_argument("Null argument");
        auto res = recover_cpp(expand_and_resolve(store_path));
        if (!res.has_value()) {
            if (json_out) *json_out = nullptr;
            return 0;
        }
        if (json_out) *json_out = dup_string(res->dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_portable_get_result(const char *store_path, const char *lesson_id,
                             char **json_out) {
    clear_error();
    try {
        if (!store_path || !lesson_id || !json_out) throw std::invalid_argument("Null argument");
        json res = get_result_cpp(expand_and_resolve(store_path), lesson_id);
        *json_out = dup_string(res.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_portable_verify_installed(const char *store_path, const char *lesson_id) {
    clear_error();
    try {
        if (!store_path || !lesson_id) throw std::invalid_argument("Null argument");
        return verify_installed_cpp(expand_and_resolve(store_path), lesson_id) ? 1 : -1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_portable_submit_lesson(const char *store_path, const char *submit_json,
                                char **json_out) {
    clear_error();
    try {
        if (!store_path || !submit_json || !json_out) throw std::invalid_argument("Null argument");
        json submit_obj = strict_json_parse(submit_json);
        json res = submit_lesson_cpp(expand_and_resolve(store_path), submit_obj);
        *json_out = dup_string(res.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_portable_teach_capability(const char *store_path, const char *req_json,
                                   anpm_portable_teacher_cb teacher_cb, void *ctx,
                                   char **json_out) {
    clear_error();
    try {
        if (!store_path || !req_json || !json_out) throw std::invalid_argument("Null argument");
        json req_obj = strict_json_parse(req_json);
        json res = teach_capability_cpp(expand_and_resolve(store_path), req_obj, teacher_cb, ctx);
        *json_out = dup_string(res.dump());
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
