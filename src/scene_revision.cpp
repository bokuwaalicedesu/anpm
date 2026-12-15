// Revisions carry the active program digest and ordered value overrides.
// An edit never infers a material from proximity or from screen position.
#include "scene_revision.hpp"
#include "scene_review.hpp"
#include "anpm/teaching_claims.h"
#include "anpm/workers.h"
#include <zlib.h>
#include "anpm/transport.h"
#include "anpm/ram_guard.h"
#include "anpm/graph_codec.h"
#include <sys/file.h>
#include <unistd.h>
#include <iomanip>
#include <fcntl.h>
#include <cmath>
#include <regex>
#include <memory>
#include <set>
#include <sstream>
#include <algorithm>

namespace anpm::scene {
using namespace std;
namespace {
json choice(const string &question, const json &options);
string norm(const string &text) {
    istringstream src(text);
    string token, result;
    while (src >> token) {
        if (!result.empty())
            result.push_back(' ');
        result += token;
    }
    for (char &c : result)
        c = char(tolower(static_cast<unsigned char>(c)));
    return result;
}
bool diffuse(const json &row) {
    static const set<string> names = {"MeshBasicMaterial", "MeshStandardMaterial", "MeshPhysicalMaterial",
                                      "MeshPhongMaterial", "MeshLambertMaterial",  "MeshToonMaterial"};
    return names.contains(row.at("material").get<string>());
}
map<int, int> values(const json &data, const json &overrides) {
    require(overrides.is_array(), "Expected ordered material values");
    map<int, int> v;
    set<int> valid;
    for (auto &port : data.at("binding").at("ports"))
        valid.insert(port.at("material_id").get<int>());
    for (auto &row : overrides) {
        auto &m = row.at("material_id"), &rgb = row.at("rgb");
        require(m.is_number_integer() && m >= 0 && m < 65536 && rgb.is_number_integer() && rgb >= 0 &&
                    rgb <= 0xffffff && valid.contains(m.get<int>()) &&
                    v.emplace(m.get<int>(), rgb.get<int>()).second,
                "Parent material values exceed the scene contract");
    }
    return v;
}
json owned(const json &data, const string &noun) {
    json port = nullptr, mesh = nullptr;
    for (auto &p : data.at("binding").at("ports"))
        if (p.at("noun") == noun) {
            require(port.is_null(), "Ambiguous paint role");
            port = p;
        }
    require(!port.is_null(), "No named material in this scene");
    for (auto &row : data.at("meshes"))
        if (row.at("material_id") == port.at("material_id")) {
            require(mesh.is_null() && row.at("mesh_id") == port.at("mesh_id") &&
                        row.at("geometry") == port.at("geometry") && diffuse(row) &&
                        row.at("color") == port.at("teacher_rgb"),
                    "Paint is shared or no longer identifies that object");
            mesh = row;
        }
    require(!mesh.is_null(), "Material lacks a reachable owner");
    return mesh;
}
string relation(const string &noun) { return "primary-paint." + noun + ".v1"; }
json primary(const string &store, const string &source) {
    const auto path = fs::path(store) / "scene-edit-links-v1" / (hash(source) + ".bin");
    if (!fs::exists(path))
        return nullptr;
    auto raw = file(path, 2048);
    auto *p = (const unsigned char *)raw.data();
    size_t n = raw.size();
    require(n >= 16 && raw.substr(0, 4) == "SPT1" && n == size_t(16 + p[8] + p[9] + p[10] + p[11]),
            "Invalid paint record");
    uint32_t expected = 0;
    for (int i = 0; i < 4; i++)
        expected |= uint32_t(p[n - 4 + i]) << (8 * i);
    require(crc32(0, p, n - 4) == expected, "Bad scene relationship checksum");
    size_t offset = 12;
    json link = {{"source_id", source}, {"mesh_id", 256 * p[4] + p[5]}, {"material_id", 256 * p[6] + p[7]}};
    size_t i = 8;
    for (string key : {"noun", "geometry", "teacher_request_id", "generation_teacher_id"}) {
        size_t length = p[i++];
        require(length > 0, "Missing teaching provenance");
        link[key] = raw.substr(offset, length);
        offset += length;
    }
    auto rel = relation(link["noun"]);
    char *raw_state = nullptr;
    auto rc = anpm_claims_status(store.c_str(), "scene_generation", rel.c_str(), source.c_str(), &raw_state);
    unique_ptr<char, decltype(&anpm_claims_free)> guard(raw_state, anpm_claims_free);
    require(rc == 1 && raw_state, "Cannot verify the material claim");
    auto status = json::parse(raw_state);
    if (!status.at("active").get<bool>())
        return nullptr;
    link["claim_id"] = status.at("claim_id");
    link["relation"] = rel;
    link["scope"] = status.at("scope");
    return link;
}
json bank(const string &store) {
    char *raw = nullptr;
    auto rc = anpm_router_cycle_active_model(store.c_str(), &raw);
    unique_ptr<char, decltype(&anpm_workers_free)> guard(raw, anpm_workers_free);
    require(rc == 1 && raw, "Could not verify active edit rules");
    return json::parse(raw);
}
json named(anpm_store *db, const string &store, const json &data, const json &model, const string &noun) {
    json rule = nullptr;
    for (auto &r : model.at("rules"))
        if (r.value("family", "") == "scene.named-paint.v1" && r.value("noun", "") == noun) {
            require(rule.is_null(), "Ambiguous material relationship");
            rule = r;
        }
    if (rule.is_null())
        return nullptr;
    set<string> sources;
    for (auto &g : rule.at("sources")) {
        sources.insert(g.get<string>());
        (void)graph(db, store, g.get<string>());
    }
    require(sources.size() >= 2, "Insufficient independent source evidence");
    auto row = owned(data, noun);
    require(row.at("geometry") == rule.at("label"), "Verified object geometry differs");
    return json{{"noun", noun},
                {"relation", "scene.named-paint.v1"},
                {"mesh_id", row.at("mesh_id")},
                {"material_id", row.at("material_id")},
                {"geometry", row.at("geometry")},
                {"rule", rule.at("key")},
                {"router_generation", model.at("generation")},
                {"scope", "verified on separate scene graphs"}};
}
} // namespace
void Session::read() {
    require(!cid.empty() && !parent.empty(), "Select a verified image in this conversation first.");
    auto rev = json::parse(file(parent / "inference.json", 4 << 20)).at("scene_revision");
    require(rev.at("conversation_id") == cid, "Source image belongs to another conversation");
    auto id = rev.at("revision_id").get<string>();
    rev.erase("revision_id");
    require(rev.at("schema") == 1 && hash(rev.dump(-1, ' ', true)) == id && rev.at("width") == width &&
                rev.at("height") == height,
            "Parent revision integrity or dimensions changed");
    require(rev.at("png_sha256") == hash(file(parent / "scene.png", 16 << 20)) &&
                rev.at("module_sha256") == hash(file(parent / "scene.mjs", 128 << 10)),
            "Parent image or module changed");
    rev["revision_id"] = id;
    previous = rev;
}
void Session::seal(anpm_store *db, const fs::path &out, json &receipt, const json &learned) {
    json scene = receipt.value("scene", json::object());
    json gid = learned.is_object() && learned.contains("graph_id") ? learned.at("graph_id")
                                                                   : scene.value("graph_id", json(nullptr));
    json overrides = scene.value("overrides", json::array());
    json source = receipt.at("module_sha256");
    if (db) {
        if (!gid.is_string())
            return;
        auto state = graph(db, store, gid.get<string>());
        values(state, overrides);
        source = state.at("source_id");
        auto link = primary(store, source.get<string>());
        if (!link.is_null())
            receipt["scene_connection"] = link;
    }
    auto parent_id = scene.value("binding_evidence", json::object()).value("parent_revision", json(nullptr));
    if (receipt.contains("scene_edit"))
        parent_id = receipt.at("scene_edit").at("parent_revision");
    if (!db && previous.is_object())
        parent_id = previous.at("revision_id");
    json revision = {{"schema", 1},
                     {"graph_id", gid},
                     {"source_id", source},
                     {"conversation_id", cid},
                     {"request_id", receipt.at("request_id")},
                     {"parent", parent_id},
                     {"width", width},
                     {"height", height},
                     {"overrides", overrides},
                     {"module_sha256", receipt.at("module_sha256")},
                     {"png_sha256", hash(file(out / "scene.png", 16 << 20))}};
    auto digest = hash(revision.dump(-1, ' ', true));
    revision["revision_id"] = digest;
    receipt["scene_revision"] = revision;
}
json Session::edit(anpm_store *db, const string &prompt, bool enabled, bool inspect) {
    require(previous.at("graph_id").is_string(), "The previous image has no verified graph");
    auto gid = previous.at("graph_id").get<string>();
    auto state = graph(db, store, gid);
    require(state.at("source_id") == previous.at("source_id"), "Original program changed");
    auto v = values(state, previous.at("overrides"));
    auto text = norm(prompt);
    if (!text.empty() && (text.back() == '.' || text.back() == '!'))
        text.pop_back();
    static const regex action(
        R"((?:please )?(?:make|paint|repaint|recolou?r|turn|change|set) (?:(?:just|only) )?(it|this|that|its colou?r|the colou?r|(?:the|this|that) ([a-z]+))(?:'s colou?r)? (?:to )?(#[0-9a-f]{3}(?:[0-9a-f]{3})?|[a-z]+))");
    static const regex split(R"( *(?:[.;,] *(?:and )?|\band |\bwhile ) *)");
    vector<string> parts(sregex_token_iterator(text.begin(), text.end(), split, -1), {});
    require(parts.size() == 1 || parts.size() == 2, "Specify a single color edit");
    smatch m;
    if (parts.size() == 2 && !regex_match(parts[0], m, action))
        swap(parts[0], parts[1]);
    require(regex_match(parts[0], m, action), "Specify one supported object and paint");
    auto rgb = paint(m[3].str());
    require(rgb.has_value(), "Unsupported color");
    auto noun = m[2].str();
    json link = nullptr, model = nullptr, preserve = nullptr;
    if (!noun.empty()) {
        model = bank(store);
        link = named(db, store, state, model, noun);
    }
    if (parts.size() == 2) {
        require(!link.is_null(), "No verified relation identifies the edited object");
        string surface = parts.at(1), kept;
        size_t hits = 0;
        istringstream stream(surface);
        string word, slotted;
        while (stream >> word) {
            for (auto &p : state.at("binding").at("ports"))
                if (p.at("noun") == word) {
                    kept = word;
                    word = "{object}";
                    ++hits;
                    break;
                }
            if (!slotted.empty())
                slotted += ' ';
            slotted += word;
        }
        require(hits == 1 && noun != kept, "The protected object must be unique and distinct");
        auto target = owned(state, kept);
        require(target.at("material_id") != link.at("material_id") &&
                    target.at("mesh_id") != link.at("mesh_id"),
                "Protected paint aliases the edited port");
        for (auto &r : model.at("rules"))
            if (r.value("family", "") == "scene.preserve-color.v1" &&
                r.value("label", "") == "write one diffuse color; preserve another whole object") {
                for (auto &item : r.at("surfaces"))
                    if (item == slotted)
                        preserve = {{"protected_target", kept},
                                    {"protected_mesh_id", target.at("mesh_id")},
                                    {"protected_material_id", target.at("material_id")},
                                    {"surface", slotted},
                                    {"rule", r.at("key")},
                                    {"source", "learned router"}};
            }
        if (preserve.is_null() || inspect) {
            require(enabled || inspect, "No verified wording protects the other object");
            static const set<string> blocked = {
                "if",     "unless",     "when",     "before", "after",   "until",    "except",   "instead",
                "either", "neither",    "both",     "all",    "or",      "without",  "not",      "no",
                "never",  "maybe",      "possibly", "should", "might",   "could",    "suppose",  "once",
                "every",  "otherwise",  "camera",   "size",   "shape",   "position", "geometry", "texture",
                "light",  "background", "shadow",   "floor",  "lighting"};
            istringstream tokens(surface);
            size_t count = 0;
            while (tokens >> word) {
                ++count;
                require(word.find_first_not_of("abcdefghijklmnopqrstuvwxyz") == string::npos &&
                            !blocked.contains(word) && !paint(word),
                        "Conditional or unsupported protection clause");
            }
            require(count >= 2 && count <= 12, "Unsupported protection clause");
            if (inspect)
                return {{"surface", slotted},
                        {"target", noun},
                        {"protected_target", kept},
                        {"protected_mesh_id", target.at("mesh_id")},
                        {"protected_material_id", target.at("material_id")},
                        {"protected_geometry", target.at("geometry")},
                        {"rgb", *rgb},
                        {"paint", link}};
            string ok = "PAINT " + noun + " KEEP " + kept, flip = "PAINT " + kept + " KEEP " + noun;
            auto first = choice("Interpret the complete instruction. PAINT X KEEP Y means change only the "
                                "color on X, keep Y unchanged. Choose OTHER for ambiguity, conditions, extra "
                                "changes or contradictions. Instruction: " +
                                    prompt + "\nOptions: " + ok + ", " + flip + ", OTHER",
                                json::array({ok, flip, "OTHER"}));
            probes.push_back(first);
            require(first.at("teacher_answer") == ok, "Teacher could not verify the requested roles");
            auto second = choice(
                "Does this instruction unconditionally preserve the named object? Answer PRESERVE to leave "
                "it exactly as it is, MODIFY to change it, OTHER for conditions or ambiguity. Instruction: " +
                    surface,
                json::array({"MODIFY", "OTHER", "PRESERVE"}));
            probes.push_back(second);
            require(second.at("teacher_answer") == "PRESERVE" &&
                        first.at("teacher_provider") == second.at("teacher_provider") &&
                        first.at("teacher_id") != second.at("teacher_id"),
                    "Teacher did not confirm an independent preservation check");
            json binding = {{"surface", slotted},
                            {"target", noun},
                            {"protected_target", kept},
                            {"protected_mesh_id", target.at("mesh_id")},
                            {"protected_material_id", target.at("material_id")},
                            {"protected_geometry", target.at("geometry")},
                            {"rgb", *rgb}};
            review = first;
            review.update({{"role_check", second},
                           {"kind", "scene"},
                           {"variant", "preservation"},
                           {"prompt", prompt},
                           {"reason", "An unlearned preserved-object clause required the teacher."},
                           {"parent_scene", {{"revision", previous}}},
                           {"binding", binding},
                           {"parent_path", parent.string()},
                           {"conversation_id", cid}});
            preserve = binding;
            preserve["source"] = "connected teacher";
            preserve["rule"] = nullptr;
        }
    }
    if (link.is_null())
        link = primary(store, state.at("source_id").get<string>());
    require(!link.is_null() && (noun.empty() || link.at("noun") == noun),
            "No verified paint connection for this object");
    auto mesh = owned(state, link.at("noun").get<string>());
    require(mesh.at("mesh_id") == link.at("mesh_id") && mesh.at("material_id") == link.at("material_id"),
            "Material ownership changed");
    v[link.at("material_id").get<int>()] = *rgb;
    json overrides = json::array();
    for (auto &[idx, value] : v)
        overrides.push_back({{"material_id", idx}, {"rgb", value}});
    link.update({{"parent_revision", previous.at("revision_id")},
                 {"connection", link.at("relation")},
                 {"target", link.at("noun")},
                 {"overrides", overrides},
                 {"teacher_calls", probes.size()}});
    if (!preserve.is_null())
        link["preservation"] = preserve;
    return json{{"route", "moc"},
                {"answer", emit(state.at("asg1_hex"), v)},
                {"scene", {{"graph_id", gid}, {"overrides", overrides}}},
                {"scene_edit", link},
                {"stages", json::array({{{"name", "scene_edit"}, {"status", "ok"}, {"details", link}}})}};
}

namespace {
string trim(string text) {
    auto a = text.find_first_not_of(" \n\t\r");
    if (a == string::npos)
        return "";
    return text.substr(a, text.find_last_not_of(" \n\t\r") - a + 1);
}
json choice(const string &question, const json &options) {
    char *raw = nullptr;
    int rc = anpm_ram_require_headroom(10, 1, &raw);
    unique_ptr<char, decltype(&anpm_store_free)> hold(raw, anpm_store_free);
    require(rc == 1, raw ? raw : "RAM threshold breached");
    json req = {{"messages", json::array({{{"role", "user"}, {"content", question}}})},
                {"choices", options},
                {"max_tokens", 192}};
    raw = nullptr;
    char *partial = nullptr;
    rc = anpm_teacher_complete(req.dump().c_str(), nullptr, nullptr, &raw, &partial);
    unique_ptr<char, decltype(&anpm_transport_free)> res(raw, anpm_transport_free),
        inc(partial, anpm_transport_free);
    if (rc != 1 || !raw)
        throw runtime_error(anpm_transport_last_error() ? anpm_transport_last_error()
                                                        : "Teacher nomination unavailable");
    auto answer = json::parse(raw);
    require(answer.at("finish_reason") == "eos" && answer.at("id").is_string() &&
                !answer.at("id").get<string>().empty() && anpm_teacher_valid_meter(raw) == 1,
            "A complete, metered teacher nomination is required");
    auto label = trim(answer.at("answer"));
    require(find(options.begin(), options.end(), label) != options.end(),
            "Teacher did not return an allowed choice");
    return json{{"teacher_id", answer.at("id")},
                {"teacher_answer", label},
                {"teacher_finish", answer.at("finish_reason")},
                {"teacher_provider", answer.at("teacher_provider")},
                {"prompt_positions", answer.at("prompt_rows")},
                {"decode_positions", answer.at("decode_rows")}};
}
string literal(int x) {
    ostringstream s;
    s << "0x" << hex << setfill('0') << setw(6) << x;
    return s.str();
}
string linked_bytes(const json &item) {
    string result = "SPT1", strings;
    for (auto key : {"mesh_id", "material_id"}) {
        int n = item.at(key);
        require(n >= 0 && n < 65536, "Invalid paint node");
        result.push_back(char(n >> 8));
        result.push_back(char(n));
    }
    for (auto key : {"noun", "geometry", "teacher_request_id", "generation_teacher_id"}) {
        auto s = item.at(key).get<string>();
        require(!s.empty() && s.size() <= 255, "Invalid relation field");
        result.push_back(char(s.size()));
        strings += s;
    }
    result += strings;
    auto crc = crc32(0, (const Bytef *)result.data(), result.size());
    for (int i = 0; i < 4; ++i)
        result.push_back(char(crc >> (8 * i)));
    return result;
}
json select_mesh(const json &rows, const json &selector) {
    json chosen = nullptr;
    double best = 0;
    int count = 0;
    bool tied = false, valid = true;
    for (auto &r : rows) {
        if (r.at("geometry") != selector.at("geometry") || !diffuse(r))
            continue;
        ++count;
        auto volume = r.value("volume", 0.0);
        if (volume <= 0)
            valid = false;
        if (chosen.is_null() || volume > best) {
            chosen = r;
            best = volume;
            tied = false;
        } else if (volume == best)
            tied = true;
    }
    if (count > 1 && (!valid || tied || selector.at("rule") != "largest_volume"))
        return nullptr;
    return chosen;
}
struct Lock {
    int fd;
    explicit Lock(const fs::path &p) : fd(open(p.c_str(), O_NOFOLLOW | O_CREAT | O_RDWR | O_CLOEXEC, 0600)) {
        if (fd < 0 || flock(fd, LOCK_EX | LOCK_NB) != 0) {
            if (fd >= 0)
                close(fd);
            throw runtime_error("Another worker is checking the same role");
        }
    }
    ~Lock() { close(fd); }
    Lock(const Lock &) = delete;
};
} // namespace
json teach(const string &store, const string &prompt, const json &data, const json &receipt,
           Renderer &renderer, const fs::path &original) {
    static const regex subject(
        R"((?:generate|create|draw|render|make|show) (?:a|an) (#[0-9a-f]{6}|[a-z]+) ([a-z]{2,32})(?: with [^.!?]{1,120})?[.!]?)");
    string normalized = norm(prompt);
    smatch match;
    if (!regex_match(normalized, match, subject) || !paint(match[1].str()))
        return nullptr;
    string noun = match[2].str(), hue = match[1].str(), rel = relation(noun), source = data.at("source_id");
    regex mentions("\\b" + noun + "s?\\b");
    if (distance(sregex_iterator(normalized.begin(), normalized.end(), mentions), sregex_iterator()) != 1)
        return nullptr;
    auto dir = fs::path(store) / "scene-edit-links-v1";
    fs::create_directories(dir);
    Lock lock(dir / (hash(rel) + ".lock"));
    auto active = primary(store, source);
    if (!active.is_null()) {
        require(active.at("noun") == noun, "This source already has a different primary object");
        active["decision"] = "already_verified";
        return active;
    }
    auto rows = data.at("meshes");
    auto &nodes = data.at("info").at("nodes");
    require(rows.size() <= 40 && !rows.empty(), "No bounded set of candidate meshes");
    string detail;
    json candidates = json::array(), shapes = json::array();
    map<int, int> owners;
    for (auto &r : rows)
        ++owners[r.at("material_id").get<int>()];
    for (auto &r : rows) {
        int mesh = r.at("mesh_id");
        auto &geometry = nodes.at(nodes.at(mesh).at("inputs").at(0).at("ref").get<int>());
        auto dims = geometry.at("inputs");
        if (geometry.at("primitive") == "BoxGeometry" && dims.size() >= 3)
            r["volume"] = dims[0].get<double>() * dims[1].get<double>() * dims[2].get<double>();
        shapes.push_back(json::array({r.at("geometry"), dims, owners.at(r.at("material_id").get<int>())}));
        string name = "M" + to_string(mesh);
        candidates.push_back(name);
        detail += "\n" + name + " object=" + r.at("object").dump() +
                  " geometry=" + r.at("geometry").get<string>() + " dimensions=" + dims.dump() +
                  " paint=" + literal(r.at("color"));
    }
    candidates.push_back("UNCLEAR");
    sort(shapes.begin(), shapes.end());
    string lineage = hash(shapes.dump());
    auto seedfile = dir / (hash(rel) + ".json");
    json challenge = nullptr, prediction = nullptr;
    if (fs::exists(seedfile)) {
        auto seed = json::parse(file(seedfile, 16384));
        auto candidate = select_mesh(rows, seed.at("selector"));
        if (seed.at("lineage") != lineage && seed.at("source_id") != source && !candidate.is_null()) {
            prediction = {{"rule", seed.at("selector")},
                          {"mesh_id", candidate.at("mesh_id")},
                          {"material_id", candidate.at("material_id")}};
            char *raw = nullptr;
            auto rc = anpm_claims_freeze_challenge(store.c_str(), "scene_generation", rel.c_str(),
                                                   source.c_str(), prediction.dump().c_str(), &raw);
            unique_ptr<char, decltype(&anpm_claims_free)> hold(raw, anpm_claims_free);
            require(rc == 1 && raw, "Could not freeze transfer prediction");
            challenge = string(raw);
        }
    }
    auto src = file(original / "scene.mjs", 10000);
    static const regex token(R"(\bcolor\s*:\s*(0x[0-9a-f]{6})\b)", regex::icase);
    map<string, vector<size_t>> positions;
    json literals = json::array();
    for (auto it = sregex_iterator(src.begin(), src.end(), token); it != sregex_iterator(); ++it) {
        auto color = norm((*it)[1].str());
        if (!positions.contains(color))
            literals.push_back(color);
        positions[color].push_back(it->position(1));
    }
    require(!literals.empty() && literals.size() <= 40, "Cannot independently check source paint");
    literals.push_back("UNCLEAR");
    auto first = choice("For " + prompt +
                            ", select the one primary exterior mesh, excluding details, trim, windows, roof "
                            "and surroundings. If several are needed choose UNCLEAR." +
                            detail,
                        candidates);
    auto second = choice("For " + prompt +
                             ", which original color literal paints the main body or exterior walls? Exclude "
                             "trim, roof and details. If ambiguous select UNCLEAR.\n" +
                             src,
                         literals);
    require(first.at("teacher_id") != second.at("teacher_id") &&
                first.at("teacher_provider") == second.at("teacher_provider"),
            "Two independent completed nominations are required");
    json mesh = nullptr;
    for (auto &r : rows)
        if (first.at("teacher_answer") == "M" + to_string(r.at("mesh_id").get<int>()))
            mesh = r;
    json evidence = {{"source_prompt", prompt},
                     {"generation_teacher_id", receipt.at("teacher_request_id")},
                     {"graph_source", source},
                     {"lineage", lineage},
                     {"teacher_calls", json::array({first, second})},
                     {"prediction", prediction}};
    bool target = false, control = false;
    string reason;
    try {
        require(!mesh.is_null() && diffuse(mesh), "No single primary diffuse mesh");
        int mid = mesh.at("material_id"), color = mesh.at("color");
        require(owners.at(mid) == 1, "Material is shared with another mesh");
        auto hex = literal(color);
        require(second.at("teacher_answer") == hex && matches(hue, color) && positions[hex].size() == 1,
                "Prompt color, mesh and unique source literal disagree");
        int probe = color == 0x1d63cf ? 0xd34a31 : 0x1d63cf;
        auto changed = src;
        changed.replace(positions.at(hex).front(), 8, literal(probe));
        auto reference = json::parse(file(original / "renderer.json", 2 << 20));
        auto test = [&](const string &module) {
            Scratch tmp;
            save(tmp.dir / "scene.mjs", module);
            auto report = renderer.render(tmp.dir, receipt.at("width"), receipt.at("height"));
            require(report.at("scene") == reference.at("scene"),
                    "Scene structure changed during paint probe");
            return hash(file(tmp.dir / "scene.png", 16 << 20));
        };
        auto ref = hash(file(original / "scene.png", 16 << 20));
        auto a = test(changed), b = test(emit(data.at("asg1_hex"), {{mid, probe}}));
        target = ref != a;
        control = a == b;
        evidence.update({{"original_png", ref},
                         {"source_intervention_png", a},
                         {"graph_intervention_png", b},
                         {"mesh_id", mesh.at("mesh_id")},
                         {"material_id", mid}});
    } catch (const exception &e) {
        reason = e.what();
    }
    bool transfer =
        prediction.is_null() || (!mesh.is_null() && mesh.at("mesh_id") == prediction.at("mesh_id") &&
                                 mesh.at("material_id") == prediction.at("material_id"));
    json checks = {{"target", target}, {"control", control}, {"transfer_prediction", transfer}};
    json trial = {{"domain", "scene_generation"},
                  {"relation", rel},
                  {"source_id", source},
                  {"teacher_id", first.at("teacher_id")},
                  {"checks", checks},
                  {"challenge", challenge},
                  {"evidence", evidence}};
    char *raw = nullptr;
    auto rc = anpm_claims_record_trial(store.c_str(), trial.dump().c_str(), &raw);
    unique_ptr<char, decltype(&anpm_claims_free)> hold(raw, anpm_claims_free);
    require(rc == 1 && raw, "Failed to persist checked paint nomination");
    auto status = json::parse(raw);
    json link = {{"decision", "withheld"},
                 {"scope", status.at("scope")},
                 {"claim_id", status.at("claim_id")},
                 {"teacher_calls", evidence.at("teacher_calls")},
                 {"checks", checks}};
    if (!status.at("active").get<bool>() || !(target && control && transfer)) {
        link["reason"] = reason.empty() ? "Transfer prediction or independent render failed" : reason;
        return link;
    }
    link.update({{"decision", "verified"},
                 {"source_id", source},
                 {"noun", noun},
                 {"relation", rel},
                 {"mesh_id", mesh.at("mesh_id")},
                 {"material_id", mesh.at("material_id")},
                 {"geometry", mesh.at("geometry")},
                 {"teacher_request_id", first.at("teacher_id")},
                 {"generation_teacher_id", receipt.at("teacher_request_id")},
                 {"challenge", challenge},
                 {"prediction", prediction}});
    auto target_path = dir / (hash(source) + ".bin");
    auto tmp = dir / ("." + id() + ".tmp");
    save(tmp, linked_bytes(link));
    fs::rename(tmp, target_path);
    if (!fs::exists(seedfile))
        for (auto strategy : {"unique_geometry", "largest_volume"}) {
            json selector = {{"geometry", mesh.at("geometry")}, {"rule", strategy}};
            if (select_mesh(rows, selector) == mesh) {
                write(seedfile, {{"source_id", source}, {"lineage", lineage}, {"selector", selector}});
                break;
            }
        }
    int fd = open(dir.c_str(), O_CLOEXEC | O_DIRECTORY | O_RDONLY);
    require(fd >= 0, "Could not open paint directory");
    int ok = fsync(fd);
    close(fd);
    require(ok == 0, "Could not sync paint relationship");
    return link;
}
} // namespace anpm::scene

#include "scene_review.inc"
