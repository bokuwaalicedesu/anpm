// Stream prepared training stimuli only. User content is data, never shell text.
// A window is admitted for teaching only after verifying its frozen review and
// recovering the exact public interleaving at its predecessor's boundary.
#include "anpm/engine.h"
#include "anpm/graph_codec.h"
#include "anpm/ram_guard.h"
#include "anpm/store.h"
#include "anpm/transport.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <deque>
#include <fcntl.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <nlohmann/json.hpp>
#include <openssl/sha.h>
#include <set>
#include <string>
#include <sys/file.h>
#include <sys/wait.h>
#include <thread>
#include <unistd.h>
#include <vector>
#include <zlib.h>

using J = nlohmann::json;
using namespace std;
namespace fs = filesystem;
namespace {
void need(bool ok, const string &why) {
    if (!ok)
        throw runtime_error(why);
}
struct Hash {
    SHA256_CTX h{};
    Hash() { SHA256_Init(&h); }
    void add(string_view v) { SHA256_Update(&h, v.data(), v.size()); }
    string hex() {
        unsigned char bytes[SHA256_DIGEST_LENGTH];
        SHA256_Final(bytes, &h);
        string result;
        constexpr char digits[] = "0123456789abcdef";
        for (auto c : bytes) {
            result += digits[c >> 4];
            result += digits[c & 15];
        }
        return result;
    }
};
string digest(string_view s) {
    Hash h;
    h.add(s);
    return h.hex();
}
string file_hash(const fs::path &file) {
    ifstream f(file, ios::binary);
    need(f.good(), "Cannot hash " + file.string());
    Hash h;
    array<char, 131072> buffer;
    while (f.read(buffer.data(), buffer.size()) || f.gcount())
        h.add({buffer.data(), size_t(f.gcount())});
    need(f.eof(), "Reading source bytes failed");
    return h.hex();
}
string read_file(const fs::path &file) {
    need(!fs::is_symlink(file) && fs::is_regular_file(file) &&
             fs::file_size(file) <= 16 * 1024 * 1024,
         "Missing or oversized input " + file.string());
    ifstream f(file, ios::binary);
    need(f.good(), "Cannot read " + file.string());
    return {istreambuf_iterator<char>(f), {}};
}
J ram() {
    char *p = nullptr;
    int ok = anpm_ram_require_headroom(10, 1, &p);
    unique_ptr<char, decltype(&anpm_store_free)> hold(p, anpm_store_free);
    need(ok == 1, p ? string(p) : "RAM probe failed");
    return J::parse(p);
}
struct Stream {
    string kind;
    fs::path folder;
    deque<J> pieces;
    gzFile reader = nullptr;
    size_t pos = 0;
    string path;
    J meta;
    ~Stream() {
        if (reader)
            gzclose(reader);
    }
    bool next(J &record) {
        for (;;) {
            if (!reader) {
                if (pieces.empty())
                    return false;
                meta = pieces.front();
                pieces.pop_front();
                auto &s = meta.at("shards").at("train");
                path = s.at("path").get<string>();
                auto full = folder / path;
                need(fs::is_regular_file(full) && !fs::is_symlink(full) &&
                         fs::canonical(full).parent_path() == folder / "train",
                     "Unexpected training shard path");
                need(fs::file_size(full) == s.at("bytes") &&
                         file_hash(full) == s.at("sha256").get<string>(),
                     "Training shard changed " + path);
                reader = gzopen(full.c_str(), "rb");
                need(reader, "Cannot open compressed source");
                pos = 0;
            }
            string line;
            array<char, 4096> block;
            while (gzgets(reader, block.data(), block.size())) {
                line += block.data();
                need(line.size() <= 128 * 1024, "Record length limit");
                if (!line.empty() && line.back() == '\n')
                    break;
            }
            if (line.empty()) {
                need(gzeof(reader) && pos == meta.at("shards").at("train").at("rows"),
                     "Shard has unexpected number of rows");
                auto rc = gzclose(reader);
                reader = nullptr;
                need(rc == Z_OK, "Damaged gzip trailer");
                continue;
            }
            ++pos;
            need(line.back() == '\n', "Truncated record");
            auto row = J::parse(line);
            auto p = row.at("prompt").get<string>();
            need(row.at("source") == kind && !p.empty() && p.find('\0') == string::npos,
                 "Source mismatch");
            record = {
                {"id", row.at("id")}, {"source_component", kind},
                {"shard", path},      {"source_row", row.at("row")},
                {"prompt", p},        {"messages", J::array({{{"role", "user"}, {"content", p}}})}};
            return true;
        }
    }
};
J window(const fs::path &prepared, const J &plan) {
    auto first = plan.at("start").get<int>(), end = plan.at("through").get<int>();
    auto folder = fs::canonical(prepared);
    auto raw = read_file(folder / "manifest.json");
    need(digest(raw) == plan.at("manifest_sha256").get<string>(), "Corpus manifest changed");
    auto m = J::parse(raw);
    need(m.at("schema") == "anpm.phase3.stimuli.v1" && first > 1 && first <= end &&
             end - first < 64 && end <= m.at("splits").at("train").get<int>(),
         "Bad stream bounds");
    map<string, Stream> streams;
    for (auto &info : m.at("sources")) {
        string name = info.at("source").at("component");
        auto &stream = streams[name];
        stream.kind = name;
        stream.folder = folder;
        stream.pieces.push_back(info);
    }
    deque<Stream *> active;
    for (auto &[_, s] : streams)
        active.push_back(&s);
    J examples = J::array();
    int i = 0;
    while (i < end) {
        need(!active.empty(), "Source exhausted");
        auto *s = active.front();
        active.pop_front();
        J row;
        if (!s->next(row))
            continue;
        active.push_back(s);
        ++i;
        if (i == first - 1)
            need(row.at("id") == plan.at("previous_id"), "Wrong preceding row");
        if (i < first)
            continue;
        J provenance = {{"ordinal", i},
                        {"id", row.at("id")},
                        {"component", s->kind},
                        {"shard", s->path},
                        {"source_row", row.at("source_row")},
                        {"source", s->meta.at("source")},
                        {"shard_sha256", s->meta.at("shards").at("train").at("sha256")},
                        {"prompt_sha256", digest(row.at("prompt").get<string>())}};
        examples.push_back({{"provenance", provenance}, {"example", row}});
    }
    return examples;
}
} // namespace

namespace {
void save_once(const fs::path &path, const J &data) {
    string body = data.dump(2) + "\n";
    if (fs::exists(path)) {
        need(read_file(path) == body, "Existing freeze differs: " + path.string());
        return;
    }
    auto tmp = path.string() + ".tmp.XXXXXX";
    int out = mkstemp(tmp.data());
    need(out >= 0, "Cannot stage result");
    struct Cleanup {
        int fd;
        const string &temp;
        ~Cleanup() {
            ::close(fd);
            ::unlink(temp.c_str());
        }
    } done{out, tmp};
    for (size_t pos = 0; pos < body.size();) {
        auto n = ::write(out, body.data() + pos, body.size() - pos);
        if (n < 0 && errno == EINTR)
            continue;
        need(n > 0, "Cannot stage complete result");
        pos += n;
    }
    need(fsync(out) == 0 && ::link(tmp.c_str(), path.c_str()) == 0, "Cannot commit result");
    int dir = ::open(path.parent_path().c_str(), O_DIRECTORY | O_RDONLY);
    need(dir >= 0, "Missing result directory");
    int status = fsync(dir);
    close(dir);
    need(!status, "Result sync failed");
}
J snapshot(const fs::path &dir) {
    J contents = J::object();
    int apm = 0, live = 0, acl = 0;
    for (auto &item : fs::recursive_directory_iterator(dir)) {
        need(!item.is_symlink(), "Study snapshot cannot contain links");
        if (!item.is_regular_file())
            continue;
        auto name = item.path().filename().string();
        if (item.path().extension() == ".apm") {
            ++apm;
            if (item.path().parent_path() == dir)
                ++live;
        } else if (item.path().extension() == ".acl")
            ++acl;
        else if (name != "active.lsm" && name != "model.bin")
            continue;
        contents[fs::relative(item.path(), dir).string()] = file_hash(item.path());
    }
    return {{"path", dir.string()},   {"records", apm},
            {"active_records", live}, {"nested_records", apm - live},
            {"links", acl},           {"serving_sha256", digest(contents.dump())}};
}
J score(const fs::path &store, const J &batch) {
    J result = {{"batch", digest(batch.dump())},
                {"store", snapshot(store)},
                {"cases", J::array()},
                {"ram", ram()}};
    int ordinal = batch.at("offset").get<int>();
    string opt =
        J{{"read_only", true}, {"save", false}, {"offline", true}, {"semantic_mode", "assist"}}
            .dump();
    for (const auto &e : batch.at("examples")) {
        ram();
        string prompt = e.at("prompt");
        char *raw = nullptr;
        auto start = chrono::steady_clock::now();
        int rc = anpm_engine_ask(store.c_str(), prompt.c_str(), opt.c_str(), nullptr, nullptr,
                                 nullptr, nullptr, &raw);
        auto wall = chrono::duration<double, milli>(chrono::steady_clock::now() - start).count();
        unique_ptr<char, decltype(&anpm_engine_free)> guard(raw, anpm_engine_free);
        need(rc == 1 && raw, "Offline engine invocation failed");
        auto run = J::parse(raw);
        need(run.at("foreground_teacher_calls").empty(), "Offline pass attempted teacher");
        J semantic =
            run.contains("semantic") && run["semantic"].is_object() ? run["semantic"] : J::object();
        auto answer = run.at("answer");
        auto action = semantic.value("decision", "");
        string route = run.at("route");
        J row = {{"ordinal", ++ordinal},
                 {"id", e.at("id")},
                 {"answer", answer},
                 {"wall_ms", wall},
                 {"semantic", action},
                 {"route", route},
                 {"forward_passes", semantic.value("forwards", 0)},
                 {"semantic_model", semantic.value("model_id", "")},
                 {"teacher_calls", 0},
                 {"admission", run.value("admission", J(nullptr))},
                 {"reason", run.value("reason", J(nullptr))},
                 {"status", answer.is_null() ? "unanswered"
                                             : action == "clarify" ? "clarify" : "local_output"}};
        row["semantic_reason"] = semantic.value("reason", J(nullptr));
        row["semantic_plan"] = semantic.value("plan", J(nullptr));
        row["roles"] = J::array();
        if (semantic.contains("graph") && semantic.at("graph").is_object())
            for (const auto &span : semantic.at("graph").value("mentions", J::array()))
                row["roles"].push_back(span.at("label"));
        result["cases"].push_back(row);
    }
    need(result["store"] == snapshot(store), "Serving records changed during offline pass");
    return result;
}
J receipts(const fs::path &store, const fs::path &out, const J &batch) {
    J jobs = J::array();
    int ordinal = batch.at("offset").get<int>();
    for (auto &e : batch.at("examples")) {
        auto row = J::parse(read_file(out / ("row-" + to_string(++ordinal) + ".json")));
        need(row.at("source_id") == e.at("id") && row.at("prompt") == e.at("prompt") &&
                 row.at("ordinal") == ordinal && row.at("answer").is_string() &&
                 !row.at("answer").get<string>().empty(),
             "Missing foreground evidence");
        auto work = row.at("router_feedback").at("id").get<string>();
        need(work.size() == 64 && work.find_first_not_of("0123456789abcdef") == string::npos,
             "Missing queue id");
        J saved;
        string location;
        for (auto part : {"done", "pending", "unanswered"}) {
            auto file = store / "router-teaching-v1" / part / (work + ".json");
            if (!fs::is_regular_file(file))
                continue;
            need(saved.is_null(), "Duplicate journal id");
            saved = J::parse(read_file(file));
            location = part;
        }
        need(saved.is_object() && saved.at("id") == work && saved.at("kind") == "request" &&
                 saved.at("prompt") == row.at("prompt") &&
                 saved.at("teacher_answer") == row.at("answer") &&
                 saved.at("teacher_id") == row.at("native_request"),
             "Teacher answer and observation disagree");
        jobs.push_back({{"ordinal", ordinal},
                        {"source_id", row.at("source_id")},
                        {"id", work},
                        {"journal", location},
                        {"teacher_id", row.at("native_request")},
                        {"decision", saved.value("decision", "pending")},
                        {"finish", row.at("finish")},
                        {"wall_ms", row.at("answer_ms")},
                        {"prompt_rows", row.at("prompt_rows")},
                        {"decode_rows", row.at("decode_rows")},
                        {"answer_sha256", digest(row.at("answer").get<string>())}});
    }
    return jobs;
}
int teach(const fs::path &trainer, const fs::path &store, const fs::path &study, const J &batch) {
    need(fs::is_regular_file(trainer) && trainer.filename() == "anpm-train" &&
             access(trainer.c_str(), X_OK) == 0,
         "Expected an explicit native anpm-train executable");
    setenv("ANPM_ROUTER_TEACHING", "manual", 1);
    setenv("ANPM_TEACHER_ADAPTER", "native", 1);
    setenv("ANPM_ROUTER_RESERVE_PERCENT", "10", 1);
    setenv("ANPM_AUTO_SLEEP", "off", 1);
    setenv("ANPM_CHECKPOINT_DIR", store.c_str(), 1);
    unsetenv("ANPM_RAM_GUARD_SKIP_HOST");
    auto out = study / "receipts";
    if (!fs::exists(out / "manifest.json")) {
        auto before = J::parse(read_file(study / "before.json"));
        need(before.at("store").at("serving_sha256") == snapshot(store).at("serving_sha256"),
             "Store changed after baseline");
        for (auto name : {"done", "pending", "unanswered", "prepared"}) {
            auto path = store / "router-teaching-v1" / name;
            need(!fs::exists(path) || fs::is_empty(path), "Use a dedicated empty teaching journal");
        }
    }
    vector<string> v = {trainer.string(),
                        "--store",
                        store.string(),
                        "--phase3-batch",
                        (study / "training.json").string(),
                        "--out",
                        out.string(),
                        "--queue-only",
                        "--allow-manual"};
    vector<const char *> argv;
    for (const auto &s : v)
        argv.push_back(s.c_str());
    int exit_code = 1;
    string name = (study / ("ram-" + to_string(getpid()) + ".json")).string();
    int rc = anpm_supervise_command_ex(argv.data(), argv.size(), name.c_str(), 0.5, 10, 1, nullptr,
                                       nullptr, &exit_code, nullptr);
    need(rc == 1, "Native RAM supervision failed");
    if (exit_code != 0)
        return exit_code;
    auto jobs = receipts(store, out, batch);
    save_once(study / "observations.json", jobs);
    return 0;
}
} // namespace
int main(int argc, char **argv) {
    try {
        need(argc >= 2,
             "anpm-phase3 freeze|before|teach|after|recheck --study PATH --prepared PATH "
             "--prior FILE --store DIR [--trainer FILE] [--trained DIR]");
        string stage = argv[1];
        map<string, fs::path> args;
        for (int i = 2; i < argc; i += 2)
            need(i + 1 < argc && args.emplace(argv[i], argv[i + 1]).second, "Malformed options");
        need(stage == "freeze" || stage == "before" || stage == "teach" || stage == "after" ||
                 stage == "recheck",
             "Unknown stage");
        auto study = fs::canonical(args.at("--study"));
        auto store = fs::canonical(args.at("--store"));
        need(read_file(store / ".phase3-copy") == "anpm.phase3.disposable.v1\n",
             "Use a marked disposable study store");
        need(!getenv("HOME") || store != fs::weakly_canonical(fs::path(getenv("HOME")) /
                                                              ".local/state/anpm/pathways"),
             "Never run on personal ANPM");
        int lock = open(study.c_str(), O_DIRECTORY | O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
        need(lock >= 0 && !flock(lock, LOCK_EX | LOCK_NB), "Concurrent study execution");
        ram();
        auto plan = J::parse(read_file(study / "reviewed.json"));
        auto prior = read_file(args.at("--prior"));
        need(plan.at("schema") == "anpm.reviewed-window.v1" &&
                 digest(prior) == plan.at("predecessor_sha256").get<string>(),
             "Changed prior window");
        auto previous = J::parse(prior);
        need(previous.at("offset").get<int>() + int(previous.at("examples").size()) + 1 ==
                     plan.at("start").get<int>() &&
                 previous.at("examples").back().at("id") == plan.at("previous_id"),
             "Gap or repeat at stream boundary");
        auto rows = window(args.at("--prepared"), plan);
        auto &selected = plan.at("selected");
        need(rows.size() == selected.size(), "Review count differs");
        J sources = J::array(), batch = {{"schema", "anpm.external-stimuli.v1"},
                                         {"split", "train"},
                                         {"eligible_for_training", true},
                                         {"teacher", "Inkling 2 Mini"},
                                         {"offset", plan.at("start").get<int>() - 1},
                                         {"examples", J::array()}};
        for (size_t i = 0; i < rows.size(); ++i) {
            auto &ref = rows[i].at("provenance");
            for (auto field : {"ordinal", "id", "prompt_sha256"})
                need(ref.at(field) == selected.at(i).at(field), "Unreviewed source or prompt");
            batch["examples"].push_back(rows[i].at("example"));
            sources.push_back(ref);
        }
        if (stage == "freeze") {
            save_once(study / "training.json", batch);
            save_once(study / "provenance.json", sources);
            cout << "Verified " << rows.size()
                 << " training prompts, no reference output or teacher calls.\n";
            return 0;
        }
        need(read_file(study / "training.json") == batch.dump(2) + "\n" &&
                 read_file(study / "provenance.json") == sources.dump(2) + "\n",
             "Frozen stimuli changed");
        auto measure = [&](const fs::path &target, const fs::path &file) {
            if (fs::exists(file)) {
                auto prior_pass = J::parse(read_file(file));
                auto state = snapshot(target);
                need(prior_pass.at("store").at("path") == target.string() &&
                         prior_pass.at("batch") == digest(batch.dump()) &&
                         prior_pass.at("store").at("serving_sha256") == state.at("serving_sha256"),
                     "Existing measurement used a different snapshot or prompt set");
                return prior_pass;
            }
            auto pass = score(target, batch);
            save_once(file, pass);
            return pass;
        };
        if (stage == "before") {
            measure(store, study / "before.json");
            cout << "Offline baseline recorded\n";
            return 0;
        }
        auto baseline = J::parse(read_file(study / "before.json"));
        need(baseline.at("batch") == digest(batch.dump()), "Baseline does not match");
        auto target = store, output = study;
        if (stage == "recheck") {
            need(snapshot(store).at("serving_sha256") == baseline.at("store").at("serving_sha256"),
                 "Baseline copy differs from original");
            target = fs::canonical(args.at("--trained"));
            need(target != store && (!getenv("HOME") ||
                                     target != fs::weakly_canonical(fs::path(getenv("HOME")) /
                                                                    ".local/state/anpm/pathways")),
                 "Expected independent study replica");
            output = study / "checked";
            need(!fs::is_symlink(output), "Unexpected study link");
            fs::create_directory(output);
            baseline = measure(store, output / "before.json");
        } else {
            need(baseline.at("store").at("path") == store.string(), "Baseline store changed");
        }
        if (stage == "teach")
            return teach(fs::canonical(args.at("--trainer")), store, study, batch);
        auto jobs = receipts(target, study / "receipts", batch);
        auto source_jobs = J::parse(read_file(study / "observations.json"));
        for (size_t i = 0; i < jobs.size(); ++i)
            for (auto key : {"id", "source_id", "teacher_id", "answer_sha256"})
                need(jobs.at(i).at(key) == source_jobs.at(i).at(key), "Different teacher evidence");
        auto result = measure(target, output / "after.json");
        J pairs = J::array();
        for (size_t i = 0; i < rows.size(); ++i) {
            auto &left = baseline.at("cases").at(i), &right = result.at("cases").at(i);
            need(left.at("id") == right.at("id") && jobs[i].at("source_id") == right.at("id"),
                 "Pairing mismatch");
            pairs.push_back({{"ordinal", left.at("ordinal")},
                             {"before", left},
                             {"teacher", jobs[i]},
                             {"after", right}});
        }
        save_once(output / "pairs.json", pairs);
        save_once(study / "continuation.json",
                  {{"last", plan.at("through")},
                   {"previous_id", selected.back().at("id")},
                   {"start", plan.at("through").get<int>() + 1},
                   {"manifest_sha256", plan.at("manifest_sha256")},
                   {"predecessor_sha256", file_hash(study / "training.json")}});
        cout << "Paired " << rows.size() << " requests\n";
        return 0;
    } catch (const exception &e) {
        cerr << "anpm-phase3: " << e.what() << "\n";
        return 1;
    }
}
