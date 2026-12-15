#include <malloc.h>
#include "anpm/graph_codec.h"
#include "anpm/ram_guard.h"
#include "anpm/workers.h"
#include "lsm_internal.hpp"
#include "anpm/lsm_training.hpp"
#include <algorithm>
#include <chrono>
#include <fcntl.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <numeric>
#include <optional>
#include <random>
#include <set>
#include <sstream>
#include <sys/file.h>
#include <sys/resource.h>
#include <thread>
#include <unistd.h>

using namespace anpm::lsm;
namespace fs = std::filesystem;
namespace {
using Clock = std::chrono::steady_clock;
std::string read(const fs::path &p) {
    std::ifstream f(p, std::ios::binary);
    if (!f)
        throw std::runtime_error("Cannot load " + p.string());
    return {std::istreambuf_iterator<char>(f), {}};
}
struct FD {
    int fd;
    explicit FD(int f) : fd(f) {
        if (f < 0)
            throw std::runtime_error("File open failed");
    }
    ~FD() { close(fd); }
    FD(const FD &) = delete;
};
void publish(const fs::path &dest, const std::string &bytes) {
    auto dir = fs::absolute(dest).parent_path();
    fs::create_directories(dir);
    std::string path = (dir / ".lsm-XXXXXX").string();
    FD file(mkstemp(path.data()));
    struct Unlink {
        std::string &name;
        ~Unlink() { ::unlink(name.c_str()); }
    } cleanup{path};
    size_t pos = 0;
    while (pos < bytes.size()) {
        auto n = write(file.fd, bytes.data() + pos, bytes.size() - pos);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            throw std::runtime_error("Failed to write LSM");
        pos += n;
    }
    FD parent(open(dir.c_str(), O_RDONLY | O_DIRECTORY));
    if (fsync(file.fd) || rename(path.c_str(), dest.c_str()) || fsync(parent.fd))
        throw std::runtime_error("Failed to publish LSM");
}
struct Row {
    std::string text;
    Tokens tokens;
    std::vector<unsigned> labels;
    std::map<std::pair<size_t, size_t>, unsigned> links;
};
void derive_pairs(Row &row, const std::map<std::string, std::vector<size_t>> &types) {
    auto by_type = types;
    auto connect = [&](std::string l, std::string r, unsigned type) {
        const auto &left = by_type[l], &right = by_type[r];
        if (left.size() != right.size())
            return;
        for (size_t i = 0; i < left.size(); ++i)
            row.links[{left[i], right[i]}] = type;
    };
    connect("QTY", "ITEM", 1);
    connect("PRICE", "OWNER", 2);
    connect("ACTOR", "PLACING", 5);
    for (auto type : {"TARGET", "OWNER"})
        for (auto left : by_type[type])
            for (auto right : by_type["ITEM"]) {
                auto x = row.tokens[left].word, y = row.tokens[right].word;
                if (y == x || y == x + "s" ||
                    (x.ends_with("fe") && y == x.substr(0, x.size() - 2) + "ves"))
                    row.links[{left, right}] = std::string(type) == "TARGET" ? 4 : 3;
            }
}

// The annotations use explicit slots and authoritative, aligned pair order.
// Translation from repeated product mentions is performed only on annotated training data.
Row parse(const std::string &line, size_t variant) {
    static const Features objects = {"pen",  "pot", "kite", "lamp", "button", "cup", "plate", "book",
                                     "ring", "mug", "hat",  "sock", "chair",  "key", "card",  "bag"};
    static const Features counts = {
        "one",       "two",      "three",    "four",   "five",     "six",      "seven",   "eight",
        "nine",      "ten",      "eleven",   "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
        "seventeen", "eighteen", "nineteen", "twenty", "3",        "4",        "7",       "10",
        "6",         "2",        "5",        "8",      "9",        "15",       "12",      "18"};
    static const Features names = {"Kate", "Elio", "Sara", "Lars", "Ivo",   "Milo", "Nell", "Tess",
                                   "Jo",   "Wade", "Ray",  "Eve",  "Shane", "Rafi", "Drew", "Mona"};
    size_t v = variant, other = (v + 7) % 16;
    std::map<std::string, std::string> values = {{"@xs", objects[v % 16]},
                                                 {"@ys", objects[other]},
                                                 {"@x", objects[v % 16] + "s"},
                                                 {"@y", objects[other] + "s"},
                                                 {"@a", counts[v % 32]},
                                                 {"@b", counts[(v + 17) % 32]},
                                                 {"@total", "$" + std::to_string(35 + v * 3)},
                                                 {"@price", v % 2 ? "$3.50" : "$5"},
                                                 {"@p", names[v % 16]},
                                                 {"@q", names[other]}};
    Row row;
    std::map<size_t, std::pair<size_t, unsigned>> tags;
    size_t start = 0;
    for (;;) {
        size_t open = line.find('[', start);
        row.text += line.substr(start, open - start);
        if (open == std::string::npos)
            break;
        auto split = line.find(':', open + 1), end = line.find(']', split);
        if (end == std::string::npos)
            throw std::runtime_error("Malformed annotation");
        auto role = line.substr(split + 1, end - split - 1),
             text = line.substr(open + 1, split - open - 1);
        if (text.starts_with('@'))
            text = values.at(text);
        auto it = std::find(labels.begin(), labels.end(), role);
        if (it == labels.end())
            throw std::runtime_error("Unknown label: " + role);
        tags[row.text.size()] = {row.text.size() + text.size(), it - labels.begin()};
        row.text += text;
        start = end + 1;
    }
    row.tokens = tokenize(row.text);
    row.labels.resize(row.tokens.size());
    std::map<std::string, std::vector<size_t>> by_type;
    size_t seen = 0;
    for (size_t i = 0; i < row.tokens.size(); ++i) {
        auto it = tags.find(row.tokens[i].begin);
        if (it == tags.end())
            continue;
        if (it->second.first != row.tokens[i].end)
            throw std::runtime_error("Token misalignment: " + row.text);
        auto role = it->second.second;
        row.labels[i] = role;
        by_type[labels[role]].push_back(i);
        if (role == 12 || role == 13)
            by_type["PLACING"].push_back(i);
        ++seen;
    }
    if (seen != tags.size())
        throw std::runtime_error("Annotation outside tokens");
    derive_pairs(row, by_type);
    return row;
}
std::vector<Row> dataset(const std::string &input, bool expand) {
    std::istringstream lines(input);
    std::string line;
    std::set<std::string> seen;
    std::vector<Row> rows;
    size_t family = 0;
    while (std::getline(lines, line)) {
        if (line.empty() || line.starts_with('#'))
            continue;
        for (size_t k = 0; k < (expand ? 8 : 1); ++k) {
            auto row = parse(line, (family * 3 + 5 * k) % 32);
            if (seen.insert(row.text).second)
                rows.push_back(std::move(row));
        }
        ++family;
    }
    if (rows.empty())
        throw std::runtime_error("No labeled examples");
    return rows;
}
struct Example {
    Features f;
    unsigned label;
};
// Project an independently certified two-placing witness to token supervision. Predicate
// anchors are isolated by changing only the observed rank; the unassisted verifier supplies
// their direction. Ambiguous anchors never become trusted labels.
std::string align_example(const json &verified, const std::string &corpus) {
    if (verified.at("origin") != "verified_unassisted_replay" ||
        verified.at("offsets") != "utf8_bytes" || verified.at("schema") != "anpm.language-example.v1")
        throw std::runtime_error("No supported evidence");
    std::string prompt = verified.at("prompt");
    if (verified.at("source_sha256") != digest(prompt) ||
        prompt.find_first_of("[]\r\n") != std::string::npos)
        throw std::runtime_error("Unusable source text");
    const auto &facts = verified.at("facts"), &query = verified.at("query");
    if (facts.size() != 2 || facts[0].at("rank") == facts[1].at("rank") ||
        query.at("scope") != "event" || query.at("basis") != "official")
        throw std::runtime_error("Unsupported evidence scope");
    auto tokens = tokenize(prompt);
    std::map<size_t, std::string> tags;
    std::array<std::vector<size_t>, 2> predicates;
    for (size_t i = 0; i < 2; ++i) {
        const auto &fact = facts[i];
        if (fact.at("scope") != "event" || fact.at("basis") != "official")
            throw std::runtime_error("Unsupported fact scope");
        const auto &person = fact.at("entity"), &e = fact.at("evidence");
        for (size_t j = 0; j < tokens.size(); ++j) {
            auto &t = tokens[j];
            if (t.begin == person[0] && t.end == person[1])
                tags[j] = "ACTOR";
            else if (t.begin >= e[0] && t.end <= e[1])
                predicates[i].push_back(j);
        }
    }
    if (tags.size() != 2 || predicates[0].size() != predicates[1].size())
        throw std::runtime_error("Nonparallel predicates or entities");
    size_t contrast = 0;
    for (size_t k = 0; k < predicates[0].size(); ++k) {
        if (tokens[predicates[0][k]].word == tokens[predicates[1][k]].word)
            continue;
        ++contrast;
        for (size_t i = 0; i < 2; ++i)
            tags[predicates[i][k]] = "PLACE" + std::to_string(facts[i].at("rank").get<int>());
    }
    if (contrast != 1)
        throw std::runtime_error("Ambiguous rank alignment");
    // Match the verified requested rank against earlier training annotations only. The
    // model being evaluated never controls whether its own update is valid.
    auto question = "ASK" + std::to_string(query.at("rank").get<int>());
    std::set<std::string> anchors;
    for (auto &row : dataset(corpus, false))
        for (size_t k = 0; k < row.tokens.size(); ++k)
            if (labels[row.labels[k]] == question)
                anchors.insert(row.tokens[k].word);
    size_t found = 0;
    for (size_t k = 0; k < tokens.size(); ++k)
        if (tokens[k].question && anchors.contains(tokens[k].word)) {
            tags[k] = question;
            ++found;
        }
    if (found != 1)
        throw std::runtime_error("Question needs supervised alignment");
    auto line = prompt;
    for (auto it = tags.rbegin(); it != tags.rend(); ++it) {
        const auto &t = tokens[it->first];
        line.insert(t.end, ":" + it->second + "]");
        line.insert(t.begin, "[");
    }
    if (parse(line, 0).text != prompt)
        throw std::runtime_error("Alignment round-trip failed");
    return line + "\n";
}
json benchmark(const fs::path &file, const std::string &panel) {
    auto rows = dataset(panel, false);
    std::vector<double> elapsed;
    size_t forwards = 0, loads = 0;
    double cold = 0;
    for (size_t i = 0; i <= rows.size() * 15; ++i) {
        const auto &sample = rows[i % rows.size()];
        auto start = Clock::now();
        auto result = predict(file, sample.text);
        auto us = std::chrono::duration<double, std::micro>(Clock::now() - start).count();
        if (i == 0)
            cold = us;
        else
            elapsed.push_back(us);
        forwards += result.at("forwards").get<size_t>();
        loads += result.at("loads").get<size_t>();
    }
    std::sort(elapsed.begin(), elapsed.end());
    struct rusage usage {};
    getrusage(RUSAGE_SELF, &usage);
    return {{"first_us", cold},
            {"warm_calls", elapsed.size()},
            {"warm_p50_us", elapsed[elapsed.size() / 2]},
            {"warm_p95_us", elapsed[elapsed.size() * 95 / 100]},
            {"model_loads", loads},
            {"forwards", forwards},
            {"peak_process_kib", usage.ru_maxrss},
            {"artifact_sha256", digest(read(file))}};
}
struct Sample {
    int64_t rss_kib = 0, private_kib = 0, heap_bytes = 0;
    static Sample read_now() {
        Sample sample;
        std::ifstream input("/proc/self/smaps_rollup");
        if (!input)
            throw std::runtime_error("Linux process rollup unavailable");
        std::string line;
        while (std::getline(input, line)) {
            std::istringstream parts(line);
            std::string key;
            int64_t value;
            if (!(parts >> key >> value))
                continue;
            if (key == "Rss:")
                sample.rss_kib = value;
            if (key == "Private_Clean:" || key == "Private_Dirty:")
                sample.private_kib += value;
        }
        if (!sample.rss_kib || sample.rss_kib > 1024 * 1024)
            throw std::runtime_error("Run this benchmark in a small isolated process");
#if __GLIBC_PREREQ(2, 33)
        const auto heap = mallinfo2();
#else
        const auto heap = mallinfo();
#endif
        sample.heap_bytes = static_cast<int64_t>(heap.uordblks) + heap.hblkhd;
        return sample;
    }
    json as_json(const Sample &before) const {
        return {{"rss_kib", rss_kib - before.rss_kib},
                {"private_kib", private_kib - before.private_kib},
                {"allocated_and_mmap_bytes", heap_bytes - before.heap_bytes}};
    }
};
json memory(const fs::path &file, const fs::path &panel) {
    auto rows = dataset(read(panel), false);
    // Pay for process sampling and digest initialization before taking the baseline.
    (void)digest("warm up");
    (void)Sample::read_now();
    const auto before = Sample::read_now();
    size_t loads = 0;
    for (auto &row : rows)
        loads += predict(file, row.text).at("loads").get<unsigned>();
    const auto resident = Sample::read_now();
    struct rusage usage {};
    getrusage(RUSAGE_SELF, &usage);
    // Diagnostic only. The serving process never forces an allocator trim.
    const bool trimmed = malloc_trim(0) != 0;
    const auto after_trim = Sample::read_now();
    return {{"artifact_bytes", fs::file_size(file)}, {"artifact_sha256", digest(read(file))},
            {"prediction_calls", rows.size()}, {"loads", loads},
            {"process_peak_kib", usage.ru_maxrss}, {"before", before.as_json({})},
            {"resident", resident.as_json({})}, {"resident_delta", resident.as_json(before)},
            {"diagnostic_trim", trimmed}, {"trimmed_delta", after_trim.as_json(before)}};
}
struct Optimizer {
    Net net;
    std::unordered_map<std::string, Weights> squares;
    Weights head_squares;
    std::mt19937 rng{18003};
    Optimizer(size_t n, unsigned width) : net{unsigned(n), width}, head_squares(n * width) {
        std::uniform_real_distribution<float> init(-0.025f, 0.025f);
        for (unsigned i = 0; i < n * width; ++i)
            net.classifier.push_back(init(rng));
    }
    static void update(float &w, float &acc, float g, float rate) {
        acc += g * g;
        w -= rate * g / std::sqrt(0.001f + acc);
    }
    void batch(const std::vector<Example> &examples) {
        std::vector<size_t> order(examples.size());
        std::iota(order.begin(), order.end(), 0);
        std::shuffle(order.begin(), order.end(), rng);
        Weights h;
        for (size_t index : order) {
            auto &e = examples[index];
            auto g = net.forward(e.f, h);
            const float max = *std::max_element(g.begin(), g.end());
            float sum = 0;
            for (float &x : g) {
                x = std::exp(x - max);
                sum += x;
            }
            for (float &x : g)
                x /= sum;
            g[e.label] -= 1.f;
            for (size_t j = 0; j < h.size(); ++j) {
                float grad = 0;
                for (size_t k = 0; k < net.n; ++k) {
                    auto pos = j * net.n + k;
                    grad += net.classifier[pos] * g[k];
                    update(net.classifier[pos], head_squares[pos], h[j] * g[k], 0.04f);
                }
                g.push_back((1 - h[j] * h[j]) * grad);
            }
            for (const auto &key : e.f) {
                auto &row = net.features[key], &acc = squares[key];
                if (row.empty()) {
                    row.resize(g.size());
                    acc.resize(g.size());
                }
                for (size_t k = 0; k < g.size(); ++k)
                    update(row[k], acc[k], g[k], 0.055f);
            }
        }
    }
};
json headroom() {
    char *raw = nullptr;
    int ok = anpm_ram_require_headroom(10, 1, &raw);
    std::string value = raw ? raw : "no RAM measurement";
    if (raw)
        anpm_store_free(raw);
    if (ok != 1)
        throw std::runtime_error("RAM stop: " + value);
    return json::parse(value);
}
Model fit(const std::string &corpus, bool linear, json &report) {
    auto rows = dataset(corpus, true);
    std::vector<Example> examples, pairs;
    report["training_rows"] = rows.size();
    for (const auto &row : rows) {
        for (size_t i = 0; i < row.tokens.size(); ++i) {
            examples.push_back({context(row.tokens, i), row.labels[i]});
            if (!row.labels[i])
                continue;
            for (size_t j = 0; j < row.tokens.size(); ++j)
                if (i != j && row.labels[j]) {
                    auto it = row.links.find({i, j});
                    pairs.push_back({pair_features(row.tokens, row.labels, i, j),
                                     it == row.links.end() ? 0 : it->second});
                }
        }
    }
    report["token_examples"] = examples.size();
    report["directed_pairs"] = pairs.size();
    Optimizer spans(labels.size(), linear ? 0 : hidden_width), links(edges.size(), 0);
    auto last = Clock::now();
    for (unsigned epoch = 0; epoch < 12; ++epoch) {
        spans.batch(examples);
        links.batch(pairs);
        if (Clock::now() - last > std::chrono::seconds(1)) {
            report["ram_samples"].push_back(headroom());
            last = Clock::now();
        }
    }
    return {std::move(spans.net), std::move(links.net), "", digest(corpus)};
}
json grade_rows(const Model &model, const std::vector<Row> &rows, bool detailed) {
    const auto &labels = model.tag_names;
    const auto &edges = model.edge_names;
    unsigned correct = 0, matched = 0, exact = 0, link_hits = 0, link_gold = 0, link_pred = 0,
             protected_hits = 0, protected_n = 0, all_gold = 0, all_pred = 0;
    json cases = json::array();
    for (const auto &r : rows) {
        auto guess = infer(model, r.text);
        std::map<size_t, size_t> offsets;
        for (size_t i = 0; i < r.tokens.size(); ++i)
            offsets[r.tokens[i].begin] = i;
        std::vector<unsigned> predicted(r.tokens.size());
        std::vector<size_t> indices;
        for (auto &s : guess["spans"]) {
            auto idx = offsets.at(s.at("begin").get<size_t>());
            indices.push_back(idx);
            predicted[idx] = std::find(labels.begin(), labels.end(), s.at("label").get<std::string>()) -
                             labels.begin();
        }
        std::map<std::pair<size_t, size_t>, unsigned> rel;
        for (auto &p : guess["relations"]) {
            auto label =
                std::find(edges.begin(), edges.end(), p.at("label").get<std::string>()) - edges.begin();
            auto a = indices.at(p.at("from")), b = indices.at(p.at("to"));
            rel[{a, b}] = label;
            if (r.links.contains({a, b}) && r.links.at({a, b}) == label)
                ++link_hits;
        }
        link_gold += r.links.size();
        link_pred += rel.size();
        json errors = json::array();
        for (size_t i = 0; i < predicted.size(); ++i) {
            if (predicted[i])
                ++all_pred;
            if (r.labels[i])
                ++all_gold;
            if (predicted[i] != r.labels[i])
                errors.push_back({r.tokens[i].word, labels[r.labels[i]], labels[predicted[i]]});
            else if (predicted[i])
                ++matched;
        }
        unsigned veto = std::find(labels.begin(), labels.end(), "VETO") - labels.begin();
        if (std::find(r.labels.begin(), r.labels.end(), veto) != r.labels.end()) {
            ++protected_n;
            if (std::find(predicted.begin(), predicted.end(), veto) != predicted.end())
                ++protected_hits;
        }
        bool spans_ok = predicted == r.labels && guess.at("status") == "ok";
        bool good = spans_ok && rel == r.links;
        correct += spans_ok;
        exact += good;
        if (detailed)
            cases.push_back({{"prompt", r.text},
                             {"span_errors", errors},
                             {"graph_exact", good},
                             {"prediction", guess}});
    }
    return {{"rows", rows.size()},
            {"spans_exact", correct},
            {"all_exact", exact},
            {"positive_spans", {matched, all_pred, all_gold}},
            {"directed_relations", {link_hits, link_pred, link_gold}},
            {"explicit_veto", {protected_hits, protected_n}},
            {"cases", cases}};
}
json evaluate(const Model &model, const std::string &input, bool detailed) {
    return grade_rows(model, dataset(input, false), detailed);
}
std::string active_id(const fs::path &path) {
    return fs::exists(path) ? load_bytes(read(path)).id : "empty";
}
json change(const fs::path &dir, std::string expected, const fs::path &candidate, const fs::path &data,
            bool rollback = false) {
    auto active = dir / "active.lsm", last = dir / "rollback.lsm";
    fs::create_directories(dir);
    FD writer(open((dir / "publish.lock").c_str(), O_CREAT | O_RDWR | O_CLOEXEC, 0600));
    if (flock(writer.fd, LOCK_EX))
        throw std::runtime_error("Publication lock failed");
    if (active_id(active) != expected)
        throw std::runtime_error("Stale LSM generation");
    auto bytes = read(candidate);
    auto model = load_bytes(bytes);
    json outcome = {{"prior", expected}, {"candidate", model.id}};
    if (model.id == expected) {
        outcome["decision"] = "unchanged";
        return outcome;
    }
    if (!rollback) {
        auto dev = read(data / "dev.txt"), retention = read(data / "retention.txt");
        auto d = evaluate(model, dev, false), r = evaluate(model, retention, false);
        outcome["dev"] = d;
        outcome["retention"] = r;
        bool passes = d["all_exact"].get<size_t>() >= d["rows"].get<size_t>() / 2 &&
                      d["explicit_veto"][0] == d["explicit_veto"][1] && r["all_exact"] == r["rows"];
        if (expected != "empty") {
            auto old = load_bytes(read(active));
            passes = passes && d["all_exact"] >= evaluate(old, dev, false)["all_exact"];
        }
        if (!passes) {
            outcome["decision"] = "withheld";
            return outcome;
        }
    }
    if (expected != "empty") {
        auto previous = read(active);
        if (rollback && dir.filename() == "semantic-model.v2")
            publish(dir / "rollback.source", load_bytes(previous).corpus);
        publish(last, previous);
    }
    publish(active, bytes);
    outcome["decision"] = rollback ? "rolled_back" : "published";
    return outcome;
}
json verified_event(const fs::path &store, const char *id) {
    char *ptr = nullptr;
    int rc = anpm_router_cycle_verified_example(store.c_str(), id, &ptr);
    std::unique_ptr<char, decltype(&anpm_workers_free)> saved(ptr, anpm_workers_free);
    if (rc != 1 || !saved)
        throw std::runtime_error("Worker could not verify the source and proofs");
    return json::parse(saved.get());
}

std::string fit_checked(const std::string &corpus, bool linear, json &report) {
    report["ram_samples"].push_back(headroom());
    auto start = Clock::now();
    auto model = fit(corpus, linear, report);
    auto bytes = serialize(model);
    auto restored = load_bytes(bytes);
    model.id = restored.id;
    for (auto &row : dataset(corpus, true)) {
        if (infer(model, row.text, true) != infer(restored, row.text, true))
            throw std::runtime_error("Post-export logits or spans diverged");
    }
    report["logit_alignment"] = true;
    report["model_id"] = model.id;
    report["artifact_sha256"] = digest(bytes);
    report["corpus_sha256"] = model.corpus;
    report["model_bytes"] = bytes.size();
    report["width"] = model.spans.width;
    report["elapsed_ms"] = std::chrono::duration<double, std::milli>(Clock::now() - start).count();
    struct rusage usage {};
    getrusage(RUSAGE_SELF, &usage);
    report["peak_kib"] = usage.ru_maxrss;
    return bytes;
}

// A study operator explicitly selects the store to protect private session boundaries.
// Recheck every source before projecting ranks. Only digests leave this invocation.
json update(const fs::path &store, const fs::path &data, const fs::path &directory,
            const std::string &expected) {
    const auto active = directory / "active.lsm";
    if (active_id(active) != expected)
        throw std::runtime_error("Stale LSM generation");
    auto corpus = read(data / "train.txt");
    std::set<std::string> ids, distinct;
    const auto sidecars = store / "semantic-examples.v1";
    if (fs::is_directory(sidecars))
        for (const auto &file : fs::directory_iterator(sidecars)) {
            if (file.path().extension() == ".json")
                ids.insert(file.path().stem().string());
            if (ids.size() > 1024)
                throw std::runtime_error("Review more than 1024 examples in bounded batches");
        }
    json report = {{"verified", json::array()}, {"training_runs", 0}, {"prior", expected}};
    std::string added;
    for (const auto &id : ids) {
        auto record = verified_event(store, id.c_str());
        auto line = align_example(record, corpus);
        if (distinct.insert(digest(line)).second) {
            added += line;
            report["verified"].push_back(
                {{"id", id}, {"proof", record.at("proof")}, {"aligned_sha256", digest(line)}});
        }
    }
    if (added.empty()) {
        report["decision"] = "no_verified_examples";
        return report;
    }
    corpus += "\n" + added;
    if (expected != "empty" && load_bytes(read(active)).corpus == digest(corpus)) {
        report["decision"] = "unchanged";
        return report;
    }
    auto bytes = fit_checked(corpus, false, report);
    report["training_runs"] = 1;
    auto candidate = directory / (digest(bytes) + ".lsm");
    publish(candidate, bytes);
    auto result = change(directory, expected, candidate, data);
    report.update(result);
    return report;
}
#include "lsm_online.inc"
} // namespace
namespace anpm::lsm {
json learn(const std::string &store, const std::string &data, const json &rows) {
    return train_verified(store, data, rows, {});
}
json learn(const std::string &store, const std::string &data, const json &rows, const Gate &gate) {
    return train_verified(store, data, rows, gate);
}
int trainer_main(int argc, char **argv) {
    try {
        if (argc < 3)
            throw std::runtime_error(
                "Usage: anpm-lsm fit|grade|predict|publish|rollback|id|benchmark|memory|align|update|cycle ...");
        std::string action = argv[1];
        fs::path first = argv[2];
        if (action == "cycle" && argc == 4) {
            auto report = learn(first, argv[3], json::array());
            std::cout << report.dump(2) << std::endl;
            return report.at("decision") == "withheld" ? 3 : 0;
        }
        if (action == "update" && argc == 6) {
            auto report = update(first, argv[3], argv[4], argv[5]);
            std::cout << report.dump(2) << std::endl;
            return report["decision"] == "withheld" ? 3 : 0;
        }
        if (action == "align" && argc == 6) {
            auto verified = verified_event(first, argv[3]);
            auto line = align_example(verified, read(argv[4]));
            publish(argv[5], line);
            std::cout << json{{"source_sha256", verified.at("source_sha256")},
                              {"proof", verified.at("proof")},
                              {"aligned_sha256", digest(line)},
                              {"contract", verified.at("contract")}}
                             .dump(2)
                      << std::endl;
            return 0;
        }
        if (action == "memory" && argc == 4) {
            std::cout << memory(first, argv[3]).dump(2) << std::endl;
            return 0;
        }
        if (action == "benchmark" && argc == 4) {
            std::cout << benchmark(first, read(argv[3])).dump(2) << std::endl;
            return 0;
        }
        if (action == "fit" && (argc == 5 || argc == 6)) {
            if (fs::path(argv[3]).filename() == "active.lsm" ||
                fs::path(argv[3]).filename() == "rollback.lsm")
                throw std::runtime_error("Use publish to change an active model");
            json report;
            auto corpus = read(first);
            if (argc == 6)
                corpus += "\n" + read(argv[5]);
            bool linear = std::string(argv[4]) == "linear";
            if (!linear && std::string(argv[4]) != "encoder")
                throw std::invalid_argument("Bad architecture");
            auto bytes = fit_checked(corpus, linear, report);
            publish(argv[3], bytes);
            std::cout << report.dump(2) << std::endl;
        } else if (action == "grade" && argc == 4) {
            std::cout << evaluate(load_bytes(read(first)), read(argv[3]), true).dump(2) << std::endl;
        } else if (action == "predict") {
            for (int i = 3; i < argc; ++i)
                std::cout << predict(first, argv[i]).dump() << std::endl;
        } else if (action == "publish" && argc == 6) {
            auto result = change(first, argv[3], argv[4], argv[5]);
            std::cout << result.dump(2) << std::endl;
            return result["decision"] == "withheld" ? 3 : 0;
        } else if (action == "rollback" && argc == 4)
            std::cout << change(first, argv[3], first / "rollback.lsm", "", true).dump(2) << std::endl;
        else if (action == "id" && argc == 3)
            std::cout << active_id(first) << std::endl;
        else
            throw std::runtime_error("Invalid LSM command or arguments");
        return 0;
    } catch (const std::exception &e) {
        std::cerr << e.what() << std::endl;
        return 1;
    }
}
} // namespace anpm::lsm
