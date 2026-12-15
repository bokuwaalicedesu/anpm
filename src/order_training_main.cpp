// Native counterpart of the original price-order experiment. The teacher only
// supplies a number or a clarification. Admitted graphs determine the label.
#include "anpm/graph_codec.h"
#include "anpm/order_lesson.h"
#include "anpm/ram_guard.h"
#include "anpm/retail.h"
#include "anpm/sleep.h"
#include "anpm/store.h"
#include "anpm/workers.h"
#include "transport_internal.hpp"
#include <algorithm>
#include <chrono>
#include <cctype>
#include <iomanip>
#include <fcntl.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <openssl/evp.h>
#include <set>
#include <sstream>
#include <sys/file.h>
#include <unistd.h>

namespace {
using namespace anpm::transport_detail;
namespace fs = std::filesystem;
using namespace std;
const char *policy =
    "Calculate the final USD price from the adjustments in the order specified by the user. "
    "If the order is unknown or not specified, reply only CLARIFY. Otherwise reply only with "
    "USD and the final amount to two decimals. Do not invent a missing order.";

struct MemoryStop : runtime_error {
    using runtime_error::runtime_error;
};
void check(bool ok, const string &why) {
    if (!ok)
        throw runtime_error(why);
}
void reserve() {
    char *raw = nullptr;
    int rc = anpm_ram_require_headroom(10, 1, &raw);
    unique_ptr<char, decltype(&anpm_store_free)> hold(raw, anpm_store_free);
    if (rc != 1) {
        throw MemoryStop(raw ? parse_strict_json(raw).at("message").get<string>()
                             : "Could not verify 10% RAM reserve.");
    }
}
string read_file(const fs::path &path) {
    check(fs::is_regular_file(path) && fs::file_size(path) <= 16u * 1024 * 1024,
          "Invalid file " + path.string());
    ifstream input(path, ios::binary);
    check(input.good(), "Cannot read " + path.string());
    return {istreambuf_iterator<char>(input), istreambuf_iterator<char>()};
}
void write_json(const fs::path &path, const json &document) {
    if (anpm_curriculum_write_durable(path.c_str(), document.dump().c_str()) != 1)
        throw runtime_error(anpm_workers_last_error());
}
struct LedgerLock {
    int fd;
    explicit LedgerLock(const fs::path &ledger)
        : fd(open((ledger / ".train.lock").c_str(), O_CREAT | O_RDWR | O_CLOEXEC, 0600)) {
        if (fd < 0 || flock(fd, LOCK_EX | LOCK_NB)) {
            if (fd >= 0)
                close(fd);
            throw runtime_error("Order training journal is busy or inaccessible");
        }
    }
    ~LedgerLock() { close(fd); }
};
string hash_model(const fs::path &file) {
    check(fs::is_regular_file(file) && file.extension() == ".gguf", "Invalid observer model");
    auto modified = fs::last_write_time(file);
    auto size = fs::file_size(file);
    ifstream in(file, ios::binary);
    unique_ptr<EVP_MD_CTX, decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(), EVP_MD_CTX_free);
    check(ctx && EVP_DigestInit_ex(ctx.get(), EVP_sha256(), nullptr) == 1, "SHA-256 unavailable");
    vector<char> block(1024 * 1024);
    uint64_t length = 0;
    while (in.read(block.data(), block.size()) || in.gcount() > 0) {
        check(EVP_DigestUpdate(ctx.get(), block.data(), in.gcount()) == 1, "Digest update failed");
        length += in.gcount();
    }
    check(length && in.eof() && length == size && fs::last_write_time(file) == modified,
          "Model changed while hashing");
    unsigned char digest[32];
    unsigned int n = 0;
    check(EVP_DigestFinal_ex(ctx.get(), digest, &n) == 1 && n == 32, "Digest finalization failed");
    ostringstream s;
    for (unsigned v : digest)
        s << hex << setfill('0') << setw(2) << v;
    return s.str();
}
json properties(const string &endpoint) {
    auto url = parse_url_strict(endpoint);
    check(url.scheme == "http" && is_loopback_host(url.host) && (url.path == "/" || url.path.empty()) &&
              !url.has_credentials && url.query.empty() && url.fragment.empty(),
          "Expected loopback observer URL");
    HttpRequest req;
    req.scheme = url.scheme;
    req.host = url.host;
    req.port = url.effective_port();
    req.path = "/props";
    req.explicit_port_in_host = url.explicit_port.has_value();
    req.method = "GET";
    req.timeout_s = 10;
    auto reply = http_exchange(req);
    check(reply.status == 200 && !reply.body_overflow, "Observer metadata unavailable");
    auto p = parse_strict_json(reply.body);
    check(p.value("anpm_runtime", "") == "inkling-observer-v1", "Expected ordinary Inkling observer");
    return p;
}
json observe(const json &lesson, const string &url, const char *instruction = policy) {
    string p = lesson.at("prompt");
    auto begin = chrono::steady_clock::now();
    auto r = native_ask_cpp({{"prompt", p},
                             {"mode", "control"},
                             {"namespace", "continual-composition"},
                             {"base_url", url},
                             {"messages", json::array({json{{"role", "system"}, {"content", instruction}},
                                                       json{{"role", "user"}, {"content", p}}})},
                             {"chat_kwargs", {{"anpm_clock_supplied", true}}},
                             {"max_tokens", 2048},
                             {"pieces", false},
                             {"save", false}},
                            nullptr, nullptr);
    check(r.at("native").at("route") == "inkling", "Unexpected teacher route");
    check(r.at("engine_timings").at("cache_n") == 0, "Teacher used its prompt cache");
    json result;
    for (const auto *key : {"id", "created_at", "route", "answer", "finish_reason", "prompt_rows",
                            "decode_rows", "engine_timings", "rendered_prompt"})
        result[key] = r.at(key);
    result["positions"] = r.at("prompt_rows").get<int64_t>() + r.at("decode_rows").get<int64_t>();
    result["prompt_ids_sha256"] = sha256_hex(dump_json_py_default(r["native"].at("prompt_ids"), true));
    json ids = json::array();
    for (const auto &t : r.at("tokens"))
        ids.push_back(t.at("token_id"));
    result["output_ids_sha256"] = sha256_hex(dump_json_py_default(ids, true));
    result["elapsed_ms"] = chrono::duration<double, milli>(chrono::steady_clock::now() - begin).count();
    return result;
}
json retail(int rc, char *&ptr) {
    unique_ptr<char, decltype(&anpm_retail_free)> hold(exchange(ptr, nullptr), anpm_retail_free);
    if (rc != 1 || !hold)
        throw runtime_error(anpm_retail_last_error());
    return parse_strict_json(hold.get());
}
json measure(const fs::path &store) {
    unique_ptr<anpm_store, decltype(&anpm_store_close)> h(
        anpm_store_open(store.c_str(), 256u << 20, "always", 1, nullptr, nullptr), anpm_store_close);
    char *ptr = nullptr;
    check(h && anpm_store_measure(h.get(), 0, &ptr) == 1, "Store accounting unavailable");
    unique_ptr<char, decltype(&anpm_store_free)> hold(ptr, anpm_store_free);
    return parse_strict_json(ptr);
}
json train(const fs::path &store, const fs::path &output, const fs::path &course, const string &url,
           const fs::path &replay) {
    reserve();
    auto raw = read_file(course);
    auto curriculum = parse_strict_json(raw);
    check(curriculum.at("schema") == "anpm.order-curriculum.v1", "Wrong order curriculum");
    const auto &lessons = curriculum.at("examples");
    auto journal = store / "curriculum" / "order-v1";
    ensure_dir_synced(journal);
    LedgerLock lock(journal);
    check(!fs::exists(output / "training.json"), "Choose a new output directory");
    ensure_dir_synced(output);
    auto before = measure(store);
    char *ptr = nullptr;
    auto totals = retail(anpm_order_verify_inputs(store.c_str(), lessons.dump().c_str(), &ptr), ptr);
    json identity, props;
    bool offline = !replay.empty();
    if (offline) {
        identity = parse_strict_json(read_file(replay)).at("source_teacher");
        check(identity.at("policy") == policy && identity.at("cache_prompt") == false,
              "Unexpected teacher policy in replay");
    } else {
        props = properties(url);
        identity = {{"model_sha256", hash_model(props.at("model_path").get<string>())},
                    {"engine", props.at("build_info")},
                    {"policy", policy},
                    {"temperature", 0},
                    {"seed", 42},
                    {"max_tokens", 2048},
                    {"cache_prompt", false}};
    }
    set<string> seen;
    json observations = json::array(), details = json::array();
    size_t new_calls = 0;
    int64_t positions = 0, current_positions = 0;
    for (size_t i = 0; i < lessons.size(); i++) {
        reserve();
        const auto &lesson = lessons[i];
        check(seen.insert(lesson.at("id")).second, "Duplicate lesson ID");
        auto key = sha256_hex(dump_json_ascii_compact(json{{"lesson", lesson}, {"teacher", identity}}));
        auto path = journal / (key + ".json");
        bool reused = fs::exists(path);
        json r;
        if (reused) {
            auto receipt = parse_strict_json(read_file(path));
            check(receipt.at("key") == key && receipt.at("lesson") == lesson &&
                      receipt.at("teacher") == identity,
                  "Mismatched durable teacher observation");
            r = receipt.at("response");
            if (receipt.contains("response_sha256"))
                check(receipt.at("response_sha256") == sha256_hex(r.dump()),
                      "Teacher response checksum mismatch");
        } else {
            check(!offline, "Offline replay requires every saved teacher receipt");
            r = observe(lesson, url);
            new_calls++;
        }
        int64_t pr = r.at("prompt_rows"), dr = r.at("decode_rows");
        check(r.at("route") == "inkling" && r.at("engine_timings").at("cache_n") == 0 && pr > 0 &&
                  dr >= 0 && pr < 1000000 && dr < 1000000 && r.at("positions") == pr + dr &&
                  r.at("id").is_string() && !r.at("id").get_ref<const string &>().empty(),
              "Unverified teacher receipt");
        if (!reused) {
            auto current = properties(url);
            check(current.at("model_path") == props.at("model_path") &&
                      current.at("build_info") == props.at("build_info"),
                  "Observer changed during the lesson");
            write_json(path, {{"key", key},
                              {"lesson", lesson},
                              {"teacher", identity},
                              {"response", r},
                              {"response_sha256", sha256_hex(r.dump())}});
            current_positions += pr + dr;
        }
        positions += pr + dr;
        observations.push_back(
            {{"prompt", lesson.at("prompt")}, {"teacher", r}, {"totals", totals.at(i)}});
        details.push_back({{"id", lesson.at("id")},
                           {"key", key},
                           {"teacher_request_id", r.at("id")},
                           {"elapsed_ms", r.at("elapsed_ms")},
                           {"positions", pr + dr},
                           {"answer", r.at("answer")},
                           {"candidate_totals", totals.at(i)},
                           {"reused", reused}});
    }
    reserve();
    json req = {{"rows", observations},
                {"require_both_directions", true},
                {"include_counts", true},
                {"training_sha256", sha256_hex(raw)}};
    auto trained = retail(anpm_learned_order_train(req.dump().c_str(), &ptr), ptr);
    auto rows = trained.at("cases");
    auto counts = trained.at("feature_counts");
    trained.erase("cases");
    trained.erase("feature_counts");
    int accepted = 0, abstain = 0, rejected = 0;
    for (size_t i = 0; i < rows.size(); i++) {
        rows[i].update(details.at(i));
        auto &label = rows[i].at("label");
        if (label == "forward" || label == "reverse")
            accepted++;
        else if (label == "abstain")
            abstain++;
        else
            rejected++;
    }
    reserve();
    auto checked = retail(anpm_order_verify_inputs(store.c_str(), lessons.dump().c_str(), &ptr), ptr);
    check(checked == totals, "Admitted pathways changed while teaching");
    write_json(output / "router.json", trained);
    json saved = {
        {"path", nullptr}, {"model_bytes", fs::file_size(output / "router.json")}, {"changed", false}};
    // Administrative offline replay is deliberately read-only with respect to learning.
    if (!offline) {
        anpm_learning_before_commit(store.c_str());
        saved = retail(anpm_order_checkpoint_save(store.c_str(), trained.dump().c_str(), &ptr), ptr);
        if (saved.at("changed").get<bool>())
            anpm_learning_committed(store.c_str(), "Order router updated",
                                    saved.at("path").get<string>().c_str());
    }
    json budget = {{"source", "Inkling totals checked against both admitted executions"},
                   {"examples", rows.size()},
                   {"accepted_labels", accepted},
                   {"abstained_labels", abstain},
                   {"rejected", rejected},
                   {"teacher_positions", positions},
                   {"new_teacher_calls", new_calls},
                   {"current_teacher_positions", current_positions},
                   {"learned_features", trained.at("features").size()}};
    json report = {{"schema", "anpm.order-training.v1"},
                   {"training", budget},
                   {"source_teacher", identity},
                   {"initial_memory", before},
                   {"final_memory", measure(store)},
                   {"active_checkpoint_updated", saved.at("changed")},
                   {"journal", journal.string()},
                   {"curriculum_path", fs::absolute(course).string()},
                   {"offline_replay", offline},
                   {"checkpoint", saved.at("path")},
                   {"version", trained.at("version")},
                   {"model_bytes", saved.at("model_bytes")},
                   {"lessons", rows},
                   {"feature_counts", counts}};
    write_json(output / "training.json", report);
    return budget;
}
// A desktop comparison is deliberately separate from learning. Every arm
// that needs Inkling gets a separate observer call. Only the second direct
// call is compared. Cache hits invalidate the measurement in observe().
json compare(const fs::path &store, const fs::path &output, const string &url,
             const string &mode, const string &panel, const string &prompt) {
    const bool bypass = mode == "inkling-only";
    check((mode == "compare" || bypass) && (panel == "order" || panel == "amount"),
          "Expected --mode compare|inkling-only and --panel order|amount");
    check(!prompt.empty() && prompt.size() <= 16384 && !output.empty() && (bypass || !store.empty()),
          "A comparison needs a prompt, a new output directory and an ANPM store unless bypassed");
    check(!fs::exists(output), "Choose a new comparison output directory");
    reserve();
    ensure_dir_synced(output);
    const char *answer_policy =
        "Give the final price as USD followed by the amount with two decimal places. "
        "Use one line. If information is missing, ask for clarification.";
    auto call = [&] {
        reserve();
        return observe({{"prompt", prompt}}, url, answer_policy);
    };
    json report = {{"schema", "anpm.order-comparison.v2"}, {"mode", mode}, {"panel", panel},
                   {"prompt", prompt}, {"policy", answer_policy}, {"status", "running"}};
    auto update = [&] { write_json(output / "run.json", report); };
    report["warmup"] = call();
    update();
    auto direct = call();
    report["inkling"] = direct;
    update();
    auto execute = [&](bool learned) {
        reserve();
        auto start = chrono::steady_clock::now();
        char *raw = nullptr;
        const auto run = learned ? anpm_learned_order_serve : anpm_money_serve;
        int rc = run(store.c_str(), prompt.c_str(), &raw);
        auto duration = [&] {
            return chrono::duration<double, milli>(chrono::steady_clock::now() - start).count();
        };
        double graph_ms = duration();
        auto g = rc == 0 ? json::object() : retail(rc, raw);
        bool accepted = g.value("accepted", false);
        auto fallback = accepted ? json(nullptr) : call();
        double total_ms = duration();
        string reason = g.contains("reason") && g["reason"].is_string() ? g["reason"].get<string>() : "";
        if (reason.empty())
            reason = accepted ? "The admitted pathways ran in the bound order." :
                                "The binder could not verify the complete request.";
        return json{{"route", accepted ? "ANPM only" : "ANPM → Inkling fallback"},
                    {"graph", g}, {"fallback", fallback}, {"accepted", accepted},
                    {"answer", accepted ? g.at("answer") : fallback.at("answer")},
                    {"reason", reason}, {"elapsed_ms", total_ms}, {"graph_ms", graph_ms},
                    {"positions", accepted ? json(0) : fallback.at("positions")}};
    };
    json result = {{"route", "ANPM bypassed"}, {"accepted", false}, {"answer", ""},
                   {"elapsed_ms", nullptr}, {"positions", nullptr}, {"graph", json::object()},
                   {"reason", "Inkling-only control. No pathway store was opened."}};
    if (!bypass) {
        report["grammar"] = execute(false);
        update();
        if (panel == "order") {
            report["learned"] = execute(true);
            result = report["learned"];
        } else {
            result = report["grammar"];
        }
    }
    auto g = result.at("graph");
    auto nodes = g.value("nodes", json::array());
    auto pathways = g.value("pathways", json::array());
    auto edges = g.value("edges", json::array());
    json bridges = json::array();
    for (auto &path : pathways) {
        string name = path.at("operation");
        bool word = true;
        for (char &ch : name) {
            if (ch == '_')
                ch = ' ';
            else if (word)
                ch = static_cast<char>(std::toupper(static_cast<unsigned char>(ch)));
            word = ch == ' ';
        }
        path["name"] = name;
        path["nodes"] = json::array();
        for (auto &node : nodes) {
            if (node.at("contract_id") == path.at("contract_id")) {
                if (!node.at("value").is_string())
                    node["value"] = node.at("value").dump();
                path["nodes"].push_back(node);
            }
        }
    }
    for (const auto &edge : edges)
        if (edge.value("kind", "") == "pathway")
            bridges.push_back(edge);
    auto asset = [&](const string &folder, const json &arm) {
        auto rel = fs::path("assets") / folder / "answer.txt";
        ensure_dir_synced((output / rel).parent_path());
        ofstream file(output / rel, ios::binary);
        file << arm.at("answer").get<string>() << '\n';
        file.close();
        check(!file.fail(), "Cannot save answer");
        return json::array({rel.string()});
    };
    json control = {{"route", "Inkling only"}, {"answer", direct.at("answer")},
                    {"elapsed_ms", direct.at("elapsed_ms")}, {"positions", direct.at("positions")},
                    {"assets", asset("inkling", direct)}};
    result["assets"] = bypass ? json::array() : asset("anpm", result);
    result.erase("graph");
    result.erase("fallback");
    json trace = {{"schema", "anpm.composed-request.v1"}, {"id", "custom"}, {"prompt", prompt},
                  {"inkling", control}, {"anpm", result}, {"pathways", pathways}, {"nodes", nodes},
                  {"edges", edges}, {"bridges", bridges}, {"output_policy", answer_policy},
                  {"plan_candidates", g.value("plan_candidates", json::array())},
                  {"timings_ms", g.value("timings_ms", json::object())}};
    if (!bypass && panel == "order") {
        const auto &old = report.at("grammar");
        asset("previous", old);
        trace["order_comparison"] = {{"previous_route", old.at("route")}, {"previous_ms", old.at("elapsed_ms")},
                                     {"previous_graph_ms", old.at("graph_ms")}, {"previous_reason", old.at("reason")},
                                     {"previous_answer", old.at("answer")}, {"learned_graph_ms", result.at("graph_ms")},
                                     {"decision", g.value("order_decision", json(nullptr))},
                                     {"reason", result.at("reason")}};
    }
    write_json(output / "composition-trace.json", trace);
    report["status"] = "complete";
    update();
    return {{"mode", mode}, {"panel", panel}, {"route", result.at("route")}, {"output", output.string()}};
}

} // namespace

int main(int argc, char **argv) {
    try {
        string endpoint = "http://127.0.0.1:18769";
        fs::path store, output, manifest, replay;
        string mode = "train", panel, prompt;
        for (int i = 1; i < argc; i++) {
            string option = argv[i];
            if (option == "--help") {
                cout << "anpm-order-training --store DIR --output DIR --curriculum FILE "
                        "[--endpoint LOCAL_URL | --offline-replay TRAINING_JSON]\n"
                        "anpm-order-training --mode compare|inkling-only --panel order|amount "
                        "--prompt TEXT --output DIR [--store DIR] [--endpoint LOCAL_URL]\n";
                return 0;
            }
            check(i + 1 < argc, "Missing option value");
            string value = argv[++i];
            if (option == "--store")
                store = value;
            else if (option == "--output")
                output = value;
            else if (option == "--curriculum")
                manifest = value;
            else if (option == "--mode")
                mode = value;
            else if (option == "--panel")
                panel = value;
            else if (option == "--prompt")
                prompt = value;
            else if (option == "--endpoint")
                endpoint = value;
            else if (option == "--offline-replay")
                replay = value;
            else
                throw runtime_error("Unknown option " + option);
        }
        if (mode != "train") {
            check(replay.empty() && manifest.empty(), "Do not mix comparison and teaching flags");
            cout << compare(store, output, endpoint, mode, panel, prompt).dump(2) << endl;
            return 0;
        }
        check(!store.empty() && !output.empty() && !manifest.empty(),
              "Missing --store, --output or --curriculum");
        cout << train(store, output, manifest, endpoint, replay).dump(2) << endl;
        return 0;
    } catch (const MemoryStop &e) {
        cerr << e.what() << endl;
        return 75;
    } catch (const exception &e) {
        cerr << e.what() << endl;
        return 1;
    }
}
