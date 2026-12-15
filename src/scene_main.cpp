// Native desktop and batch entry point. The teacher is only contacted on
// explicit bypass or an enabled miss. Compilation and rendering are isolated.
#include "scene_revision.hpp"
#include "anpm/graph_codec.h"
#include "anpm/grounded.h"
#include "anpm/ram_guard.h"
#include "anpm/scene_qualification.h"
#include "anpm/transport.h"
#include "anpm/workers.h"
#include <openssl/evp.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <signal.h>
#include <unistd.h>
#include <iostream>
#include <memory>
#include <cstdlib>
#include <charconv>

namespace anpm::scene {
using namespace std;
namespace {
string env(const char *k, const string &fallback = "") {
    auto *v = getenv(k);
    return v && *v ? v : fallback;
}
string default_store() {
    return env("ANPM_CHECKPOINT_DIR",
               env("XDG_STATE_HOME", env("HOME") + "/.local/state") + "/anpm/pathways");
}
string b64(const string &hex) {
    require(hex.size() % 2 == 0, "Invalid ASG1 buffer");
    string raw(hex.size() / 2, 0);
    for (size_t i = 0; i < raw.size(); ++i) {
        unsigned x = 0;
        auto *s = hex.data() + 2 * i;
        require(from_chars(s, s + 2, x, 16).ptr == s + 2, "Invalid ASG1 byte");
        raw[i] = char(x);
    }
    string out(4 * ((raw.size() + 2) / 3) + 1, 0);
    int n = EVP_EncodeBlock((unsigned char *)out.data(), (const unsigned char *)raw.data(), int(raw.size()));
    require(n > 0, "Encoding failed");
    out.resize(n);
    return out;
}
string module(const string &answer) {
    require(answer.size() <= 131072, "Module exceeds 128 KiB");
    const auto a = answer.find_first_not_of(" \t\r\n");
    require(a != string::npos, "No visible answer from the teacher");
    if (answer.substr(a, 3) != "```")
        return answer;
    auto b = answer.find('\n', a);
    auto e = answer.find_last_not_of(" \t\r\n");
    require(b != string::npos && e > b + 3 && answer.find("```", b) == e - 2,
            "Expected one complete JavaScript fence");
    string f = answer.substr(a + 3, b - a - 3);
    if (!f.empty() && f.back() == '\r')
        f.pop_back();
    require(f == "javascript" || f == "js" || f == "mjs" || f.empty(), "Expected a JavaScript module");
    return answer.substr(b + 1, e - b - 3);
}
struct Store {
    anpm_store *ptr = nullptr;
    explicit Store(const string &p) {
        if (!p.empty()) {
            ptr = anpm_store_open(p.c_str(), 256u << 20, "always", 1, nullptr, nullptr);
            require(ptr, "Unable to open ANPM scene store");
        }
    }
    ~Store() {
        if (ptr)
            anpm_store_close(ptr);
    }
    Store(const Store &) = delete;
};
json qualify(anpm_store *db, const string &path, json req, const string &action) {
    req["action"] = action;
    char *raw = nullptr;
    int rc = anpm_scene_qualify(db, path.c_str(), req.dump().c_str(), &raw);
    unique_ptr<char, decltype(&anpm_grounded_free)> holder(raw, anpm_grounded_free);
    require(raw, "Qualification unavailable");
    auto r = json::parse(raw);
    require(rc == 1, r.value("reason", "Scene lesson withheld"));
    return r;
}
json lesson(Session &s, Renderer &renderer, const fs::path &out, const string &prompt, const json &receipt,
            const json &report, string &program) {
    auto started = Clock::now();
    json learned = {{"decision", "withheld"}, {"teacher_request_id", receipt.at("teacher_request_id")}};
    try {
        Store db(s.store);
        auto compiled = lower(renderer.parse(file(out / "scene.mjs", 32768)));
        auto &info = compiled.at("info");
        json request = {{"prompt", prompt},
                        {"original", out.string()},
                        {"receipt", receipt},
                        {"renderer", report},
                        {"program", {{"asg1_hex", compiled.at("asg1_hex")}}},
                        {"can_check_link", true}};
        auto prepared = qualify(db.ptr, s.store, request, "prepare");
        Scratch scratch;
        save(scratch.dir / "scene.mjs", prepared.at("module").get<string>());
        auto check = renderer.render(scratch.dir, s.width, s.height);
        request["reconstruction"] = check;
        request["rebuilt"] = scratch.dir.string();
        learned.update(qualify(db.ptr, s.store, request, "validate"));
        learned["validation_render_ms"] = check.at("sandbox").at("wall_ms");
        try {
            auto link = teach(s.store, prompt, compiled, receipt, renderer, out);
            if (link.is_object()) {
                request["connection"] = link;
                learned["scene_connection"] = link;
            }
        } catch (const exception &e) {
            learned["scene_connection"] = {{"decision", "withheld"}, {"reason", e.what()}};
        }
        auto admitted = qualify(db.ptr, s.store, request, "admit");
        learned.update(admitted);
        learned["decision"] = "admitted";
        learned["nodes"] = info.at("nodes").size();
        learned["edges"] = info.at("edges").size();
        learned["editable_ports"] = admitted.at("binding").at("ports");
        program = b64(compiled.at("asg1_hex"));
        write(out / "scene-graph.json", info);
    } catch (const exception &e) {
        learned["reason"] = e.what();
    }
    learned["elapsed_ms"] = ms(started);
    write(out / "learning.json", learned);
    return learned;
}
void feedback(const Session &s, const string &prompt, json &receipt, const json &learned,
              const string &program) {
    const auto start = Clock::now();
    json result;
    char *raw = nullptr;
    try {
        json observation = {{"prompt", prompt}, {"inference", receipt}, {"learning", learned}};
        if (!program.empty())
            observation["teacher_program_b64"] = program;
        if (receipt.contains("scene") && receipt["scene"].contains("prior_scene_ids"))
            observation["candidate_ids"] = receipt["scene"]["prior_scene_ids"];
        if (s.previous.is_object() && s.previous["graph_id"].is_string())
            observation["parent_scene"] = {{"revision", s.previous},
                                           {"prompt", file(s.parent / "prompt.txt", 16384)}};
        bool unanswered = receipt.contains("teacher_issue");
        auto rc = unanswered
                      ? anpm_unanswered_enqueue(s.store.c_str(),
                                                json{{"kind", "scene"},
                                                     {"request_id", receipt.at("request_id")},
                                                     {"prompt", prompt},
                                                     {"reason", receipt.at("teacher_issue")}}
                                                    .dump()
                                                    .c_str(),
                                                &raw)
                      : anpm_router_cycle_enqueue_scene(s.store.c_str(), observation.dump().c_str(), 0, &raw);
        require(rc == 1 && raw,
                anpm_workers_last_error() ? anpm_workers_last_error() : "Feedback unavailable");
        result = json::parse(raw);
    } catch (const exception &e) {
        result = {{"decision", "unavailable"}, {"reason", e.what()}};
    }
    if (raw) {
        if (receipt.contains("teacher_issue"))
            anpm_transport_free(raw);
        else
            anpm_workers_free(raw);
    }
    if (result.value("decision", "") != "disabled") {
        result["enqueue_ms"] = ms(start);
        receipt["router_feedback"] = result;
    }
}
json lookup(const Session &s, const string &prompt, const string &request, bool local) {
    json spec = {{"prompt", prompt},
                 {"submitted_prompt", request},
                 {"width", s.width},
                 {"height", s.height},
                 {"require_local", local}};
    if (!s.cid.empty() && !s.parent.empty())
        spec["revision"] = json::array({s.parent.string(), s.cid});
    char *raw = nullptr;
    int code = anpm_scene_bridge_handle(s.store.c_str(), spec.dump().c_str(), &raw);
    unique_ptr<char, decltype(&anpm_grounded_free)> holder(raw, anpm_grounded_free);
    if (code < 0 || !raw)
        throw runtime_error(anpm_grounded_last_error() ? anpm_grounded_last_error() : "Scene lookup failed");
    return json::parse(raw);
}
} // namespace
json ask(const string &text, json budget, bool code) {
    char *guard = nullptr;
    int safe = anpm_ram_require_headroom(10, 1, &guard);
    unique_ptr<char, decltype(&anpm_store_free)> hold(guard, anpm_store_free);
    require(safe == 1, guard ? guard : "RAM headroom unavailable");
    json req = {{"prompt", text},
                {"mode", "control"},
                {"namespace", "scene"},
                {"pieces", false},
                {"save", false},
                {"fit_context", true},
                {"budget_ceiling", budget},
                {"max_tokens", budget},
                {"messages",
                 json::array({{{"role", "system"}, {"content", "Follow the user's instructions carefully."}},
                              {{"role", "user"}, {"content", text}}})}};
    if (code)
        req["assistant_prefix"] = "\n";
    char *raw = nullptr;
    int rc = anpm_native_ask(req.dump().c_str(), nullptr, nullptr, &raw);
    unique_ptr<char, decltype(&anpm_transport_free)> result(raw, anpm_transport_free);
    if (rc != 1 || !raw)
        throw runtime_error(anpm_transport_last_error() ? anpm_transport_last_error()
                                                        : "Teacher unavailable");
    return json::parse(raw);
}

struct Options {
    Session s;
    Renderer renderer;
    string prompt, mode;
    fs::path out, verify;
    json budget = nullptr;
    bool source_only = false;
    Options(int argc, char **argv) {
        s.store = default_store();
        for (int i = 1; i < argc; ++i) {
            string flag = argv[i];
            if (flag == "--source-only") {
                source_only = true;
                continue;
            }
            require(++i < argc, "Missing value for " + flag);
            string v = argv[i];
            auto number = [&]() {
                int n = 0;
                auto [p, ec] = from_chars(v.data(), v.data() + v.size(), n);
                require(ec == errc{} && p == v.data() + v.size() && n > 0, "Positive integer required");
                return n;
            };
            if (flag == "--mode")
                mode = v;
            else if (flag == "--prompt")
                prompt = v;
            else if (flag == "--out")
                out = fs::absolute(v);
            else if (flag == "--conversation-id")
                s.cid = v;
            else if (flag == "--parent-run")
                s.parent = fs::absolute(v);
            else if (flag == "--store")
                s.store = fs::absolute(v).string();
            else if (flag == "--width")
                s.width = number();
            else if (flag == "--height")
                s.height = number();
            else if (flag == "--max-tokens")
                budget = number();
            else if (flag == "--backend")
                renderer.backend = v;
            else if (flag == "--verify-module")
                verify = v;
            else
                throw invalid_argument("Unknown scene argument " + flag);
        }
        require(!out.empty() && s.cid.size() <= 128, "Missing output or invalid session");
        require(renderer.backend == "software" || renderer.backend == "hardware",
                "Invalid rendering backend");
        if (verify.empty())
            require(mode == "anpm-only" || mode == "anpm-enabled" || mode == "inkling-only",
                    "Select an inference mode");
        else
            require(mode.empty() && prompt.empty(), "Module validation is offline only");
        (void)template_scene(verify.empty() ? prompt : "verify", s.width, s.height);
        require(fs::create_directories(out), "Refusing to overwrite an existing run");
    }
    int check_module() {
        auto source = file(verify, 32768);
        save(out / "scene.mjs", source);
        renderer.render(out, s.width, s.height);
        auto data = lower(renderer.parse(source));
        auto next = out / "reconstructed";
        fs::create_directory(next);
        save(next / "scene.mjs", data.at("module").get<string>());
        renderer.render(next, s.width, s.height);
        auto original = hash(file(out / "scene.png", 16 << 20));
        auto compiled = hash(file(next / "scene.png", 16 << 20));
        json result = {{"source_id", data.at("source_id")},
                       {"nodes", data.at("info").at("nodes").size()},
                       {"graph_bytes", data.at("asg1_hex").get<string>().size() / 2},
                       {"original", original},
                       {"reconstructed", compiled},
                       {"pixel_identical", original == compiled}};
        write(out / "verification.json", result);
        cout << result.dump() << endl;
        require(original == compiled, "Reconstructed PNG differs");
        return 0;
    }
    int run() {
        if (!verify.empty())
            return check_module();
        auto start = Clock::now();
        auto request = template_scene(prompt, s.width, s.height);
        json receipt = {{"mode", mode},
                        {"width", s.width},
                        {"height", s.height},
                        {"request_id", id()},
                        {"prompt_positions", 0},
                        {"decode_positions", 0},
                        {"teacher_request_id", nullptr},
                        {"engine_route", "deferred"},
                        {"implementation", "native-scene-v2"},
                        {"status", "deferred"},
                        {"route", "ANPM deferred"}};
        save(out / "prompt.txt", prompt);
        json learned = nullptr;
        string program;
        auto save_receipt = [&]() { write(out / "inference.json", receipt); };
        auto tally = [&]() {
            if (s.probes.empty())
                return;
            long long p = 0, d = 0;
            for (auto &t : s.probes) {
                if (t.at("prompt_positions").is_number_integer())
                    p += t.at("prompt_positions").get<int>();
                if (t.at("decode_positions").is_number_integer())
                    d += t.at("decode_positions").get<int>();
            }
            receipt["teacher_probes"] = s.probes;
            receipt["prompt_positions"] = p;
            receipt["decode_positions"] = d;
        };
        auto defer = [&](const string &why) {
            receipt["reason"] = why;
            receipt["wall_ms"] = ms(start);
            tally();
            if (!s.probes.empty())
                receipt["route"] = "ANPM + Inkling deferred";
            if (mode == "inkling-only")
                receipt["route"] = "Inkling control deferred";
            save_receipt();
            cout << receipt.at("route") << " · " << why << endl;
            return 2;
        };
        auto finish = [&]() {
            if (mode == "anpm-enabled" && receipt.value("teacher_attempted", false))
                feedback(s, prompt, receipt, learned, program);
            save_receipt();
        };
        try {
            auto intent = anpm_scene_edit_intent(prompt.c_str(), nullptr);
            require(intent >= 0, "Could not validate edit intent");
            bool edit = intent == 1;
            json run = json::object();
            string answer;
            if (edit) {
                try {
                    s.read();
                    if (mode == "inkling-only") {
                        auto original = file(s.parent / "scene.mjs", 128 << 10);
                        require(hash(original) == s.previous.at("module_sha256").get<string>(),
                                "Parent source changed");
                        request = template_scene(prompt + "\nEdit this source. Preserve everything else.\n" +
                                                     original,
                                                 s.width, s.height);
                    } else {
                        Store db(s.store);
                        run = s.edit(db.ptr, prompt, mode == "anpm-enabled");
                    }
                } catch (const exception &e) {
                    return defer(e.what());
                }
            } else if (mode != "inkling-only") {
                run = lookup(s, prompt, request, mode == "anpm-only");
                if (!s.parent.empty() && !s.cid.empty())
                    try {
                        s.read();
                    } catch (...) {
                        s.previous = nullptr;
                    }
            }
            save(out / "request.txt", request);
            for (auto key : {"scene", "stages", "reason", "scene_edit", "scene_connection"})
                if (run.contains(key))
                    receipt[key] = run[key];
            if (run.value("route", "") == "moc") {
                answer = run.at("answer");
                receipt["engine_route"] = "moc";
                receipt["route"] = "ANPM only";
                if (s.review.is_object()) {
                    tally();
                    receipt.update({{"route", "ANPM + Inkling"},
                                    {"engine_route", "hybrid"},
                                    {"admission", "teacher-assisted"},
                                    {"teacher_request_id", s.review.at("teacher_id")},
                                    {"finish_reason", s.review.at("teacher_finish")}});
                }
            } else if (mode == "anpm-only" || (edit && mode != "inkling-only"))
                return defer(run.value("reason", "No verified scene"));
            else {
                receipt["route"] = mode == "inkling-only" ? "Inkling only" : "ANPM → Inkling fallback";
                receipt["engine_route"] = "inkling";
                receipt["teacher_attempted"] = true;
                auto response = ask(request, budget, true);
                receipt["teacher_request_id"] = response.at("id");
                receipt["prompt_positions"] = response.at("prompt_rows");
                receipt["decode_positions"] = response.at("decode_rows");
                for (auto key :
                     {"finish_reason", "engine_timings", "assistant_prefix", "token_budget", "max_tokens"})
                    if (response.contains(key))
                        receipt[key] = response.at(key);
                if (response["rendered_prompt"].is_string())
                    save(out / "templated-prompt.txt", response["rendered_prompt"]);
                if (response["completion_suffix"].is_string())
                    save(out / "completion.txt", response["completion_suffix"]);
                require(response["finish_reason"] != "limit" && response["finish_reason"] != "length",
                        "Teacher exhausted the context budget");
                answer = response.at("answer");
            }
            save(out / "answer.txt", answer);
            auto source = module(answer);
            save(out / "scene.mjs", source);
            receipt["status"] = "generated";
            receipt["module_sha256"] = hash(source);
            receipt["wall_ms"] = ms(start);
            receipt["extraction"] = answer == source ? "verbatim" : "single Markdown fence removed";
            save_receipt();
            if (!source_only) {
                auto report = renderer.render(out, s.width, s.height);
                if (receipt.at("engine_route") == "inkling" && mode == "anpm-enabled")
                    learned = lesson(s, renderer, out, prompt, receipt, report, program);
                if (!s.cid.empty()) {
                    Store db(mode == "inkling-only" ? "" : s.store);
                    s.seal(db.ptr, out, receipt, learned);
                    if (s.review.is_object()) {
                        save_receipt();
                        s.review.update({{"request_id", receipt.at("request_id")},
                                         {"child_path", out.string()},
                                         {"child_revision", receipt.at("scene_revision")}});
                        char *raw = nullptr;
                        int rc = anpm_router_cycle_enqueue_scene(
                            s.store.c_str(), json{{"preservation_review", s.review}}.dump().c_str(), 0, &raw);
                        unique_ptr<char, decltype(&anpm_workers_free)> hold(raw, anpm_workers_free);
                        if (rc == 1 && raw)
                            receipt["router_feedback"] = json::parse(raw);
                        else
                            receipt["router_feedback"] = {{"decision", "unavailable"},
                                                          {"reason", anpm_workers_last_error()
                                                                         ? anpm_workers_last_error()
                                                                         : "Review queue unavailable"}};
                    }
                }
            }
            finish();
            cout << receipt.at("route") << " · " << receipt.at("wall_ms") << " ms · " << out << endl;
            return 0;
        } catch (const exception &e) {
            receipt["status"] = "failed";
            receipt["error"] = e.what();
            if (!receipt.contains("wall_ms"))
                receipt["wall_ms"] = ms(start);
            if (receipt.value("teacher_attempted", false) && !receipt.contains("module_sha256"))
                receipt["teacher_issue"] = e.what();
            finish();
            throw;
        }
    }
};
int entry(int argc, char **argv) {
    if (argc == 2 && string(argv[1]) == "--check") {
        require(module("```js\npass\n```") == "pass\n" && b64("4869") == "SGk=", "Contract self-test failed");
        bool refused = false;
        try {
            pack(json::array({{{"op", "danger"}, {"args", json::array()}}}));
        } catch (...) {
            refused = true;
        }
        require(refused, "Unexpected operation accepted");
        require(anpm_scene_edit_intent("Make it blue.", nullptr) == 1, "Edit bridge failure");
        return 0;
    }
    if (argc == 2 && string(argv[1]) == "--self-test") {
        auto result = Renderer().invoke("self-test", "", "software");
        cout << result.dump() << endl;
        return result.at("ok") == true ? 0 : 1;
    }
    return Options(argc, argv).run();
}
} // namespace anpm::scene
int main(int argc, char **argv) {
    ::umask(0077);
    ::signal(SIGPIPE, SIG_IGN);
    try {
        return anpm::scene::entry(argc, argv);
    } catch (const std::exception &e) {
        std::cerr << "Scene request failed: " << e.what() << '\n';
        return 1;
    }
}
