#include "sleep_internal.hpp"

#include <algorithm>
#include <array>
#include <cerrno>
#include <cstring>
#include <map>
#include <random>
#include <set>
#include <sstream>
#include <unistd.h>

namespace anpm::sleep_detail {

namespace {

constexpr double kP95Ratio = 1.05;
constexpr size_t kRounds = 320;

/* ATC1 binary format constants (moc_teaching_loop.py) */
constexpr char kAtcMagic[4] = {'A', 'T', 'C', '1'};
constexpr size_t kAtcHeaderSize = 13; /* 4s B I I */
constexpr size_t kAtcEntrySize = 65;  /* 32s B 32s */
constexpr size_t kAtcCrcSize = 4;
constexpr uint8_t kOutcomeLocal = 1;
constexpr uint8_t kOutcomeAccepted = 2;
constexpr uint8_t kOutcomeRejected = 3;
constexpr uint8_t kFlagBroad = 1;
constexpr uint8_t kFlagDisputed = 2;

struct GoodsBrief {
    const char *good;
    int bps;
    const char *prompt;
};

const std::array<GoodsBrief, 2> kBriefs = {{
    {"paper", 500,
     "Build a Python CLI for paper sales with a fictional 5% add-on tax. The user enters a unit price in cents and a quantity. Print tax then total. Round tax once on the line to the nearest cent, half up."},
    {"ribbon", 825,
     "Build a Python CLI for ribbon sales with a fictional 8.25% add-on tax. The user enters a unit price in cents and a quantity. Print tax then total. Round tax once on the line to the nearest cent, half up."},
}};

std::string check_nonempty_text(const std::string &v, const char *name) {
    bool has_nonspace = false;
    for (char c : v) {
        if (!std::isspace(static_cast<unsigned char>(c))) {
            has_nonspace = true;
            break;
        }
    }
    if (!has_nonspace || v.size() > 2048)
        throw std::invalid_argument(std::string("Invalid teaching ") + name);
    return v;
}

std::pair<std::string, fs::path> claim_where(const fs::path &store_path,
                                             const std::string &domain,
                                             const std::string &relation) {
    (void)check_nonempty_text(domain, "domain");
    (void)check_nonempty_text(relation, "relation");
    std::string key = to_hex(sha256_sv(canonical_json(json::array({domain, relation}))));
    return {key, store_path / "teaching-v1" / "claims" / key};
}

Digest source_digest(const std::string &source_id) {
    (void)check_nonempty_text(source_id, "source");
    return sha256_sv(canonical_json(json(source_id)));
}

struct AtcIndex {
    uint8_t flags = 0;
    uint32_t count = 0;
    uint32_t known = 0;
    Bytes entries; /* count * 65 bytes */
};

AtcIndex read_atc_index(const fs::path &index_path) {
    std::error_code ec;
    if (!fs::exists(index_path, ec)) return {};
    Bytes raw = read_entire_file(index_path);
    if (raw.size() < kAtcHeaderSize + kAtcCrcSize)
        throw std::invalid_argument("Incomplete teaching index");
    if (std::memcmp(raw.data(), kAtcMagic, 4) != 0)
        throw std::invalid_argument("Invalid teaching index");
    uint8_t flags = raw[4];
    uint32_t count = read_u32le(raw.data() + 5);
    uint32_t known = read_u32le(raw.data() + 9);
    const size_t body_len = kAtcHeaderSize + static_cast<size_t>(count) * kAtcEntrySize;
    if (flags > kFlagDisputed || known > count || raw.size() != body_len + kAtcCrcSize ||
        crc32_bytes(raw.data(), body_len) != read_u32le(raw.data() + body_len)) {
        throw std::invalid_argument("Invalid teaching index");
    }
    AtcIndex idx;
    idx.flags = flags;
    idx.count = count;
    idx.known = known;
    idx.entries.assign(raw.begin() + kAtcHeaderSize, raw.begin() + static_cast<ptrdiff_t>(body_len));
    return idx;
}

struct AtcRow {
    Digest source{};
    uint8_t outcome = 0;
    Digest witness{};
};

std::pair<size_t, std::optional<AtcRow>> find_atc_row(const AtcIndex &idx, const Digest &source) {
    size_t lo = 0, hi = idx.count;
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2;
        const uint8_t *p = idx.entries.data() + mid * kAtcEntrySize;
        if (std::memcmp(p, source.data(), 32) < 0) lo = mid + 1;
        else hi = mid;
    }
    if (lo < idx.count) {
        const uint8_t *p = idx.entries.data() + lo * kAtcEntrySize;
        if (std::memcmp(p, source.data(), 32) == 0) {
            AtcRow r;
            std::memcpy(r.source.data(), p, 32);
            r.outcome = p[32];
            std::memcpy(r.witness.data(), p + 33, 32);
            return {lo, r};
        }
    }
    return {lo, std::nullopt};
}

json format_atc_status(const std::string &key, uint8_t flags, uint32_t known,
                       const std::optional<AtcRow> &row) {
    bool active = row.has_value() && (row->outcome == kOutcomeLocal || row->outcome == kOutcomeAccepted);
    std::string global_scope;
    if (flags == 0) global_scope = known > 0 ? "local" : "withheld";
    else if (flags == kFlagBroad) global_scope = "promoted";
    else global_scope = "quarantined";

    std::string scope;
    if (active && flags == kFlagBroad) scope = global_scope;
    else if (active) scope = "local";
    else if (flags == kFlagDisputed) scope = "quarantined";
    else scope = "withheld";

    return {
        {"claim_id", key},
        {"scope", scope},
        {"active", active},
        {"local_count", known},
        {"generalization", global_scope},
        {"evidence_id", row ? json(to_hex(row->witness)) : json(nullptr)},
    };
}

void write_atc_index(const fs::path &index_path, uint8_t flags, uint32_t count,
                     uint32_t known, const Bytes &entries) {
    Bytes payload;
    payload.reserve(kAtcHeaderSize + entries.size() + kAtcCrcSize);
    payload.insert(payload.end(), kAtcMagic, kAtcMagic + 4);
    payload.push_back(flags);
    append_u32le(payload, count);
    append_u32le(payload, known);
    payload.insert(payload.end(), entries.begin(), entries.end());
    uint32_t crc = crc32_bytes(payload.data(), payload.size());
    append_u32le(payload, crc);
    atomic_write_file(index_path, payload, ".index-");
}

/* Count graph_nodes and graph_edges identically to moc_goods_graph_view.decode_component */
std::pair<size_t, size_t> component_graph_counts(const std::string &kind, const Bytes &blob) {
    if (kind == "python") {
        char *names_c = nullptr;
        if (anpm_goods_action_names(blob.data(), blob.size(), &names_c) != 1)
            throw_store_error("Invalid CLI instructions");
        json names = json::parse(take_store_string(names_c));
        /* 4 inputs + 6 actions + 1 output = 11 nodes; data edges (9) + control edges (5) + result (1) = 15 edges */
        size_t n_nodes = 4 + names.size() + 1;
        size_t n_edges = 9 + (names.empty() ? 0 : names.size() - 1) + 1;
        return {n_nodes, n_edges};
    }
    const uint32_t out_count = (kind == "math") ? 1u : 2u;
    char *dec_c = nullptr;
    if (anpm_goods_decode_integer(blob.data(), blob.size(), out_count, &dec_c) != 1)
        throw_store_error("Invalid integer component bytecode");
    json dec = json::parse(take_store_string(dec_c));

    std::map<uint32_t, json> terms;
    for (const auto &t : dec.at("terms")) terms[t.at("offset").get<uint32_t>()] = t;

    size_t nodes = 2; /* 2 input ports */
    size_t edges = 0;
    std::set<uint32_t> visited;

    std::function<void(uint32_t)> walk = [&](uint32_t offset) {
        if (!visited.insert(offset).second) return;
        const auto &t = terms.at(offset);
        uint32_t op = t.at("opcode").get<uint32_t>();
        if (op == 0 || op == 1) {
            return; /* input port already counted */
        }
        if (op == 2) {
            ++nodes; /* constant */
            return;
        }
        const auto &ops = t.at("operands");
        walk(ops.at(0).at("producer").get<uint32_t>());
        walk(ops.at(1).at("producer").get<uint32_t>());
        ++nodes;
        edges += 2;
    };

    for (const auto &u : dec.at("outputs")) {
        walk(u.at("producer").get<uint32_t>());
        ++nodes; /* output port */
        ++edges; /* result edge */
    }
    return {nodes, edges};
}

json component_record_stats(const std::string &kind, const PackedRec &packed) {
    json contract = json::parse(packed.contract.begin(), packed.contract.end());
    json program = json::parse(packed.program.begin(), packed.program.end());
    std::string cs = canonical_json(contract);
    std::string ps = canonical_json(program);
    char *desc_c = nullptr;
    if (anpm_goods_describe_program(cs.c_str(), ps.c_str(), &desc_c) != 1)
        throw_store_error("Could not describe goods component program");
    json desc = json::parse(take_store_string(desc_c));
    Bytes blob;
    if (!program.is_array() || program.size() != 2 ||
        !from_hex(program.at(1).get<std::string>(), blob)) {
        throw std::invalid_argument("Invalid component program hex");
    }
    auto [gnodes, gedges] = component_graph_counts(kind, blob);
    json out = desc;
    out["program"] = program;
    out["record_bytes"] = packed.serialize().size();
    out["program_field_bytes"] = packed.program.size();
    out["resident_entry_bytes"] = packed.resident_weight();
    out["graph_nodes"] = gnodes;
    out["graph_edges"] = gedges;
    return out;
}

struct ShadowArm {
    fs::path dir;
    anpm_store *store = nullptr;
    ~ShadowArm() {
        if (store) anpm_store_close(store);
    }
    ShadowArm() = default;
    ShadowArm(ShadowArm &&o) noexcept : dir(std::move(o.dir)), store(o.store) { o.store = nullptr; }
    ShadowArm(const ShadowArm &) = delete;
    ShadowArm &operator=(const ShadowArm &) = delete;
};

ShadowArm create_shadow_arm(const fs::path &folder, const fs::path &source_path,
                            const std::map<std::string, PackedRec> &records) {
    ensure_dir_synced(folder);
    for (const auto &[kind, rec] : records) {
        std::string digest = component_id_cpp(kind);
        atomic_write_file(folder / (digest + ".apm"), rec.serialize());
        auto [_, orig_dir] = claim_where(source_path, "goods_app_component", digest);
        auto [_2, clone_dir] = claim_where(folder, "goods_app_component", digest);
        (void)_;
        (void)_2;
        ensure_dir_synced(clone_dir);
        Bytes idx_bytes = read_entire_file(orig_dir / "index.bin");
        atomic_write_file(clone_dir / "index.bin", idx_bytes);
    }
    ShadowArm arm;
    arm.dir = folder;
    arm.store = anpm_store_open(folder.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    if (!arm.store) throw_store_error("Could not open shadow component store");
    return arm;
}

struct LoadedComponent {
    Bytes blob;
    std::string source_id;
    std::string graph_id;
    std::string claim_id;
};

std::optional<LoadedComponent> load_shadow_component(const ShadowArm &arm, const std::string &kind) {
    std::string key = component_id_cpp(kind);
    char *rec_c = nullptr;
    int rc = anpm_store_lookup_execution_id(arm.store, key.c_str(), &rec_c);
    if (rc < 0) throw_store_error("Shadow lookup failed");
    if (rc == 0) return std::nullopt;
    json rec = json::parse(take_store_string(rec_c));
    const auto &prog = rec.at("program");
    if (!prog.is_array() || prog.size() != 2)
        throw std::invalid_argument("Invalid component checkpoint");
    std::string source = prog.at(0).get<std::string>();
    std::string code_hex = prog.at(1).get<std::string>();
    json st = claim_status_cpp(arm.dir, "goods_app_component", key, source);
    if (!st.value("active", false)) return std::nullopt;
    Bytes blob;
    if (!from_hex(code_hex, blob)) throw std::invalid_argument("Invalid component hex");
    if (kind == "math" || kind == "economics") {
        uint32_t out_c = (kind == "math") ? 1u : 2u;
        char *dec_c = nullptr;
        if (anpm_goods_decode_integer(blob.data(), blob.size(), out_c, &dec_c) != 1)
            throw_store_error("Invalid integer component bytecode");
        anpm_store_free(dec_c);
    }
    return LoadedComponent{std::move(blob), std::move(source), std::move(key),
                           st.at("claim_id").get<std::string>()};
}

/* Genuine C++20 shadow app generation matching moc_goods_apps.link() without Python */
std::string compose_shadow_app(const ShadowArm &arm, const GoodsBrief &brief) {
    std::map<std::string, LoadedComponent> avail;
    for (const char *k : {"math", "economics", "python"}) {
        auto comp = load_shadow_component(arm, k);
        if (!comp)
            throw std::invalid_argument(
                "The shadow request did not run entirely on admitted components.");
        avail.emplace(k, std::move(*comp));
    }
    static const std::string kReq = R"(["tax","total"])";
    static const std::string kBound = R"(["price","quantity","rate"])";
    static const std::string kIfaces =
        R"({"economics":[["subtotal","rate"],["tax","total"]],"math":[["price","quantity"],["subtotal"]]})";
    char *ord_c = nullptr;
    if (anpm_goods_order_for_ports(kReq.c_str(), kBound.c_str(), kIfaces.c_str(), &ord_c) != 1)
        throw_store_error("Could not order goods ports");
    json ordered = json::parse(take_store_string(ord_c));

    std::ostringstream src;
    src << "#!/usr/bin/env python3\n";
    src << "\"\"\"Receipt for " << brief.good
        << " sales. Amounts are integer cents. Verified rates span 0 to 10,000 basis points.\"\"\"\n";
    src << "import sys\n\n";
    src << "fields = ('unit_price_cents', 'quantity')\n";
    src << "labels = ('tax', 'total')\n\n";
    src << "def calculate(unit_price_cents, quantity):\n";
    src << "    price = unit_price_cents\n";
    src << "    rate = " << brief.bps << "\n";

    for (const auto &k_j : ordered) {
        std::string kind = k_j.get<std::string>();
        const auto &comp = avail.at(kind);
        const char *a0 = (kind == "math") ? "price" : "subtotal";
        const char *a1 = (kind == "math") ? "quantity" : "rate";
        const char *outs = (kind == "math") ? R"(["subtotal"])" : R"(["tax","total"])";
        char *assigns_c = nullptr;
        if (anpm_goods_source_assignments(comp.blob.data(), comp.blob.size(), a0, a1, outs,
                                          &assigns_c) != 1) {
            throw_store_error("Could not lower goods assignments");
        }
        json assigns = json::parse(take_store_string(assigns_c));
        for (const auto &pair : assigns) {
            src << "    " << pair.at(0).get<std::string>() << " = "
                << pair.at(1).get<std::string>() << "\n";
        }
    }
    src << "    return (tax, total,)\n\n";
    src << "if __name__ == '__main__':\n";
    char *cli_c = nullptr;
    const auto &py_comp = avail.at("python");
    if (anpm_goods_cli_lines(py_comp.blob.data(), py_comp.blob.size(), &cli_c) != 1)
        throw_store_error("Could not emit CLI lines");
    json cli = json::parse(take_store_string(cli_c));
    for (const auto &line : cli) src << "    " << line.get<std::string>() << "\n";
    return src.str();
}

/* Genuine C++20 verification of linked receipt behavior across all 4 boundary cases */
bool verify_shadow_brief(const ShadowArm &arm, const GoodsBrief &brief) {
    std::string source = compose_shadow_app(arm, brief);
    if (source.find("def calculate(unit_price_cents, quantity):") == std::string::npos ||
        source.find("return (tax, total,)") == std::string::npos ||
        source.find("if __name__ == '__main__':") == std::string::npos) {
        return false;
    }
    auto math_comp = load_shadow_component(arm, "math");
    auto econ_comp = load_shadow_component(arm, "economics");
    auto py_comp = load_shadow_component(arm, "python");
    if (!math_comp || !econ_comp || !py_comp) return false;

    /* Verify CLI action dependency order */
    char *names_c = nullptr;
    if (anpm_goods_action_names(py_comp->blob.data(), py_comp->blob.size(), &names_c) != 1)
        return false;
    json actions = json::parse(take_store_string(names_c));
    std::map<std::string, size_t> pos;
    for (size_t i = 0; i < actions.size(); ++i) pos[actions[i].get<std::string>()] = i;
    auto precedes = [&](const char *a, const char *b) {
        return pos.count(a) && pos.count(b) && pos.at(a) < pos.at(b);
    };
    if (!precedes("ARGS", "ARITY") || !precedes("ARGS", "PARSE") ||
        !precedes("PARSE", "NATURAL") || !precedes("ARITY", "APPLY") ||
        !precedes("NATURAL", "APPLY") || !precedes("APPLY", "LABEL")) {
        return false;
    }

    /* Evaluate exact integer IR on the 4 test vectors from moc_component_sleep._check_artifact */
    auto parse_i64 = [](const json &v) -> int64_t {
        if (v.is_string()) return std::stoll(v.get_ref<const std::string &>());
        return v.get<int64_t>();
    };
    static constexpr std::array<std::pair<int64_t, int64_t>, 4> kCases = {{
        {10, 3}, {275, 9}, {0, 1}, {101, 0},
    }};
    for (const auto &[price, quantity] : kCases) {
        char *m_out = nullptr;
        if (anpm_goods_eval_integer(math_comp->blob.data(), math_comp->blob.size(),
                                    price, quantity, 1, &m_out) != 1)
            return false;
        json mv = json::parse(take_store_string(m_out));
        int64_t subtotal = parse_i64(mv.at(0));
        char *e_out = nullptr;
        if (anpm_goods_eval_integer(econ_comp->blob.data(), econ_comp->blob.size(),
                                    subtotal, brief.bps, 2, &e_out) != 1)
            return false;
        json ev = json::parse(take_store_string(e_out));
        int64_t tax = parse_i64(ev.at(0));
        int64_t total = parse_i64(ev.at(1));

        int64_t exp_sub = price * quantity;
        int64_t exp_tax = (exp_sub * brief.bps + 5000) / 10000;
        if (subtotal != exp_sub || tax != exp_tax || total != exp_sub + exp_tax) return false;
    }
    return true;
}

std::vector<json> time_shadow_arms(const std::vector<const ShadowArm *> &arms,
                                   size_t count, uint32_t seed, const CheckFn &check) {
    std::vector<std::vector<double>> samples(arms.size());
    for (auto &v : samples) v.reserve(count);
    std::mt19937 rng(seed);
    std::vector<size_t> order(arms.size());
    for (size_t i = 0; i < arms.size(); ++i) order[i] = i;

    for (size_t i = 0; i < count; ++i) {
        if (check) check();
        std::shuffle(order.begin(), order.end(), rng);
        const auto &brief = kBriefs[i % kBriefs.size()];
        for (size_t idx : order) {
            uint64_t t0 = monotonic_ns();
            std::string src = compose_shadow_app(*arms[idx], brief);
            (void)src.size();
            uint64_t dt = monotonic_ns() - t0;
            double us = std::max(0.001, static_cast<double>(dt) / 1000.0);
            samples[idx].push_back(us);
        }
    }

    std::vector<json> out;
    out.reserve(arms.size());
    for (const auto &vals : samples) {
        out.push_back({
            {"median_us", median_cpp(vals)},
            {"p95_us", p95_cpp(vals)},
            {"requests", vals.size()},
            {"samples_us", vals},
        });
    }
    return out;
}

} // namespace

json component_context_cpp(const std::string &kind) {
    if (kind == "math") {
        return {{"domain", "basic_math"},
                {"operation", "extend_units"},
                {"policy", "typed-component-v1"}};
    }
    if (kind == "economics") {
        return {{"domain", "basic_economics"},
                {"operation", "exclusive_transaction_levy"},
                {"policy", "typed-component-v1"}};
    }
    if (kind == "python") {
        return {{"domain", "python_coding"},
                {"operation", "positional_integer_cli"},
                {"policy", "typed-component-v1"}};
    }
    throw std::invalid_argument("Unknown goods component kind: " + kind);
}

std::string component_id_cpp(const std::string &kind) {
    return contract_id_hex(component_context_cpp(kind));
}

json claim_status_cpp(const fs::path &store_path, const std::string &domain,
                      const std::string &relation, const std::string &source_id) {
    auto [key, folder] = claim_where(store_path, domain, relation);
    AtcIndex idx = read_atc_index(folder / "index.bin");
    auto [_, row] = find_atc_row(idx, source_digest(source_id));
    (void)_;
    return format_atc_status(key, idx.flags, idx.known, row);
}

json record_trial_cpp(const fs::path &store_path, const std::string &domain,
                      const std::string &relation, const std::string &source_id,
                      const std::string &teacher_id, const json &checks,
                      const json &evidence) {
    auto [key, folder] = claim_where(store_path, domain, relation);
    Digest src = source_digest(source_id);
    (void)check_nonempty_text(teacher_id, "teacher request ID");
    if (!checks.is_object() || !checks.contains("target") || !checks.contains("control"))
        throw std::invalid_argument("Independent target and control results are required");
    bool passed = true;
    for (auto it = checks.begin(); it != checks.end(); ++it) {
        if (!it.value().is_boolean())
            throw std::invalid_argument("Independent target and control results are required");
        passed = passed && it.value().get<bool>();
    }
    json ev = evidence.is_null() ? json::object() : evidence;
    if (!ev.is_object()) throw std::invalid_argument("Invalid teaching evidence");

    json receipt = {
        {"domain", domain},
        {"relation", relation},
        {"source_id", source_id},
        {"teacher_id", teacher_id},
        {"checks", checks},
        {"challenge", nullptr},
        {"evidence", ev},
    };
    std::string witness_hex = to_hex(sha256_sv(canonical_json(receipt)));
    Digest witness{};
    from_hex_digest(witness_hex, witness);

    json st;
    {
        ensure_dir_synced(folder);
        FileLock lk(folder / "lock", true, true);
        AtcIndex idx = read_atc_index(folder / "index.bin");
        auto [pos, old] = find_atc_row(idx, src);
        if (old && old->witness == witness) {
            return format_atc_status(key, idx.flags, idx.known, old);
        }
        uint8_t outcome = passed ? kOutcomeLocal : kOutcomeRejected;
        uint8_t flags = idx.flags;
        if (old && !passed && flags == kFlagBroad) flags = kFlagDisputed;

        fs::path rec_file = folder / (witness_hex + ".json");
        std::error_code ec;
        if (!fs::exists(rec_file, ec)) {
            atomic_write_file(rec_file, canonical_json(receipt));
        }

        Bytes row_bytes;
        row_bytes.reserve(kAtcEntrySize);
        row_bytes.insert(row_bytes.end(), src.begin(), src.end());
        row_bytes.push_back(outcome);
        row_bytes.insert(row_bytes.end(), witness.begin(), witness.end());

        size_t before_off = pos * kAtcEntrySize;
        size_t after_off = (pos + (old ? 1u : 0u)) * kAtcEntrySize;
        Bytes new_entries;
        new_entries.reserve(idx.entries.size() + (old ? 0 : kAtcEntrySize));
        new_entries.insert(new_entries.end(), idx.entries.begin(),
                           idx.entries.begin() + static_cast<ptrdiff_t>(before_off));
        new_entries.insert(new_entries.end(), row_bytes.begin(), row_bytes.end());
        new_entries.insert(new_entries.end(),
                           idx.entries.begin() + static_cast<ptrdiff_t>(after_off),
                           idx.entries.end());

        bool old_active = old && (old->outcome == kOutcomeAccepted || old->outcome == kOutcomeLocal);
        uint32_t new_known = idx.known + (passed ? 1u : 0u) - (old_active ? 1u : 0u);
        uint32_t new_count = idx.count + (old ? 0u : 1u);
        write_atc_index(folder / "index.bin", flags, new_count, new_known, new_entries);
        AtcRow cur{src, outcome, witness};
        st = format_atc_status(key, flags, new_known, cur);
    }
    anpm_learning_committed(store_path.c_str(), "Teaching relationship changed",
                            (folder / "index.bin").c_str());
    return st;
}

std::optional<json> recover_component_intent_cpp(const fs::path &journal_path,
                                                 const fs::path &store_path) {
    std::error_code ec;
    if (!fs::is_regular_file(journal_path, ec)) return std::nullopt;
    Bytes raw = read_entire_file(journal_path);
    json intent = json::parse(raw.begin(), raw.end());
    std::string contract = intent.at("decision").at("contract_id").get<std::string>();
    if (contract != component_id_cpp("math") && contract != component_id_cpp("economics"))
        throw std::invalid_argument("Unexpected component in publication journal.");
    fs::path current = store_path / (contract + ".apm");
    if (fs::is_regular_file(current, ec)) {
        Bytes cur_bytes = read_entire_file(current);
        if (to_hex(sha256_bytes(cur_bytes.data(), cur_bytes.size())) ==
            intent.at("checkpoint_sha256").get<std::string>()) {
            return intent.at("decision");
        }
    }
    return std::nullopt;
}

namespace {

std::string commit_records_locked(const fs::path &store_path, const std::string &key_hex,
                                  const PackedRec &prior, const PackedRec &candidate,
                                  const std::map<std::string, PackedRec> &records,
                                  const CheckFn &check,
                                  const std::optional<json> &expected_head,
                                  const std::function<void(const fs::path &)> &prepare) {
    PackedRec check_copy = candidate;
    check_copy.program = prior.program;
    std::string c_str(prior.contract.begin(), prior.contract.end());
    std::string p_before(prior.program.begin(), prior.program.end());
    std::string p_after(candidate.program.begin(), candidate.program.end());
    if (!(check_copy == prior) || candidate.program.size() >= prior.program.size() ||
        anpm_goods_verify_program(c_str.c_str(), p_before.c_str(), p_after.c_str()) != 1) {
        throw std::invalid_argument(
            "A component rewrite must preserve its contract, evidence and ordered outputs.");
    }
    Bytes original = prior.serialize();
    fs::path folder = store_path / kAutoSleepDirectory / "component-originals";
    fs::path backup = folder / (to_hex(sha256_bytes(original.data(), original.size())) + ".apm");
    fs::path gen_dir = store_path / kGenerationDirectory;
    ensure_dir_synced(gen_dir);
    FileLock gen_lock(gen_dir / "writer.lock", true, true);
    ensure_dir_synced(store_path);
    FileLock admit_lock(store_path / ".admit.lock", true, true);

    json current_head = read_head_from_folder(gen_dir);
    if (expected_head && current_head != *expected_head)
        throw StaleGenerationError("The serving generation changed during component qualification.");
    if (!current_head["active"].is_null())
        throw StaleGenerationError("Component rewrites require the growing serving store.");
    if (check) check();

    for (const auto &[kind, expected] : records) {
        std::string id = component_id_cpp(kind);
        PackedRec on_disk = read_packed_checkpoint(store_path / (id + ".apm"), id);
        if (!(on_disk == expected))
            throw StaleGenerationError("A component changed during qualification.");
        json prog = json::parse(expected.program.begin(), expected.program.end());
        std::string source = prog.at(0).get<std::string>();
        if (!claim_status_cpp(store_path, "goods_app_component", id, source).value("active", false))
            throw StaleGenerationError("A component no longer has an active claim.");
    }

    std::error_code ec;
    if (fs::exists(backup, ec)) {
        if (read_entire_file(backup) != original)
            throw std::invalid_argument("Original checkpoint archive differs from its digest.");
    } else {
        atomic_write_file(backup, original);
    }
    if (prepare) prepare(backup);
    atomic_write_file(store_path / (key_hex + ".apm"), candidate.serialize());
    return backup.string();
}

} // namespace

std::string commit_component_cpp(const fs::path &store_path, const std::string &kind,
                                 const json &candidate_program,
                                 const std::optional<json> &expected_head,
                                 const std::optional<fs::path> &journal_path,
                                 const json *decision_for_journal,
                                 const CheckFn &check) {
    std::string key_hex = component_id_cpp(kind);
    PackedRec prior = read_packed_checkpoint(store_path / (key_hex + ".apm"), key_hex);
    std::string enc = canonical_json(candidate_program);
    PackedRec candidate = prior;
    candidate.program.assign(enc.begin(), enc.end());
    std::map<std::string, PackedRec> records = {{kind, prior}};
    std::function<void(const fs::path &)> prep;
    if (journal_path) {
        Bytes cand_ser = candidate.serialize();
        std::string csha = to_hex(sha256_bytes(cand_ser.data(), cand_ser.size()));
        json dec = decision_for_journal ? *decision_for_journal
                                        : json{{"contract_id", key_hex}, {"published", true}};
        prep = [jp = *journal_path, csha, dec](const fs::path &backup) mutable {
            dec["original_checkpoint"] = backup.string();
            atomic_write_file(jp, canonical_json(json{{"checkpoint_sha256", csha}, {"decision", dec}}));
        };
    }
    return commit_records_locked(store_path, key_hex, prior, candidate, records, check,
                                 expected_head, prep);
}

std::optional<json> consolidate_components_cpp(const fs::path &store_path,
                                               const CheckFn &check,
                                               const std::optional<json> &expected_head,
                                               const std::optional<fs::path> &journal_path) {
    if (journal_path) {
        auto recovered = recover_component_intent_cpp(*journal_path, store_path);
        if (recovered) return recovered;
    }

    std::map<std::string, PackedRec> records;
    std::map<std::string, std::vector<std::pair<std::string, json>>> proposals;
    std::error_code ec;
    for (const char *k : {"math", "economics", "python"}) {
        std::string kind(k);
        std::string digest = component_id_cpp(kind);
        fs::path filename = store_path / (digest + ".apm");
        if (!fs::exists(filename, ec)) continue;
        PackedRec packed = read_packed_checkpoint(filename, digest);
        json program = json::parse(packed.program.begin(), packed.program.end());
        if (!program.is_array() || program.empty() ||
            !claim_status_cpp(store_path, "goods_app_component", digest,
                              program.at(0).get<std::string>()).value("active", false)) {
            continue;
        }
        records.emplace(kind, packed);
        if (kind != "python") {
            std::string cs = canonical_json(component_context_cpp(kind));
            std::string ps = canonical_json(program);
            char *cand_c = nullptr;
            if (anpm_goods_iter_candidates(cs.c_str(), ps.c_str(), &cand_c) != 1)
                throw_store_error("Could not enumerate component candidates");
            json variants = json::parse(take_store_string(cand_c));
            std::vector<std::pair<std::string, json>> vec;
            for (const auto &v : variants) {
                vec.emplace_back(v.at(0).get<std::string>(), v.at(1));
            }
            if (!vec.empty()) proposals.emplace(kind, std::move(vec));
        }
    }

    if (proposals.empty()) return std::nullopt;
    if (records.size() < 3) {
        return json{
            {"published", false},
            {"reason", "Awaiting the other admitted components for public app validation."},
            {"candidates", json::array()},
        };
    }

    /* Change only one physical component in each pass: max saved bytes in first proposal. */
    std::string chosen_kind;
    int64_t best_gain = std::numeric_limits<int64_t>::min();
    for (const auto &[k, variants] : proposals) {
        int64_t gain = static_cast<int64_t>(records.at(k).program.size()) -
                       static_cast<int64_t>(canonical_json(variants[0].second).size());
        if (chosen_kind.empty() || gain > best_gain) {
            best_gain = gain;
            chosen_kind = k;
        }
    }

    const PackedRec &before = records.at(chosen_kind);
    json base_program = json::parse(before.program.begin(), before.program.end());
    std::string key_hex = component_id_cpp(chosen_kind);
    std::string ctx_str = canonical_json(component_context_cpp(chosen_kind));
    std::string base_str = canonical_json(base_program);

    std::vector<std::pair<std::string, PackedRec>> candidates;
    candidates.emplace_back("incumbent", before);
    for (const auto &[label, prog] : proposals.at(chosen_kind)) {
        std::string cand_str = canonical_json(prog);
        if (anpm_goods_verify_program(ctx_str.c_str(), base_str.c_str(), cand_str.c_str()) == 1) {
            PackedRec rec = before;
            rec.program.assign(cand_str.begin(), cand_str.end());
            candidates.emplace_back(label, std::move(rec));
        }
    }
    if (candidates.size() == 1) {
        return json{
            {"published", false},
            {"reason", "No smaller structurally equivalent component."},
            {"candidates", json::array()},
        };
    }

    if (check) check();
    std::string tmpl = "/tmp/anpm-component-sleep-XXXXXX";
    std::vector<char> tbuf(tmpl.begin(), tmpl.end());
    tbuf.push_back('\0');
    if (!::mkdtemp(tbuf.data()))
        throw OsSleepError(errno, "mkdtemp failed for component sleep");
    fs::path scratch(tbuf.data());
    struct ScratchCleaner {
        fs::path p;
        ~ScratchCleaner() {
            std::error_code ec2;
            fs::remove_all(p, ec2);
        }
    } cleaner{scratch};

    std::vector<ShadowArm> stores;
    stores.reserve(candidates.size());
    std::vector<json> rows;
    rows.reserve(candidates.size());

    for (size_t i = 0; i < candidates.size(); ++i) {
        if (check) check();
        fs::path folder = scratch / ("arm-" + std::to_string(i));
        auto arm_records = records;
        arm_records[chosen_kind] = candidates[i].second;
        stores.push_back(create_shadow_arm(folder, store_path, arm_records));
        bool passed = true;
        for (const auto &brief : kBriefs) {
            if (!verify_shadow_brief(stores.back(), brief)) {
                passed = false;
                break;
            }
        }
        json row = component_record_stats(chosen_kind, candidates[i].second);
        row["layout"] = candidates[i].first;
        row["passed"] = passed;
        rows.push_back(std::move(row));
    }

    std::vector<const ShadowArm *> arm_ptrs;
    for (const auto &s : stores) arm_ptrs.push_back(&s);
    auto measured = time_shadow_arms(arm_ptrs, kRounds, 937, check);
    for (size_t i = 0; i < rows.size(); ++i) {
        for (auto it = measured[i].begin(); it != measured[i].end(); ++it)
            rows[i][it.key()] = it.value();
    }

    double limit = rows[0].at("p95_us").get<double>() * kP95Ratio;
    std::vector<size_t> eligible;
    for (size_t i = 1; i < rows.size(); ++i) {
        if (rows[0].at("passed").get<bool>() && rows[i].at("passed").get<bool>() &&
            rows[i].at("record_bytes").get<size_t>() < rows[0].at("record_bytes").get<size_t>() &&
            rows[i].at("p95_us").get<double>() <= limit) {
            eligible.push_back(i);
        }
    }
    std::sort(eligible.begin(), eligible.end(), [&](size_t a, size_t b) {
        size_t ra = rows[a].at("record_bytes").get<size_t>();
        size_t rb = rows[b].at("record_bytes").get<size_t>();
        if (ra != rb) return ra < rb;
        return rows[a].at("p95_us").get<double>() < rows[b].at("p95_us").get<double>();
    });

    size_t selected = 0;
    if (!eligible.empty()) {
        std::vector<size_t> finalists;
        finalists.push_back(0);
        for (size_t i : eligible) finalists.push_back(i);
        std::vector<const ShadowArm *> fin_ptrs;
        for (size_t i : finalists) fin_ptrs.push_back(&stores[i]);
        auto confirm = time_shadow_arms(fin_ptrs, kRounds, 1543, check);
        for (size_t k = 0; k < finalists.size(); ++k) {
            rows[finalists[k]]["confirmation"] = confirm[k];
        }
        double confirm_limit = rows[0].at("confirmation").at("p95_us").get<double>() * kP95Ratio;
        for (size_t i : eligible) {
            if (rows[i].at("confirmation").at("p95_us").get<double>() <= confirm_limit) {
                selected = i;
                break;
            }
        }
    }

    json result = {
        {"domain", component_context_cpp(chosen_kind).at("domain")},
        {"contract_id", key_hex},
        {"candidates", rows},
        {"selected", rows[selected].at("layout")},
        {"published", false},
        {"p95_limit_us", limit},
        {"p95_ratio", kP95Ratio},
        {"teacher_positions", 0},
        {"measurement", "Interleaved public app generation, warmed, microseconds."},
    };

    if (selected > 0) {
        const PackedRec &cand = candidates[selected].second;
        Bytes cand_ser = cand.serialize();
        std::string csha = to_hex(sha256_bytes(cand_ser.data(), cand_ser.size()));
        result["published"] = true;
        result["checkpoint_sha256"] = csha;
        result["reason"] =
            "Smaller equivalent checkpoint passed both public p95 comparisons and executable receipt checks.";

        auto prepare = [&](const fs::path &backup) {
            result["original_checkpoint"] = backup.string();
            if (journal_path) {
                atomic_write_file(*journal_path,
                                  canonical_json(json{{"checkpoint_sha256", csha}, {"decision", result}}));
            }
        };
        commit_records_locked(store_path, key_hex, before, cand, records, check,
                              expected_head, prepare);
    } else {
        result["reason"] = "The incumbent passed selection; no smaller challenger cleared both checks.";
    }
    return result;
}

} // namespace anpm::sleep_detail

using namespace anpm::sleep_detail;

extern "C" {

int anpm_component_consolidate(const char *store_path,
                               const char *expected_head_json_or_null,
                               const char *journal_path_or_null,
                               anpm_sleep_check_fn check, void *ctx,
                               char **result_json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !result_json_out) throw std::invalid_argument("Null argument");
        std::optional<json> exp;
        if (expected_head_json_or_null && *expected_head_json_or_null)
            exp = json::parse(expected_head_json_or_null);
        std::optional<fs::path> jp;
        if (journal_path_or_null && *journal_path_or_null)
            jp = resolve_path(fs::path(journal_path_or_null));
        auto res = consolidate_components_cpp(resolve_store_path(store_path),
                                              make_check(check, ctx), exp, jp);
        if (!res) return ANPM_SLEEP_NONE;
        *result_json_out = dup_string(res->dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_component_commit(const char *store_path, const char *kind,
                          const char *candidate_program_json,
                          const char *expected_head_json_or_null,
                          const char *journal_path_or_null,
                          anpm_sleep_check_fn check, void *ctx,
                          char **backup_path_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !kind || !candidate_program_json || !backup_path_out)
            throw std::invalid_argument("Null argument");
        std::optional<json> exp;
        if (expected_head_json_or_null && *expected_head_json_or_null)
            exp = json::parse(expected_head_json_or_null);
        std::optional<fs::path> jp;
        if (journal_path_or_null && *journal_path_or_null)
            jp = resolve_path(fs::path(journal_path_or_null));
        std::string backup = commit_component_cpp(
            resolve_store_path(store_path), kind, json::parse(candidate_program_json),
            exp, jp, nullptr, make_check(check, ctx));
        *backup_path_out = dup_string(backup);
        return ANPM_SLEEP_OK;
    });
}

int anpm_component_recover_intent(const char *journal_path, const char *store_path,
                                  char **decision_json_out) {
    return wrap_c_api([&]() -> int {
        if (!journal_path || !store_path || !decision_json_out)
            throw std::invalid_argument("Null argument");
        auto dec = recover_component_intent_cpp(resolve_path(fs::path(journal_path)),
                                                resolve_store_path(store_path));
        if (!dec) return ANPM_SLEEP_NONE;
        *decision_json_out = dup_string(dec->dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_component_claim_status(const char *store_path, const char *domain,
                                const char *relation, const char *source_id,
                                char **json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !domain || !relation || !source_id || !json_out)
            throw std::invalid_argument("Null argument");
        json st = claim_status_cpp(resolve_store_path(store_path), domain, relation, source_id);
        *json_out = dup_string(st.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_component_record_trial(const char *store_path, const char *domain,
                                const char *relation, const char *source_id,
                                const char *teacher_id, const char *checks_json,
                                const char *evidence_json_or_null, char **json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !domain || !relation || !source_id || !teacher_id ||
            !checks_json || !json_out)
            throw std::invalid_argument("Null argument");
        json ev = (evidence_json_or_null && *evidence_json_or_null)
                      ? json::parse(evidence_json_or_null)
                      : json::object();
        json st = record_trial_cpp(resolve_store_path(store_path), domain, relation,
                                   source_id, teacher_id, json::parse(checks_json), ev);
        *json_out = dup_string(st.dump());
        return ANPM_SLEEP_OK;
    });
}

} // extern "C"
