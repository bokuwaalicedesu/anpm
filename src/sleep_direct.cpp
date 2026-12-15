#include "sleep_internal.hpp"

#include <algorithm>
#include <array>
#include <cerrno>
#include <cstring>
#include <map>
#include <set>
#include <sstream>
#include <sys/stat.h>

namespace anpm::sleep_detail {

/* ============================================================================
 * PackedRec helpers
 * ============================================================================ */

Bytes PackedRec::serialize() const {
    Bytes body;
    body.reserve(28 + contract.size() + program.size() + provenance.size() +
                 nodes.size() + edges.size() + 32);
    static constexpr char kMagic[8] = {'A', 'N', 'P', 'M', 'r', 'a', 'm', '2'};
    body.insert(body.end(), kMagic, kMagic + 8);
    for (size_t n : {contract.size(), program.size(), provenance.size(), nodes.size(), edges.size()})
        append_u32le(body, static_cast<uint32_t>(n));
    for (const Bytes *part : {&contract, &program, &provenance, &nodes, &edges})
        body.insert(body.end(), part->begin(), part->end());
    auto sig = sha256_bytes(body.data(), body.size());
    body.insert(body.end(), sig.begin(), sig.end());
    return body;
}

json PackedRec::executable_fields() const {
    if (!nodes.empty()) {
        char *out = nullptr;
        if (anpm_graph_unpack(nodes.data(), nodes.size(), edges.data(), edges.size(), &out) != 1)
            throw_store_error("Could not unpack packed graph");
        json g = json::parse(take_store_string(out));
        json prog = json::array();
        for (const auto &n : g.at("nodes")) prog.push_back(n.at("op"));
        return {{"graph", std::move(g)}, {"program", std::move(prog)}};
    }
    return {{"program", json::parse(program.begin(), program.end())}};
}

json PackedRec::to_public(bool include_evidence) const {
    json out = executable_fields();
    out["contract"] = json::parse(contract.begin(), contract.end());
    if (include_evidence) {
        char *ev_c = nullptr;
        if (anpm_store_evidence_unpack(provenance.data(), provenance.size(), &ev_c) != 1)
            throw_store_error("Could not unpack provenance");
        out["provenance"] = json::parse(take_store_string(ev_c));
    } else {
        out["provenance"] = json::object();
    }
    return out;
}

size_t PackedRec::resident_weight() const {
    /* Mirrors HotEntry::weight() / RamAdmissions._weight */
    return 32 + 128 + program.size() + nodes.size() + edges.size();
}

PackedRec read_packed_checkpoint(const fs::path &file, const std::string &expected_hex) {
    char *out_c = nullptr;
    if (anpm_store_checkpoint_read(file.c_str(), expected_hex.c_str(), &out_c) != 1)
        throw_store_error("Could not read checkpoint");
    json d = json::parse(take_store_string(out_c));
    PackedRec rec;
    if (!from_hex(d.at("contract_hex").get<std::string>(), rec.contract) ||
        !from_hex(d.at("program_hex").get<std::string>(), rec.program) ||
        !from_hex(d.at("provenance_hex").get<std::string>(), rec.provenance) ||
        !from_hex(d.at("nodes_hex").get<std::string>(), rec.nodes) ||
        !from_hex(d.at("edges_hex").get<std::string>(), rec.edges)) {
        throw std::invalid_argument("Malformed hex in checkpoint");
    }
    char *ev_c = nullptr;
    if (anpm_store_evidence_unpack(rec.provenance.data(), rec.provenance.size(), &ev_c) != 1)
        throw_store_error("Could not unpack checkpoint evidence");
    std::string ev_s = take_store_string(ev_c);
    rec.numeric_qualified = (anpm_store_numeric_qualified(ev_s.c_str()) == 1);
    return rec;
}

/* ============================================================================
 * DirectOwner & DirectImageCpp (moc_sleep_direct.py)
 * ============================================================================ */

namespace {

void check_direct_status(int st) {
    if (st == ANPM_NUMERIC_RANGE)
        throw NativeRangeSleepError("The calculation requires the arbitrary-precision executor");
    if (st != ANPM_OK)
        throw std::invalid_argument("C++ direct image rejected the request (status " +
                                    std::to_string(st) + ")");
}

uint8_t name_index(const std::string &name) {
    for (uint8_t i = 0; i < kExprNames.size(); ++i) {
        if (name == kExprNames[i]) return i;
    }
    throw std::invalid_argument("Unknown expression opcode: " + name);
}

std::string python_pattern_repr(const Pattern &pattern) {
    std::ostringstream oss;
    oss << "(";
    for (size_t i = 0; i < pattern.size(); ++i) {
        if (i > 0) oss << ", ";
        oss << "(" << static_cast<unsigned>(pattern[i].op) << ", (";
        const auto &in = pattern[i].inputs;
        for (size_t j = 0; j < in.size(); ++j) {
            if (j > 0) oss << ", ";
            oss << static_cast<unsigned>(in[j]);
        }
        if (in.size() == 1) oss << ",";
        oss << "))";
    }
    if (pattern.size() == 1) oss << ",";
    oss << ")";
    return oss.str();
}

json decode_direct_node(const DirectOwner &owner, uint32_t row, uint32_t ordinal) {
    anpm_node out{};
    check_direct_status(anpm_direct_node(owner.ptr, owner.size, row, ordinal, &out));
    if (out.op >= kExprNames.size())
        throw std::invalid_argument("Direct node opcode out of bounds");
    std::string op = kExprNames[out.op];
    if (op == "1" || op == "100") {
        return {{"op", "constant"}, {"value", op}, {"inputs", json::array()}};
    }
    if (out.op >= 4 && out.op <= 7) {
        return {{"op", op}, {"inputs", json::array({out.lhs, out.rhs})}};
    }
    return {{"op", op}, {"inputs", json::array()}};
}

struct DirectSig {
    std::string shape;
    std::set<std::string> roles;
    bool work = false;
};

DirectSig direct_signature(const DirectOwner &owner, uint32_t row, const json &contract,
                           uint32_t output_idx) {
    std::vector<DirectSig> seen;
    seen.reserve(output_idx + 1);
    for (uint32_t i = 0; i <= output_idx; ++i) {
        json node = decode_direct_node(owner, row, i);
        std::string op = node.at("op").get<std::string>();
        const auto &in = node.at("inputs");
        json shape_json;
        std::set<std::string> roles;
        bool work = !in.empty();
        if (work) {
            const auto &l = seen.at(in.at(0).get<size_t>());
            const auto &r = seen.at(in.at(1).get<size_t>());
            shape_json = json::array({op, l.shape, r.shape});
            roles = l.roles;
            roles.insert(r.roles.begin(), r.roles.end());
        } else if (op == "constant") {
            shape_json = json::array({"constant", node.at("value")});
        } else {
            std::string role = numeric_semantic_leaf(op, contract);
            shape_json = json::array({"slot", role});
            roles.insert(role);
        }
        seen.push_back(DirectSig{to_hex(sha256_sv(canonical_json(shape_json))), std::move(roles), work});
    }
    return seen.back();
}

struct PreparedDirect {
    std::shared_ptr<DirectOwner> owner;
    std::vector<std::string> ids;
    std::vector<std::string> fam_units;
    std::vector<std::string> bound_units;
    std::vector<uint32_t> outputs;
    std::vector<uint32_t> arithmetic;
    uint32_t capacity = 0;
    std::vector<anpm_direct_call> calls;
    std::vector<anpm_direct_wire> wires;
    std::vector<anpm_binding> inputs;
    std::map<std::tuple<std::string, uint32_t, std::string, uint32_t>, LinkRec> links;

    PreparedDirect(const DirectImageCpp &image, const fs::path &store_path, const json &parts,
                   const std::map<std::string, std::vector<LinkRec>> &by_target) {
        if (!image.is_open()) throw std::invalid_argument("Closed generation");
        owner = image.owner;
        if (!parts.is_array() || parts.empty() || parts.size() > 32)
            throw std::invalid_argument(
                "Direct request requires between one and 32 eligible roots in this generation");
        std::map<std::string, uint32_t> unit_ids = {{"USD", 1u}};
        std::vector<json> contracts;
        contracts.reserve(parts.size());

        for (size_t ti = 0; ti < parts.size(); ++ti) {
            const auto &part = parts[ti];
            const auto &b = part.at("bindings");
            const auto &c = part.at("contract");
            std::string cid = contract_id_hex(c);
            Digest key{};
            from_hex_digest(cid, key);
            anpm_direct_view view{};
            if (!image.lookup_view(key, view) || view.logical_count == 0)
                throw std::invalid_argument(
                    "Direct request requires between one and 32 eligible roots in this generation");
            std::string fam = numeric_family(c);
            ids.push_back(cid);
            fam_units.push_back(fam);
            outputs.push_back(view.output);
            arithmetic.push_back(view.arithmetic_mask);
            capacity += view.logical_count;
            contracts.push_back(c);

            std::string unit;
            if (b.contains("unit") && b["unit"].is_string())
                unit = b["unit"].get<std::string>();
            else if (fam == "USD")
                unit = "USD";
            if (unit == "dollars") unit = "USD";
            if (unit.empty() || (fam == "USD" && unit != "USD"))
                throw std::invalid_argument("Missing or incompatible quantity unit");
            bound_units.push_back(unit);
            auto [uit, _] = unit_ids.emplace(unit, static_cast<uint32_t>(unit_ids.size() + 1));
            (void)_;
            BigRat base = BigRat::from_json(b.at("base"));
            BigRat param = BigRat::from_json(fam == "USD" ? b.at("parameter") : b.at("rate"));
            anpm_ratio rb{}, rp{};
            if (!base.to_anpm_ratio(rb) || !param.to_anpm_ratio(rp))
                throw NativeRangeSleepError("Operand outside the native rational range");
            inputs.push_back(anpm_binding{rb, rp, uit->second});

            uint32_t kind = (fam == "quantity") ? 0u
                            : (c.at("operation") == "flat_fee" ? 2u : 1u);
            calls.push_back(anpm_direct_call{view.row, kind});

            auto lit = by_target.find(cid);
            if (lit != by_target.end()) {
                for (const auto &link : lit->second) {
                    for (size_t si = ti; si-- > 0;) {
                        if (ids[si] != link.parent || ids[ti] == ids[si]) continue;
                        if (!store_path.empty() &&
                            !link_resolve_cpp(store_path, contracts[si], link.role, c,
                                              link.input_type, link.output_type)) {
                            continue;
                        }
                        auto p = image.ports(link, contracts[si], c);
                        if (p) {
                            uint32_t mask = 0;
                            std::istringstream iss(link.input_type);
                            std::string tok;
                            while (std::getline(iss, tok, ',')) {
                                if (tok == "base") mask |= 1u;
                                else if (tok == "rate") mask |= 2u;
                                else if (tok == "fee") mask |= 4u;
                            }
                            wires.push_back(anpm_direct_wire{
                                static_cast<uint32_t>(si), p->first,
                                static_cast<uint32_t>(ti), p->second, mask});
                            links[{ids[si], p->first, ids[ti], p->second}] = link;
                        }
                    }
                }
            }
        }
    }

    DirectRunResult run() const {
        std::vector<anpm_trace> events(capacity);
        uint32_t count = 0, ops = 0, descents = 0;
        check_direct_status(anpm_direct_run(
            owner->ptr, owner->size, calls.data(), static_cast<uint32_t>(calls.size()),
            wires.empty() ? nullptr : wires.data(), static_cast<uint32_t>(wires.size()),
            inputs.data(), events.data(), capacity, &count, &ops, &descents));

        json out = json::array();
        for (size_t s = 0; s < ids.size(); ++s) {
            out.push_back({{"node_values", json::object()},
                           {"executed_nodes", json::array()},
                           {"operations", 0},
                           {"reused", json::array()}});
        }
        for (uint32_t i = 0; i < count; ++i) {
            const auto &ev = events[i];
            BigRat val(ev.value.num, ev.value.den);
            auto &row = out[ev.slot];
            row["node_values"][std::to_string(ev.node)] = val.to_string();
            row["executed_nodes"].push_back(ev.node);
            if (ev.from_slot != kNoNode) {
                const std::string &src = ids[ev.from_slot];
                const std::string &dst = ids[ev.slot];
                const auto &link = links.at({src, ev.from_node, dst, ev.node});
                row["reused"].push_back({
                    {"parent", src},
                    {"target", dst},
                    {"role", link.role},
                    {"source_node", ev.from_node},
                    {"target_node", ev.node},
                    {"source_id", src + "/" + std::to_string(ev.from_node)},
                    {"target_id", dst + "/" + std::to_string(ev.node)},
                    {"value", val.to_string()},
                    {"unit", link.output_type == "quantity" ? bound_units[ev.slot] : std::string("ratio")},
                });
            } else if (arithmetic[ev.slot] & (uint32_t(1) << ev.node)) {
                row["operations"] = row["operations"].get<int>() + 1;
            }
        }
        for (size_t s = 0; s < ids.size(); ++s) {
            out[s]["value"] = out[s]["node_values"].at(std::to_string(outputs[s]));
        }
        return DirectRunResult{std::move(out), descents, ops};
    }

    uint64_t clock(uint32_t repetitions) const {
        if (repetitions == 0) throw std::invalid_argument("Invalid repeat count");
        std::vector<anpm_trace> events(capacity);
        uint64_t ns = 0;
        check_direct_status(anpm_direct_clock(
            owner->ptr, owner->size, calls.data(), static_cast<uint32_t>(calls.size()),
            wires.empty() ? nullptr : wires.data(), static_cast<uint32_t>(wires.size()),
            inputs.data(), events.data(), capacity, repetitions, &ns));
        return ns;
    }
};

} // namespace

DirectOwner::DirectOwner(const uint8_t *blob, size_t len) : size(len) {
    if (!blob || len == 0) throw std::invalid_argument("Invalid direct image bytes");
    check_direct_status(anpm_direct_open(blob, len, &ptr));
}

DirectOwner::~DirectOwner() {
    if (ptr) anpm_direct_close(ptr);
}

DirectImageCpp::DirectImageCpp(const uint8_t *blob, size_t len)
    : owner(std::make_shared<DirectOwner>(blob, len)) {}

bool DirectImageCpp::lookup_view(const Digest &key, anpm_direct_view &out) const {
    if (!owner) throw std::invalid_argument("Closed generation");
    uint32_t found = 0;
    check_direct_status(anpm_direct_lookup(owner->ptr, owner->size, key.data(), &out, &found));
    return found != 0;
}

std::optional<json> DirectImageCpp::lookup_execution_id(const Digest &key) const {
    anpm_direct_view view{};
    if (!lookup_view(key, view)) return std::nullopt;
    if (view.logical_count > 0) {
        json nodes = json::array();
        json prog = json::array();
        for (uint32_t i = 0; i < view.logical_count; ++i) {
            json n = decode_direct_node(*owner, view.row, i);
            prog.push_back(n.at("op"));
            nodes.push_back(std::move(n));
        }
        json graph = {
            {"nodes", std::move(nodes)},
            {"schema", kExprSchema},
            {"output", view.output},
        };
        return json{{"graph", std::move(graph)},
                    {"program", std::move(prog)},
                    {"numeric_qualified", true}};
    }
    const uint32_t n = view.node_bytes;
    const uint32_t e = view.edge_bytes;
    PackedRec rec;
    if (n > 0) {
        rec.nodes.assign(view.data, view.data + n);
        rec.edges.assign(view.data + n, view.data + n + e);
    } else {
        rec.program.assign(view.data, view.data + e);
    }
    rec.numeric_qualified = (view.qualified != 0);
    json out = rec.executable_fields();
    out["numeric_qualified"] = rec.numeric_qualified;
    return out;
}

std::optional<json> DirectImageCpp::lookup_execution(const json &contract) const {
    Digest key = sha256_sv(canonical_json(contract));
    return lookup_execution_id(key);
}

json DirectImageCpp::stats() const {
    if (!owner) throw std::invalid_argument("Closed generation");
    return {
        {"requested_bytes", owner->size},
        {"usable_bytes", anpm_direct_capacity(owner->ptr)},
        {"scratch_bytes", anpm_direct_scratch()},
        {"plan_bytes", 0},
    };
}

std::optional<std::pair<uint32_t, uint32_t>>
DirectImageCpp::ports(const LinkRec &link, const json &parent_contract,
                      const json &target_contract) const {
    if (!owner || link.role.rfind(kExprPrefix, 0) != 0) return std::nullopt;
    try {
        std::string pcid = contract_id_hex(parent_contract);
        std::string tcid = contract_id_hex(target_contract);
        if (link.parent != pcid || link.target != tcid) return std::nullopt;
        Digest pk{}, tk{};
        from_hex_digest(pcid, pk);
        from_hex_digest(tcid, tk);
        anpm_direct_view pv{}, tv{};
        if (!lookup_view(pk, pv) || !lookup_view(tk, tv) ||
            pv.logical_count == 0 || tv.logical_count == 0) {
            return std::nullopt;
        }
        std::string rest = link.role.substr(std::strlen(kExprPrefix));
        auto d1 = rest.find('.');
        if (d1 == std::string::npos) return std::nullopt;
        auto d2 = rest.find('.', d1 + 1);
        if (d2 == std::string::npos || rest.find('.', d2 + 1) != std::string::npos)
            return std::nullopt;
        std::string sa = rest.substr(0, d1);
        std::string sb = rest.substr(d1 + 1, d2 - d1 - 1);
        std::string shape = rest.substr(d2 + 1);
        for (char ch : sa) if (!std::isdigit(static_cast<unsigned char>(ch))) return std::nullopt;
        for (char ch : sb) if (!std::isdigit(static_cast<unsigned char>(ch))) return std::nullopt;
        uint32_t ai = static_cast<uint32_t>(std::stoul(sa));
        uint32_t bi = static_cast<uint32_t>(std::stoul(sb));
        if (std::to_string(ai) != sa || std::to_string(bi) != sb ||
            ai >= pv.logical_count || bi >= tv.logical_count) {
            return std::nullopt;
        }
        auto ss = direct_signature(*owner, pv.row, parent_contract, ai);
        auto ts = direct_signature(*owner, tv.row, target_contract, bi);
        if (ss.shape != shape || ts.shape != shape || !ss.work || !ts.work ||
            ss.roles.empty() || ss.roles != ts.roles) {
            return std::nullopt;
        }
        if (numeric_family(parent_contract) == "USD" &&
            numeric_family(target_contract) != "USD" && ss.roles.count("base")) {
            return std::nullopt;
        }
        std::string expected_in;
        for (const auto &r : ss.roles) {
            if (!expected_in.empty()) expected_in.push_back(',');
            expected_in += r;
        }
        std::string expected_out =
            (ss.roles.count("base") || ss.roles.count("fee")) ? "quantity" : "ratio";
        if (link.input_type != expected_in || link.output_type != expected_out)
            return std::nullopt;
        return std::make_pair(ai, bi);
    } catch (...) {
        return std::nullopt;
    }
}

DirectRunResult DirectImageCpp::run_direct(
    const fs::path &store_path, const json &parts,
    const std::map<std::string, std::vector<LinkRec>> &by_target) const {
    return PreparedDirect(*this, store_path, parts, by_target).run();
}

uint64_t DirectImageCpp::clock_direct(
    const fs::path &store_path, const json &parts,
    const std::map<std::string, std::vector<LinkRec>> &by_target,
    uint32_t repetitions) const {
    return PreparedDirect(*this, store_path, parts, by_target).clock(repetitions);
}

/* ============================================================================
 * Offline Layout Discovery & Packing (moc_sleep.py)
 * ============================================================================ */

std::vector<RootRec> load_roots_cpp(const fs::path &store_path, const CheckFn &check) {
    std::vector<fs::path> files;
    std::error_code ec;
    if (fs::is_directory(store_path, ec)) {
        for (const auto &entry : fs::directory_iterator(store_path)) {
            if (entry.path().extension() == ".apm") files.push_back(entry.path());
        }
    }
    std::sort(files.begin(), files.end());
    std::vector<RootRec> roots;
    roots.reserve(files.size());
    for (const auto &file : files) {
        if (check) check();
        std::string hex = file.stem().string();
        Digest key{};
        if (!from_hex_digest(hex, key))
            throw std::invalid_argument("Invalid contract digest filename: " + file.string());
        PackedRec rec = read_packed_checkpoint(file, hex);
        json contract = json::parse(rec.contract.begin(), rec.contract.end());
        json pub = rec.to_public(false);
        Pattern pattern;
        if (pub.contains("graph") && pub["graph"].is_object() &&
            pub["graph"].value("schema", "") == kExprSchema && rec.numeric_qualified) {
            try {
                const auto &graph = pub["graph"];
                (void)analyze_numeric_graph(contract, graph);
                for (const auto &node : graph.at("nodes")) {
                    std::string op = node.at("op").get<std::string>();
                    if (op == "constant") {
                        op = node.at("value").get<std::string>();
                    } else if (op == "parameter" &&
                               numeric_semantic_leaf(op, contract) == "rate") {
                        op = "rate";
                    }
                    PatternStep step;
                    step.op = name_index(op);
                    for (const auto &ref : node.at("inputs"))
                        step.inputs.push_back(static_cast<uint8_t>(ref.get<uint32_t>()));
                    pattern.push_back(std::move(step));
                }
            } catch (const std::exception &) {
                pattern.clear();
            }
        }
        struct stat st {};
        if (::stat(file.c_str(), &st) != 0)
            throw OsSleepError(errno, "Cannot stat " + file.string());
        int64_t mtime_ns = static_cast<int64_t>(st.st_mtim.tv_sec) * 1000000000LL +
                           static_cast<int64_t>(st.st_mtim.tv_nsec);
        roots.push_back(RootRec{key, hex, std::move(contract), std::move(rec),
                                mtime_ns, std::move(pattern)});
    }
    return roots;
}

std::vector<OverlapGroup> discover_groups_cpp(
    const std::vector<RootRec> &roots, const CheckFn &check,
    const std::map<std::string, size_t> *priority) {
    std::vector<size_t> order(roots.size());
    for (size_t i = 0; i < roots.size(); ++i) order[i] = i;
    if (priority == nullptr) {
        std::sort(order.begin(), order.end(), [&](size_t a, size_t b) {
            if (roots[a].changed_ns != roots[b].changed_ns)
                return roots[a].changed_ns > roots[b].changed_ns;
            return roots[a].key < roots[b].key;
        });
    } else {
        std::sort(order.begin(), order.end(), [&](size_t a, size_t b) {
            return priority->at(roots[a].key_hex) < priority->at(roots[b].key_hex);
        });
    }

    std::map<Pattern, std::vector<GroupSite>> groups;
    for (size_t ridx : order) {
        if (check) check();
        const auto &root = roots[ridx];
        std::vector<std::set<size_t>> deps;
        deps.reserve(root.pattern.size());
        for (size_t i = 0; i < root.pattern.size(); ++i) {
            std::set<size_t> closure = {i};
            for (uint8_t j : root.pattern[i].inputs) {
                closure.insert(deps[j].begin(), deps[j].end());
            }
            size_t first = *closure.begin();
            bool has_refs = !root.pattern[i].inputs.empty();
            bool contiguous = (closure.size() == i - first + 1);
            deps.push_back(std::move(closure));
            if (!has_refs || !contiguous) continue;
            Pattern pat;
            pat.reserve(i - first + 1);
            for (size_t k = first; k <= i; ++k) {
                PatternStep step;
                step.op = root.pattern[k].op;
                for (uint8_t j : root.pattern[k].inputs)
                    step.inputs.push_back(static_cast<uint8_t>(j - first));
                pat.push_back(std::move(step));
            }
            groups[std::move(pat)].push_back(GroupSite{ridx, first, i});
        }
    }

    const Pattern kRateFraction = {
        {1, {}}, {3, {}}, {7, {0, 1}},
    };
    const Pattern kPercentageAmount = {
        {0, {}}, {1, {}}, {3, {}}, {7, {1, 2}}, {6, {0, 3}},
    };

    std::vector<OverlapGroup> supported;
    for (auto &[pat, sites] : groups) {
        std::set<Digest> distinct_roots;
        for (const auto &s : sites) distinct_roots.insert(roots[s.root_index].key);
        if (distinct_roots.size() < 2) continue;
        std::string name;
        if (pat == kRateFraction) {
            name = "rate_fraction";
        } else if (pat == kPercentageAmount) {
            name = "percentage_amount";
        } else {
            name = "expression_" + to_hex(sha256_sv(python_pattern_repr(pat))).substr(0, 12);
        }
        supported.push_back(OverlapGroup{std::move(name), pat, std::move(sites)});
    }

    std::sort(supported.begin(), supported.end(), [&](const OverlapGroup &a, const OverlapGroup &b) {
        auto score_primary = [&](const OverlapGroup &g) -> int64_t {
            if (priority == nullptr) {
                int64_t best = roots[g.sites[0].root_index].changed_ns;
                for (const auto &s : g.sites)
                    best = std::max(best, roots[s.root_index].changed_ns);
                return -best;
            }
            size_t best = priority->at(roots[g.sites[0].root_index].key_hex);
            for (const auto &s : g.sites)
                best = std::min(best, priority->at(roots[s.root_index].key_hex));
            return static_cast<int64_t>(best);
        };
        int64_t pa = score_primary(a), pb = score_primary(b);
        if (pa != pb) return pa < pb;
        int64_t sa = -static_cast<int64_t>(a.pattern.size() * a.sites.size());
        int64_t sb = -static_cast<int64_t>(b.pattern.size() * b.sites.size());
        if (sa != sb) return sa < sb;
        return a.name < b.name;
    });

    if (supported.size() > kMaxGroups) supported.resize(kMaxGroups);
    return supported;
}

namespace {

void emit_combinations(const std::vector<std::string> &items, size_t k, size_t start,
                       std::vector<std::string> &cur,
                       std::vector<std::vector<std::string>> &out) {
    if (cur.size() == k) {
        out.push_back(cur);
        return;
    }
    for (size_t i = start; i + (k - cur.size()) <= items.size(); ++i) {
        cur.push_back(items[i]);
        emit_combinations(items, k, i + 1, cur, out);
        cur.pop_back();
    }
}

bool match_at(const Pattern &pattern, size_t index, const Pattern &tmpl) {
    if (index + tmpl.size() > pattern.size()) return false;
    for (size_t k = 0; k < tmpl.size(); ++k) {
        const auto &tstep = tmpl[k];
        const auto &obs = pattern[index + k];
        if (tstep.op != obs.op || tstep.inputs.size() != obs.inputs.size()) return false;
        for (size_t j = 0; j < tstep.inputs.size(); ++j) {
            if (static_cast<size_t>(index + tstep.inputs[j]) != obs.inputs[j]) return false;
        }
    }
    return true;
}

std::tuple<Bytes, Bytes, uint32_t> encode_sequence(
    const Pattern &canonical, const Bytes &original, const std::vector<size_t> &available,
    const std::vector<Pattern> &templates) {
    Bytes ops, edges;
    uint32_t calls = 0;
    size_t i = 0;
    while (i < canonical.size()) {
        size_t best_j = templates.size();
        size_t best_len = 0;
        for (size_t j : available) {
            if (match_at(canonical, i, templates[j]) && templates[j].size() > best_len) {
                best_len = templates[j].size();
                best_j = j;
            }
        }
        if (best_j < templates.size()) {
            size_t n = templates[best_j].size();
            bool parameter = false;
            for (size_t k = i; k < i + n; ++k) {
                if (canonical[k].op == 1 && original[k] == 8) {
                    parameter = true;
                    break;
                }
            }
            ops.push_back(static_cast<uint8_t>(128u | (parameter ? 64u : 0u) | best_j));
            ++calls;
            i += n;
        } else {
            ops.push_back(original[i]);
            for (uint8_t ref : canonical[i].inputs) edges.push_back(ref);
            ++i;
        }
    }
    return {std::move(ops), std::move(edges), calls};
}

} // namespace

std::vector<CandidateSpec> generate_candidates_cpp(const std::vector<OverlapGroup> &groups) {
    std::vector<std::string> group_names;
    group_names.reserve(groups.size());
    for (const auto &g : groups) group_names.push_back(g.name);

    std::vector<CandidateSpec> out;
    out.push_back(CandidateSpec{{}, false});
    const size_t max_n = std::min(kMaxHelpers, group_names.size());
    for (size_t n = 1; n <= max_n; ++n) {
        std::vector<std::string> cur;
        std::vector<std::vector<std::string>> combos;
        emit_combinations(group_names, n, 0, cur, combos);
        for (const auto &combo : combos) {
            std::vector<bool> modes = (n > 1) ? std::vector<bool>{false, true}
                                              : std::vector<bool>{false};
            for (bool nested : modes) {
                if (out.size() >= kMaxCandidates) return out;
                out.push_back(CandidateSpec{combo, nested});
            }
        }
    }
    return out;
}

std::vector<CandidateSpec> teacher_augmented_population_cpp(
    const std::vector<std::string> &group_names, const json &proposals) {
    std::vector<CandidateSpec> promoted;
    if (proposals.is_array()) {
        for (const auto &item : proposals) {
            if (!item.is_object() || !item.value("executable", false)) continue;
            if (!item.contains("helpers") || !item["helpers"].is_array()) continue;
            std::set<std::string> wanted;
            for (const auto &h : item["helpers"]) {
                if (h.is_string()) wanted.insert(h.get<std::string>());
            }
            std::vector<std::string> names;
            for (const auto &g : group_names) {
                if (wanted.count(g)) names.push_back(g);
            }
            CandidateSpec spec{std::move(names), false};
            if (!spec.names.empty() &&
                std::find(promoted.begin(), promoted.end(), spec) == promoted.end()) {
                promoted.push_back(std::move(spec));
            }
        }
    }

    std::vector<OverlapGroup> fake_groups;
    fake_groups.reserve(group_names.size());
    for (const auto &name : group_names) fake_groups.push_back(OverlapGroup{name, {}, {}});
    auto base_cands = generate_candidates_cpp(fake_groups);

    std::vector<CandidateSpec> combined;
    combined.push_back(CandidateSpec{{}, false});
    for (const auto &p : promoted) combined.push_back(p);
    for (const auto &c : base_cands) combined.push_back(c);

    std::vector<CandidateSpec> out;
    for (const auto &spec : combined) {
        if (std::find(out.begin(), out.end(), spec) == out.end()) {
            out.push_back(spec);
            if (out.size() == kMaxCandidates) break;
        }
    }
    return out;
}

std::pair<Bytes, json> pack_roots_cpp(
    const std::vector<RootRec> &roots,
    const std::vector<OverlapGroup> &groups,
    const std::vector<std::string> &raw_names,
    bool nested,
    const CheckFn &check) {
    std::map<std::string, const OverlapGroup *> by_name;
    for (const auto &g : groups) by_name[g.name] = &g;

    std::set<std::string> unique_names(raw_names.begin(), raw_names.end());
    if (raw_names.size() > kMaxHelpers || unique_names.size() != raw_names.size())
        throw std::invalid_argument("Too many or duplicate helpers");
    std::vector<std::string> names = raw_names;
    for (const auto &n : names) {
        if (!by_name.count(n)) throw std::invalid_argument("Unknown helper group: " + n);
    }
    std::sort(names.begin(), names.end(), [&](const std::string &a, const std::string &b) {
        size_t la = by_name.at(a)->pattern.size();
        size_t lb = by_name.at(b)->pattern.size();
        if (la != lb) return la < lb;
        return a < b;
    });

    std::vector<Pattern> templates;
    templates.reserve(names.size());
    for (const auto &n : names) templates.push_back(by_name.at(n)->pattern);

    Bytes bank;
    uint32_t calls = 0;
    for (size_t i = 0; i < templates.size(); ++i) {
        const auto &t = templates[i];
        Bytes orig_ops;
        orig_ops.reserve(t.size());
        for (const auto &s : t) orig_ops.push_back(s.op);
        std::vector<size_t> avail;
        if (nested) {
            for (size_t j = 0; j < i; ++j) avail.push_back(j);
        }
        auto [ops, edges, count] = encode_sequence(t, orig_ops, avail, templates);
        bank.push_back(static_cast<uint8_t>(ops.size()));
        bank.push_back(static_cast<uint8_t>(edges.size()));
        bank.insert(bank.end(), ops.begin(), ops.end());
        bank.insert(bank.end(), edges.begin(), edges.end());
        calls += count;
    }

    std::vector<size_t> sorted_roots(roots.size());
    for (size_t i = 0; i < roots.size(); ++i) sorted_roots[i] = i;
    std::sort(sorted_roots.begin(), sorted_roots.end(),
              [&](size_t a, size_t b) { return roots[a].key < roots[b].key; });

    std::vector<size_t> all_avail(templates.size());
    for (size_t i = 0; i < templates.size(); ++i) all_avail[i] = i;

    Bytes data, directory;
    directory.reserve(roots.size() * 40);
    for (size_t idx = 0; idx < sorted_roots.size(); ++idx) {
        if (check && (idx % 32 == 0)) check();
        const auto &root = roots[sorted_roots[idx]];
        const auto &rec = root.record;
        Bytes nodes_out, edges_out;
        if (!templates.empty() && !root.pattern.empty() && root.pattern.size() <= 32 &&
            rec.nodes.size() >= 2 && rec.nodes[0] == 1) {
            Bytes orig(rec.nodes.begin() + 2, rec.nodes.end());
            auto [ops, edges, count] = encode_sequence(root.pattern, orig, all_avail, templates);
            nodes_out.push_back(rec.nodes[0]);
            nodes_out.push_back(rec.nodes[1]);
            nodes_out.insert(nodes_out.end(), ops.begin(), ops.end());
            edges_out = std::move(edges);
            calls += count;
        } else {
            nodes_out = rec.nodes;
            edges_out = !rec.edges.empty() ? rec.edges : rec.program;
        }
        directory.insert(directory.end(), root.key.begin(), root.key.end());
        append_u32le(directory, static_cast<uint32_t>(data.size()));
        append_u32le(directory, static_cast<uint32_t>((nodes_out.size() << 1) |
                                                      (rec.numeric_qualified ? 1u : 0u)));
        data.insert(data.end(), nodes_out.begin(), nodes_out.end());
        data.insert(data.end(), edges_out.begin(), edges_out.end());
    }

    Bytes blob;
    blob.reserve(8 + directory.size() + bank.size() + data.size());
    append_u32le(blob, static_cast<uint32_t>(roots.size()));
    append_u32le(blob, static_cast<uint32_t>(bank.size()));
    blob.insert(blob.end(), directory.begin(), directory.end());
    blob.insert(blob.end(), bank.begin(), bank.end());
    blob.insert(blob.end(), data.begin(), data.end());

    json charges = {
        {"header", 8},
        {"directory", directory.size()},
        {"helper_bank", bank.size()},
        {"program_payload", data.size()},
        {"helper_reference_opcodes", calls},
    };
    return {std::move(blob), std::move(charges)};
}

json describe_groups_cpp(const std::vector<RootRec> &roots,
                         const std::vector<OverlapGroup> &groups) {
    json out = json::object();
    for (const auto &g : groups) {
        json pat = json::array();
        for (const auto &step : g.pattern) {
            json refs = json::array();
            for (uint8_t r : step.inputs) refs.push_back(r);
            pat.push_back(json::array({std::string(kExprNames[step.op]), std::move(refs)}));
        }
        json sites = json::array();
        for (const auto &s : g.sites) {
            const auto &r = roots[s.root_index];
            sites.push_back({
                {"contract", r.key_hex},
                {"operation", r.contract.at("operation")},
                {"domain", numeric_family(r.contract)},
                {"first", s.first},
                {"last", s.last},
            });
        }
        out[g.name] = {
            {"parent", "mathematics"},
            {"pattern", std::move(pat)},
            {"sites", std::move(sites)},
        };
    }
    return out;
}

void verify_arena_cpp(const fs::path &store_path, const Bytes &arena, const CheckFn &check) {
    if (arena.size() < 8)
        throw std::invalid_argument("Invalid generation arena");
    std::vector<fs::path> files;
    std::error_code ec;
    if (fs::is_directory(store_path, ec)) {
        for (const auto &entry : fs::directory_iterator(store_path)) {
            if (entry.path().extension() == ".apm") files.push_back(entry.path());
        }
    }
    std::sort(files.begin(), files.end());
    DirectImageCpp image(arena.data(), arena.size());
    if (read_u32le(arena.data()) != files.size())
        throw std::invalid_argument("Generation directory differs from canonical admissions");
    for (const auto &file : files) {
        if (check) check();
        std::string hex = file.stem().string();
        Digest key{};
        if (!from_hex_digest(hex, key))
            throw std::invalid_argument("Invalid contract filename: " + file.string());
        PackedRec rec = read_packed_checkpoint(file, hex);
        auto row = image.lookup_execution_id(key);
        json expected = rec.executable_fields();
        if (!row || row->value("numeric_qualified", false) != rec.numeric_qualified)
            throw std::invalid_argument("Generation qualification differs for " + hex);
        bool graph_eq = false;
        if (expected.contains("graph") && row->contains("graph")) {
            graph_eq = ((*row)["graph"] == expected["graph"]);
        } else if (!expected.contains("graph") && !row->contains("graph")) {
            graph_eq = true;
        }
        if ((*row)["program"] != expected["program"] || !graph_eq)
            throw std::invalid_argument(
                "Generation changes a logical node, operand or result for " + hex);
    }
}

/* ============================================================================
 * Read-only structural scan (consolidate-anpm.py::scan)
 * ============================================================================ */

namespace {
std::map<std::string, std::array<int64_t, 4>> store_revision(const fs::path &source) {
    std::map<std::string, std::array<int64_t, 4>> rev;
    for (const auto &entry : fs::directory_iterator(source)) {
        if (entry.path().extension() != ".apm") continue;
        struct stat st {};
        if (::stat(entry.path().c_str(), &st) != 0)
            throw OsSleepError(errno, "Cannot stat " + entry.path().string());
        int64_t mtime_ns = static_cast<int64_t>(st.st_mtim.tv_sec) * 1000000000LL +
                           static_cast<int64_t>(st.st_mtim.tv_nsec);
        int64_t ctime_ns = static_cast<int64_t>(st.st_ctim.tv_sec) * 1000000000LL +
                           static_cast<int64_t>(st.st_ctim.tv_nsec);
        rev[entry.path().filename().string()] = {
            static_cast<int64_t>(st.st_ino),
            static_cast<int64_t>(st.st_size),
            mtime_ns,
            ctime_ns,
        };
    }
    return rev;
}
} // namespace

json scan_store_cpp(const fs::path &source, const CheckFn &check) {
    if (!fs::is_directory(source))
        throw std::invalid_argument(
            "Choose an existing checkpoint directory (an empty directory is valid).");
    auto version = store_revision(source);
    auto roots = load_roots_cpp(source, check);
    if (store_revision(source) != version)
        throw std::runtime_error(
            "Checkpoint records changed during the scan. Retry on the new generation.");
    json heat = trace_uses_cpp(source, 1024, check);
    json queue = plan_scan_cpp(roots, source, heat);
    json order = json::array();
    std::map<std::string, size_t> priority;
    for (size_t i = 0; i < queue["roots"].size(); ++i) {
        std::string c = queue["roots"][i].at("contract").get<std::string>();
        priority[c] = i;
        order.push_back(std::move(c));
    }
    auto groups = discover_groups_cpp(roots, check, &priority);
    auto cands = generate_candidates_cpp(groups);

    json arrangements = json::array();
    std::set<std::string> seen;
    for (const auto &spec : cands) {
        if (check) check();
        auto [blob, charges] = pack_roots_cpp(roots, groups, spec.names, spec.nested);
        std::string ident = to_hex(sha256_bytes(blob.data(), blob.size()));
        if (!seen.insert(ident).second) continue;
        arrangements.push_back({
            {"helpers", spec.names},
            {"nested", spec.nested},
            {"packed_bytes", blob.size()},
            {"payload_sha256", ident},
            {"charges", std::move(charges)},
        });
    }

    const json *smallest = &arrangements[0];
    for (const auto &row : arrangements) {
        size_t rb = row["packed_bytes"].get<size_t>();
        size_t sb = (*smallest)["packed_bytes"].get<size_t>();
        if (rb < sb || (rb == sb && row["helpers"].size() < (*smallest)["helpers"].size())) {
            smallest = &row;
        }
    }

    json source_rev = json::object();
    for (const auto &[k, v] : version) {
        source_rev[k] = json::array({v[0], v[1], v[2], v[3]});
    }

    size_t qualified_numeric = 0;
    for (const auto &r : roots)
        if (!r.pattern.empty()) ++qualified_numeric;

    return {
        {"mode", "read-only structural scan"},
        {"published", false},
        {"source_records", roots.size()},
        {"qualified_numeric_roots", qualified_numeric},
        {"source_revision", std::move(source_rev)},
        {"scan_order", std::move(order)},
        {"scan_priority", std::move(queue)},
        {"discovered", describe_groups_cpp(roots, groups)},
        {"candidates", arrangements},
        {"candidate_limit", kMaxCandidates},
        {"smallest_examined", *smallest},
        {"study_status", "Unmeasured workload. This report prices candidate encodings only."},
        {"teacher_positions", 0},
        {"note", "Run a behavioral and latency study on this checkpoint before choosing a generation."},
    };
}

} // namespace anpm::sleep_detail

using namespace anpm::sleep_detail;

struct anpm_sleep_direct {
    DirectImageCpp image;
    anpm_sleep_direct(const uint8_t *blob, size_t len) : image(blob, len) {}
};

namespace {
std::map<std::string, std::vector<LinkRec>> parse_by_target_links(const char *links_json) {
    std::map<std::string, std::vector<LinkRec>> out;
    if (!links_json || !*links_json) return out;
    json j = json::parse(links_json);
    if (j.is_array()) {
        for (const auto &item : j) {
            LinkRec l = link_from_json(item);
            out[l.target].push_back(std::move(l));
        }
    } else if (j.is_object()) {
        for (auto it = j.begin(); it != j.end(); ++it) {
            for (const auto &item : it.value()) {
                out[it.key()].push_back(link_from_json(item));
            }
        }
    } else {
        throw std::invalid_argument("Invalid links JSON");
    }
    return out;
}
} // namespace

extern "C" {

int anpm_sleep_direct_open(const uint8_t *blob, size_t len, anpm_sleep_direct **out) {
    return wrap_c_api([&]() -> int {
        if (!out) throw std::invalid_argument("Null output pointer");
        *out = nullptr;
        auto h = std::make_unique<anpm_sleep_direct>(blob, len);
        *out = h.release();
        return ANPM_SLEEP_OK;
    });
}

void anpm_sleep_direct_close(anpm_sleep_direct *image) { delete image; }

int anpm_sleep_direct_lookup(const anpm_sleep_direct *image, const char *contract_json,
                             char **out_json) {
    return wrap_c_api([&]() -> int {
        if (!image || !contract_json || !out_json) throw std::invalid_argument("Null argument");
        auto row = image->image.lookup_execution(json::parse(contract_json));
        if (!row) return ANPM_SLEEP_NONE;
        *out_json = dup_string(row->dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_direct_lookup_id(const anpm_sleep_direct *image, const char *hex_digest,
                                char **out_json) {
    return wrap_c_api([&]() -> int {
        if (!image || !hex_digest || !out_json) throw std::invalid_argument("Null argument");
        Digest key{};
        if (!from_hex_digest(hex_digest, key))
            throw std::invalid_argument("A contract digest requires exactly 32 bytes");
        auto row = image->image.lookup_execution_id(key);
        if (!row) return ANPM_SLEEP_NONE;
        *out_json = dup_string(row->dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_direct_stats(const anpm_sleep_direct *image, char **out_json) {
    return wrap_c_api([&]() -> int {
        if (!image || !out_json) throw std::invalid_argument("Null argument");
        *out_json = dup_string(image->image.stats().dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_direct_ports(const anpm_sleep_direct *image, const char *link_json,
                            const char *parent_contract_json,
                            const char *target_contract_json,
                            uint32_t *src_node_out, uint32_t *dst_node_out) {
    return wrap_c_api([&]() -> int {
        if (!image || !link_json || !parent_contract_json || !target_contract_json ||
            !src_node_out || !dst_node_out)
            throw std::invalid_argument("Null argument");
        auto p = image->image.ports(link_from_json(json::parse(link_json)),
                                    json::parse(parent_contract_json),
                                    json::parse(target_contract_json));
        if (!p) return ANPM_SLEEP_NONE;
        *src_node_out = p->first;
        *dst_node_out = p->second;
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_direct_run(const anpm_sleep_direct *image, const char *store_path,
                          const char *parts_json, const char *links_json_or_null,
                          char **out_json) {
    return wrap_c_api([&]() -> int {
        if (!image || !parts_json || !out_json) throw std::invalid_argument("Null argument");
        fs::path sp = (store_path && *store_path) ? resolve_store_path(store_path) : fs::path{};
        auto by_target = parse_by_target_links(links_json_or_null);
        auto res = image->image.run_direct(sp, json::parse(parts_json), by_target);
        json out = {
            {"results", std::move(res.rows)},
            {"helper_descents", res.helper_descents},
            {"operations", res.operations},
        };
        *out_json = dup_string(out.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_direct_clock(const anpm_sleep_direct *image, const char *store_path,
                            const char *parts_json, const char *links_json_or_null,
                            uint32_t repetitions, uint64_t *elapsed_ns_out) {
    return wrap_c_api([&]() -> int {
        if (!image || !parts_json || !elapsed_ns_out)
            throw std::invalid_argument("Null argument");
        fs::path sp = (store_path && *store_path) ? resolve_store_path(store_path) : fs::path{};
        auto by_target = parse_by_target_links(links_json_or_null);
        *elapsed_ns_out = image->image.clock_direct(sp, json::parse(parts_json), by_target,
                                                    repetitions);
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_discover(const char *store_path, const char *priority_json_or_null,
                        anpm_sleep_check_fn check, void *ctx, char **out_json) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !out_json) throw std::invalid_argument("Null argument");
        auto chk = make_check(check, ctx);
        auto roots = load_roots_cpp(resolve_store_path(store_path), chk);
        std::map<std::string, size_t> prio;
        const std::map<std::string, size_t> *prio_ptr = nullptr;
        if (priority_json_or_null && *priority_json_or_null) {
            json pj = json::parse(priority_json_or_null);
            if (pj.is_array()) {
                for (size_t i = 0; i < pj.size(); ++i) prio[pj[i].get<std::string>()] = i;
            } else if (pj.is_object()) {
                for (auto it = pj.begin(); it != pj.end(); ++it)
                    prio[it.key()] = it.value().get<size_t>();
            }
            prio_ptr = &prio;
        }
        auto groups = discover_groups_cpp(roots, chk, prio_ptr);
        *out_json = dup_string(describe_groups_cpp(roots, groups).dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_pack(const char *store_path, const char *helper_names_json_or_null, int nested,
                    const char *priority_json_or_null, anpm_sleep_check_fn check, void *ctx,
                    uint8_t **blob_out, size_t *len_out, char **charges_json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !blob_out || !len_out) throw std::invalid_argument("Null argument");
        auto chk = make_check(check, ctx);
        auto roots = load_roots_cpp(resolve_store_path(store_path), chk);
        std::map<std::string, size_t> prio;
        const std::map<std::string, size_t> *prio_ptr = nullptr;
        if (priority_json_or_null && *priority_json_or_null) {
            json pj = json::parse(priority_json_or_null);
            if (pj.is_array()) {
                for (size_t i = 0; i < pj.size(); ++i) prio[pj[i].get<std::string>()] = i;
            } else if (pj.is_object()) {
                for (auto it = pj.begin(); it != pj.end(); ++it)
                    prio[it.key()] = it.value().get<size_t>();
            }
            prio_ptr = &prio;
        }
        auto groups = discover_groups_cpp(roots, chk, prio_ptr);
        std::vector<std::string> names;
        if (helper_names_json_or_null && *helper_names_json_or_null) {
            for (const auto &v : json::parse(helper_names_json_or_null))
                names.push_back(v.get<std::string>());
        }
        auto [blob, charges] = pack_roots_cpp(roots, groups, names, nested != 0, chk);
        *blob_out = dup_bytes(blob.data(), blob.size());
        *len_out = blob.size();
        if (charges_json_out) *charges_json_out = dup_string(charges.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_scan(const char *store_path, anpm_sleep_check_fn check, void *ctx,
                    char **report_json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !report_json_out) throw std::invalid_argument("Null argument");
        auto rep = scan_store_cpp(resolve_store_path(store_path), make_check(check, ctx));
        *report_json_out = dup_string(rep.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_teacher_augmented_population(const char *group_names_json,
                                            const char *proposals_json, char **out_json) {
    return wrap_c_api([&]() -> int {
        if (!group_names_json || !proposals_json || !out_json)
            throw std::invalid_argument("Null argument");
        std::vector<std::string> names;
        for (const auto &v : json::parse(group_names_json))
            names.push_back(v.get<std::string>());
        auto pop = teacher_augmented_population_cpp(names, json::parse(proposals_json));
        json out = json::array();
        for (const auto &s : pop) {
            out.push_back({{"helpers", s.names}, {"nested", s.nested}});
        }
        *out_json = dup_string(out.dump());
        return ANPM_SLEEP_OK;
    });
}

} // extern "C"
