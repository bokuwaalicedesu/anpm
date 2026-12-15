// Shared private codecs. The executable supplies typed instructions to this
// bridge and the grounded library remains the sole ASG1 validator and writer.
namespace anpm::scene {
using namespace anpm::grounded_detail;
string template_scene(const string &p, int w, int h) { return scene_request_text(p, w, h); }
std::optional<int> paint(const string &s) { return scene_rgb(s); }
bool matches(const string &s, int value) { return scene_color_agrees(s, value); }
std::optional<std::map<int, int>> bind(const string &prompt, const json &descriptor, const string &prior) {
    auto words = scene_tokens(prompt);
    if (!prior.empty()) {
        for (auto &word : words)
            if (word == "new" || word == "another" || word == "different" || word == "if" ||
                word == "unless" || word == "except" || word == "not")
                return std::nullopt;
        auto old = scene_tokens(prior);
        if (old.size() >= 2 && words.size() >= 3 && old[0] == "<render>" &&
            (old[1] == "a" || old[1] == "an") && words[0] == "<render>" && words[1] == "the" &&
            words[2] == "same") {
            words.erase(words.begin() + 2);
            words[1] = old[1];
        }
    }
    return template_bind(words, descriptor);
}
static SceneVal to_operand(const json &arg, bool nested = false) {
    SceneVal result;
    if (arg.is_boolean()) {
        result.kind = SceneVal::Kind::Bool;
        result.bval = arg.get<bool>();
    } else if (arg.is_number()) {
        result.kind = SceneVal::Kind::Double;
        result.dval = arg.get<double>();
    } else if (!nested && arg.is_object() && arg.size() == 1 && arg.contains("@")) {
        auto ref = arg.at("@").get<int>();
        if (ref < 0 || ref >= static_cast<int>(ASG1_MAX_NODES))
            throw GuardError("Invalid node reference");
        result.kind = SceneVal::Kind::Ref;
        result.ref_id = static_cast<uint16_t>(ref);
    } else if (!nested && arg.is_object() && arg.size() == 1 && arg.contains(":")) {
        result.kind = SceneVal::Kind::Map;
        for (auto &pair : arg.at(":"))
            result.mval.emplace_back(pair[0].get<string>(), to_operand(pair[1], true));
    } else
        throw GuardError("Unsupported scene operand");
    return result;
}
static json describe(const Bytes &program, const std::map<int, int> &changes = {}) {
    auto [nodes, parents] = unpack_asg1(program);
    auto data = inspect_asg1_nodes(program, nodes, parents);
    auto meshes = material_meshes_from_nodes(nodes, parents);
    auto source = to_hex(sha256_bytes(program.data(), program.size()));
    return json{{"asg1_hex", to_hex(program.data(), program.size())},
                {"source_id", source},
                {"info", data},
                {"meshes", meshes},
                {"module", emit_asg1_scene(nodes, parents, changes)}};
}
json pack(const json &raw) {
    if (!raw.is_array() || raw.size() > ASG1_MAX_NODES)
        throw GuardError("Invalid scene instruction list");
    std::vector<SceneNode> rows;
    for (auto &item : raw) {
        SceneNode node{};
        node.op = item.at("op").get<string>();
        node.label = item.value("label", "");
        auto &ops = asg1_ops();
        auto it = std::find(ops.begin(), ops.end(), node.op);
        if (it == ops.end() || item.at("args").size() > 33)
            throw GuardError("Unrecognized scene operation");
        node.opcode = static_cast<uint8_t>(it - ops.begin());
        for (auto &a : item.at("args"))
            node.args.push_back(to_operand(a));
        rows.push_back(std::move(node));
    }
    return describe(pack_asg1(rows));
}
json graph(anpm_store *store, const string &path, const string &gid, const std::map<int, int> &changes) {
    if (!store || !is_hex64(gid))
        throw GuardError("Missing qualified scene graph");
    auto decoded = decode_scn1(load_scene_payload(store, path, gid));
    auto marker = store_lookup_execution_cpp(store, decoded.contract);
    if (!marker || marker->at("program") != json::array({SCENE_OP, gid}))
        throw GuardError("Scene admission is no longer active");
    auto result = describe(decoded.program, changes);
    result["binding"] = decoded.binding;
    result["contract"] = decoded.contract;
    return result;
}
string emit(const string &encoded, const std::map<int, int> &changes) {
    Bytes program;
    if (!from_hex(encoded, program))
        throw GuardError("Invalid scene program");
    auto [nodes, parents] = unpack_asg1(program);
    return emit_asg1_scene(nodes, parents, changes);
}
} // namespace anpm::scene
