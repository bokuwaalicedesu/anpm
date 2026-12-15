#include "v2_cycle.hpp"
#include "anpm/links.h"
#include "anpm/lsm_training.hpp"
#include "v2_lessons.hpp"
#include "v2_quantities.hpp"
#include <cstdlib>
#include <memory>
namespace anpm::learning {
J acquire(Session &s, const sem::StoreHandle &store);
namespace {
using namespace std;
using Clock = chrono::steady_clock;
string model_path(const fs::path &p) {
    auto local = lsm::active_path(p.string());
    if (local.empty() && getenv("HOME"))
        local = string(getenv("HOME")) + "/.cache/anpm/semantic-v1/active.lsm";
    return local;
}
bool enabled(const fs::path &p) {
    return worker::router_policy(p.string()).mode != "off" &&
           worker::env_str("ANPM_SEMANTIC_TEACHING", "on") != "off";
}
void admit(const sem::StoreHandle &st, const J &candidate) {
    string tag = candidate.at("tag"), code = candidate.at("code");
    auto proof = candidate.at("proof");
    auto parent = root_key(tag), target = scale_key();
    auto existing = st.lookup(target);
    if (!existing)
        st.admit(target, scale_code(),
                 {{"source", "verified-dimension-product"}, {"proof", proof.at("trial_digest")}});
    else
        need(existing->at("program") == scale_code(), "Scaling contract conflict");
    existing = st.lookup(parent);
    if (!existing)
        st.admit(parent, J::array({code}), proof);
    else
        need(existing->at("program") == J::array({code}), "Verified root conflict");
    char *raw = nullptr;
    int rc =
        anpm_link_remember(st.path.c_str(), parent.dump().c_str(), "scale", target.dump().c_str(),
                           "rate_duration", "quantity", nullptr, nullptr, nullptr, &raw);
    anpm_store_free(raw);
    if (rc < 0 || anpm_link_resolve(st.path.c_str(), parent.dump().c_str(), "scale",
                                    target.dump().c_str(), "rate_duration", "quantity") != 1)
        throw runtime_error("Cannot verify admitted link");
}
J grade(const fs::path &path, const J &j) {
    auto start = Clock::now();
    auto home = path / "learning-v2";
    auto id = j.at("id").get<string>();
    auto last = lsm::model_id(model_path(path));
    J evt = {{"time", worker::utc_iso8601()},
             {"prompt", j.at("prompt")},
             {"subject", "Request"},
             {"gap", j.value("semantic_gap", "fallback")},
             {"decision", "withheld"},
             {"reason", "Unverified evidence"},
             {"contract_id", ""},
             {"previous", last},
             {"candidate", ""},
             {"examples", 0},
             {"calls", 0},
             {"prompt_positions", 0},
             {"decode_positions", 0},
             {"id", id},
             {"teacher_id", j.at("teacher_id")}};
    unique_ptr<Session> s;
    try {
        s = make_unique<Session>(path, j);
        sem::StoreHandle st(path.string());
        auto data = acquire(*s, st);
        for (auto k : {"gap", "subject", "contract_id"})
            evt[k] = data.at(k);
        headroom(path);
        worker::ensure_dir(home / "verified");
        worker::write_json_durable(home / "verified" / (id + ".json"), data);
        auto check = [&](const lsm::Predictor &predict) {
            J results = J::array();
            bool pass = true, unverified_answer = false;
            auto test = [&](const sem::StoreHandle &view, const string &p, const string &expected) {
                auto labels = predict(p);
                auto t = sem::semantic_request(view, p, {{"semantic_mode", "assist"}}, &labels);
                bool correct =
                    t.value("decision", "") == "execute" && t.value("answer", "") == expected;
                pass = pass && correct;
                results.push_back({{"input_sha256", worker::sha256_hex(p)},
                                   {"expected", expected},
                                   {"answer", t.value("answer", "")},
                                   {"decision", t.at("decision")},
                                   {"reason", t.value("reason", "")},
                                   {"pass", correct}});
            };
            if (data.contains("candidate")) {
                // Never write a proposed contract or link to the serving store during
                // validation.
                string scratch = (home / "trial.XXXXXX").string();
                if (!mkdtemp(scratch.data()))
                    throw runtime_error("Cannot create private verification store");
                struct Scratch {
                    fs::path p;
                    ~Scratch() {
                        std::error_code ec;
                        fs::remove_all(p, ec);
                    }
                } cleanup{scratch};
                sem::StoreHandle trial(scratch);
                admit(trial, data.at("candidate"));
                for (auto &negative : data.value("must_abstain", J::array())) {
                    string p = negative;
                    auto labels = predict(p);
                    auto checked =
                        sem::semantic_request(trial, p, {{"semantic_mode", "assist"}}, &labels);
                    bool ok = checked.value("decision", "") != "execute";
                    pass = pass && ok;
                    results.push_back({{"input_sha256", worker::sha256_hex(p)},
                                       {"expected", "withhold"},
                                       {"decision", checked.at("decision")},
                                       {"pass", ok}});
                }
                for (auto &row : data.at("rows")) {
                    string prompt = row.at("prompt");
                    Measures m(lsm::tokens(prompt));
                    if (m.times.empty())
                        continue;
                    auto code = data.at("candidate").at("code").get<string>();
                    test(trial, prompt,
                         to_string(fold(code, m.rates[0].value, m.rates[1].value) *
                                   m.times[0].value) +
                             " " + m.unit);
                }
            } else {
                test(st, j.at("prompt"), data.at("expected"));
            }
            for (auto &f : fs::directory_iterator(home / "events")) {
                if (f.path().extension() != ".json")
                    continue;
                auto event = worker::read_json_file(f.path());
                // A vocabulary update in one task can erase uncertainty in a
                // different task. A previously unresolved observation needs
                // independent verification before it can become an answer.
                if (event.value("decision", "") == "withheld" &&
                    event.value("gap", "") == "language_gap") {
                    string p = event.at("prompt");
                    if (p == j.at("prompt").get<string>() || any_of(data.at("rows").begin(), data.at("rows").end(),
                            [&](const J &row) { return row.at("prompt").get<string>() == p; }))
                        continue;
                    auto opts = J{{"semantic_mode", "assist"}, {"semantic_skip_fast", true}};
                    auto prior = lsm::predict(model_path(path), p);
                    auto before = sem::semantic_request(st, p, opts, &prior);
                    if (before.value("decision", "") == "execute")
                        continue;
                    auto labels = predict(p);
                    auto after = sem::semantic_request(st, p, opts, &labels);
                    bool ok = after.value("decision", "") != "execute";
                    unverified_answer |= !ok;
                    pass = pass && ok;
                    results.push_back({{"input_sha256", worker::sha256_hex(p)},
                                       {"expected", "unverified_language"},
                                       {"prior", before.at("decision")},
                                       {"decision", after.at("decision")}, {"pass", ok}});
                    continue;
                }
                if (event.value("decision", "") != "published")
                    continue;
                auto verified = worker::read_json_file(home / "verified" / f.path().filename());
                if (verified.contains("expected"))
                    test(st, event.at("prompt"), verified.at("expected"));
            }
            return J{{"pass", pass && !results.empty()}, {"rows", results},
                     {"unverified_answer", unverified_answer}};
        };
        auto fit = lsm::learn(path.string(), ANPM_LSM_DATA, data.at("rows"), check);

        worker::ensure_dir(home / "fits");
        worker::write_json_durable(home / "fits" / (id + ".json"), fit);
        evt["candidate"] = fit.value("candidate", "");
        evt["decision"] = fit.at("decision");
        evt["after_examples"] = fit.value("after_examples", 0);
        evt["reason"] = fit.value("reason", "Verified source and changed examples, retention "
                                            "and deployment checks passed.");
        if (fit.at("decision") == "published" || fit.at("decision") == "unchanged") {
            if (data.contains("candidate"))
                admit(st, data.at("candidate"));
            evt["examples"] = fit.value("after_examples", 0) - fit.value("before_examples", 0);
        }
    } catch (const Bad &e) {
        evt["decision"] = "withheld";
        evt["reason"] = e.what();
    } catch (const sem::Failure &e) {
        evt["decision"] = "withheld";
        evt["reason"] = e.reason;
    } catch (const std::length_error &e) {
        evt["decision"] = "withheld";
        evt["reason"] = e.what();
    } catch (const Paused &) {
        throw;
    } catch (const worker::LowMemoryError &e) {
        throw Paused(e.what());
    } catch (const exception &e) {
        evt["decision"] = "error";
        evt["reason"] = e.what();
    }
    if (s) {
        evt["proofs"] = s->proofs;
        evt["calls"] = s->calls;
        evt["prompt_positions"] = s->input;
        evt["decode_positions"] = s->output;
    }
    evt["model_id"] = lsm::model_id(model_path(path));
    evt["elapsed_ms"] = chrono::duration<double, milli>(Clock::now() - start).count();
    return evt;
}
} // namespace
J cycle(const fs::path &path, bool automatic, const string &only) {
    if (!enabled(path) || (automatic && worker::router_policy(path.string()).mode != "on"))
        return {{"decision", "disabled"}};
    auto queue = path / "router-teaching-v1", home = path / "learning-v2";
    J result = {{"decision", "idle"}, {"events", J::array()}};
    if (only.empty()) {
        auto side = path / "semantic-examples.v1";
        if (!fs::is_directory(side))
            return result;
        worker::ensure_dir(home);
        auto stamp = home / "worker-resume.json";
        auto revision = fs::last_write_time(side).time_since_epoch().count();
        if (fs::exists(stamp) && worker::read_json_file(stamp).at("revision") == revision)
            return result;
        headroom(path);
        auto fit = lsm::learn(path.string(), ANPM_LSM_DATA, J::array());
        worker::write_json_durable(stamp, {{"revision", revision}, {"fit", fit}});
        return fit;
    }
    vector<fs::path> pending;
    if (only == "*")
        pending = worker::router_pending_markers(queue);
    else if (only.size() == 64 && only.find_first_not_of("0123456789abcdef") == string::npos)
        pending.push_back(queue / "pending" / (only + ".json"));
    if (pending.empty())
        return result;
    worker::ensure_dir(home / "events");
    worker::FlockGuard guard;
    if (!guard.acquire(home / "cycle.lock", false))
        return {{"decision", "busy"}};
    for (auto &p : pending) {
        auto file = home / "events" / p.filename();
        if (fs::exists(file) || !fs::is_regular_file(p))
            continue;
        auto j = worker::read_json_file(p);
        if (j.value("kind", "") != "request" || j.value("image_present", false) ||
            j.value("teacher_finish", "") != "eos" || !j.contains("teacher_id") ||
            !j["teacher_id"].is_string() ||
            (j.value("teacher_adapter", "") == "native" &&
             j.at("teacher_id").get<string>().size() != 32) ||
            (j.value("teacher_adapter", "") == "http" && !j.contains("teacher_identity")) ||
            j.value("id", "") != p.stem().string() || p.stem().string().size() != 64 ||
            j.value("teacher_adapter", "") != worker::current_adapter_id() ||
            j.value("prompt", "").size() > 4096)
            continue;
        try {
            if (worker::sha256_hex(string("request\0", 8) + j.at("teacher_id").get<string>()) !=
                j.at("id").get<string>())
                continue;
            headroom(path);
            auto event = grade(path, j);
            worker::write_json_durable(file, event);
            result["events"].push_back(event);
            result["decision"] = "processed";
        } catch (const Paused &e) {
            result["decision"] = "paused";
            result["reason"] = e.what();
            break;
        }
        if (result["events"].size() >= (automatic ? 1u : 8u))
            break;
    }
    return result;
}
J status(const fs::path &path) {
    auto file = model_path(path);
    J r = {{"schema", "anpm.learning.v2"},
           {"enabled", enabled(path)},
           {"model_id", lsm::model_id(file)},
           {"model_bytes", fs::is_regular_file(file) ? fs::file_size(file) : 0},
           {"examples", 0},
           {"training_cost", {{"calls", 0}, {"prompt_positions", 0}, {"decode_positions", 0}}},
           {"last_update", J::object()},
           {"events", J::array()}};
    auto dir = path / "learning-v2/events";
    if (!fs::is_directory(dir))
        return r;
    auto &events = r["events"];
    for (auto &entry : fs::directory_iterator(dir)) {
        if (!entry.is_regular_file() || entry.path().extension() != ".json")
            continue;
        auto event = worker::read_json_file(entry.path());
        event.erase("proofs");
        for (auto key : {"calls", "prompt_positions", "decode_positions"})
            r["training_cost"][key] = r["training_cost"][key].get<int64_t>() + event.value(key, 0);
        events.push_back(event);
    }
    sort(events.begin(), events.end(),
         [](auto &a, auto &b) { return a.at("time") > b.at("time"); });
    if (!events.empty())
        r["last_update"] = events.at(0);
    for (auto &e : events)
        if ((e.at("decision") == "published" || e.at("decision") == "unchanged") &&
            e.contains("after_examples")) {
            r["examples"] = e.at("after_examples");
            break;
        }
    if (events.size() > 100)
        events.erase(events.begin() + 100, events.end());
    return r;
}
} // namespace anpm::learning
