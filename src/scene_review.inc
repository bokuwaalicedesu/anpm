// Compiled in the revision TU to share material ownership checks with serving.
// No renderer, network, or file from a teacher-supplied path is executed here.
namespace anpm::scene {
namespace {
json proof(anpm_store *db, const json &state) {
    char *raw = nullptr;
    auto rc = anpm_store_lookup(db, state.at("contract").dump().c_str(), &raw);
    unique_ptr<char, decltype(&anpm_store_free)> hold(raw, anpm_store_free);
    require(rc == 1 && raw, "Admitted graph lacks evidence");
    return json::parse(raw).at("provenance");
}
json shapes(const json &state) {
    const auto &nodes = state.at("info").at("nodes");
    map<int, int> counts;
    json result = json::array();
    for (auto &m : state.at("meshes"))
        ++counts[m.at("material_id").get<int>()];
    for (auto &m : state.at("meshes")) {
        int geom = nodes.at(m.at("mesh_id").get<int>()).at("inputs").at(0).at("ref");
        result.push_back(json::array(
            {m.at("geometry"), nodes.at(geom).at("inputs"), counts.at(m.at("material_id").get<int>())}));
    }
    sort(result.begin(), result.end());
    return result;
}
string key_for(const string &family, const string &slot) { return hash(family + string(1, '\0') + slot); }
string upper(string s) {
    for (char &c : s)
        c = char(toupper(static_cast<unsigned char>(c)));
    return s;
}
json refusal(const string &reason) {
    return json{{"decision", "withheld"}, {"reason", reason}, {"rules", json::array()}};
}
void check_revision(json rev) {
    auto rid = rev.at("revision_id").get<string>();
    rev.erase("revision_id");
    require(rev.at("schema") == 1 && hash(rev.dump(-1, ' ', true)) == rid, "Scene revision integrity failed");
}
string object_slot(const string &surface, const string &target) {
    auto pos = surface.find("{object}");
    require(pos != string::npos && surface.rfind("{object}") == pos, "One protected object required");
    return surface.substr(0, pos) + target + surface.substr(pos + 8);
}
struct ScenePair {
    string path, gid, other, prior, prompt, noun, read;
    json first, second, source, target, rule, binding;
    void prepare(anpm_store *db, const json &item) {
        const auto &parent = item.at("parent_scene");
        const auto &previous = parent.at("revision"), &child = item.at("child_revision");
        check_revision(previous);
        check_revision(child);
        require(!previous.at("conversation_id").get<string>().empty() &&
                    previous.at("conversation_id") == child.at("conversation_id") &&
                    child.at("request_id") == item.at("request_id") &&
                    child.at("width") == previous.at("width") &&
                    child.at("height") == previous.at("height") &&
                    (child.at("parent").is_null() || child.at("parent") == previous.at("revision_id")),
                "Mismatched scene revision pair");
        gid = previous.at("graph_id");
        prompt = item.at("prompt");
        first = graph(db, path, gid);
        require(first.at("source_id") == previous.at("source_id"), "Parent graph digest changed");
        auto initial = values(first, previous.at("overrides"));
        auto materialized = hash(emit(first.at("asg1_hex"), initial));
        require(previous.at("module_sha256") == materialized ||
                    (initial.empty() &&
                     proof(db, first).at("teacher_module_sha256") == previous.at("module_sha256")),
                "Parent program mismatch");
        if (item.value("variant", "") == "preservation") {
            require(child.at("parent") == previous.at("revision_id") && child.at("graph_id") == gid &&
                        child.at("source_id") == previous.at("source_id"),
                    "Preservation requires the same source graph");
            Session session;
            session.store = path;
            session.cid = item.at("conversation_id");
            session.width = previous.at("width");
            session.height = previous.at("height");
            session.parent = item.at("parent_path").get<string>();
            session.read();
            require(session.previous == previous, "Edited parent file changed");
            binding = session.edit(db, prompt, false, true);
            rule = binding.at("paint");
            binding.erase("paint");
            require(binding == item.at("binding"), "Observed bindings differ from the current graph");
            noun = binding.at("target");
            read = binding.at("protected_target");
            session.parent = item.at("child_path").get<string>();
            session.read();
            require(session.previous == child, "Rendered child file changed");
            auto actual = json::parse(file(session.parent / "renderer.json", 2 << 20));
            auto call = json::parse(file(session.parent / "inference.json", 4 << 20));
            auto &check = item.at("role_check");
            require(actual.at("ok") == true && actual.at("status") == "rendered" &&
                        call.at("status") == "generated" && call.at("engine_route") == "hybrid" &&
                        call.at("teacher_request_id") == item.at("teacher_id") &&
                        call.at("finish_reason") == "eos" && check.at("teacher_finish") == "eos" &&
                        check.at("teacher_id") != item.at("teacher_id") &&
                        check.at("teacher_provider") == item.at("teacher_provider") &&
                        call.at("prompt_positions") == item.at("prompt_positions").get<int>() +
                                                           check.at("prompt_positions").get<int>() &&
                        call.at("decode_positions") == item.at("decode_positions").get<int>() +
                                                           check.at("decode_positions").get<int>() &&
                        trim(check.at("teacher_answer")) == "PRESERVE" &&
                        trim(item.at("teacher_answer")) == "PAINT " + noun + " KEEP " + read,
                    "Unverified foreground scene roles");
            int mid = rule.at("material_id"), rgb = binding.at("rgb");
            auto mesh = owned(first, noun);
            require((initial.contains(mid) ? initial[mid] : mesh.at("color").get<int>()) != rgb,
                    "No visible requested change");
            initial[mid] = rgb;
            require(values(first, child.at("overrides")) == initial &&
                        child.at("module_sha256") == hash(emit(first.at("asg1_hex"), initial)),
                    "More than the nominated port changed");
            auto model = bank(path);
            for (auto &r : model.at("rules"))
                if (r.at("key") == rule.at("rule"))
                    for (auto &candidate : r.at("sources")) {
                        if (candidate == gid)
                            continue;
                        auto alternate = graph(db, path, candidate.get<string>());
                        if (shapes(first) == shapes(alternate))
                            continue;
                        auto a = owned(alternate, noun), b = owned(alternate, read);
                        if (a.at("geometry") == rule.at("geometry") && a.at("mesh_id") != b.at("mesh_id") &&
                            a.at("material_id") != b.at("material_id")) {
                            other = candidate;
                            second = alternate;
                            source = a;
                            target = b;
                            return;
                        }
                    }
            throw runtime_error("No independently admitted scene with both endpoints");
        }
        prior = parent.at("prompt");
        other = item.at("teacher_graph_id");
        const auto &ids = item.at("candidate_ids");
        require(item.at("qualified") == true && other != gid &&
                    find(ids.begin(), ids.end(), gid) != ids.end() && child.at("graph_id") == other,
                "Pair needs a validated teacher scene and previous candidate");
        second = graph(db, path, other);
        auto evidence = proof(db, second);
        require(second.at("source_id") == child.at("source_id") &&
                    second.at("contract").at("source_context") == hash(prompt) &&
                    first.at("binding").at("schema") == "anpm.scene-color-binding.v1" &&
                    second.at("binding").at("schema") == "anpm.scene-color-binding.v1" &&
                    shapes(first) != shapes(second) &&
                    evidence.at("teacher_request_id") == item.at("teacher_id") &&
                    evidence.at("teacher_module_sha256") == item.at("teacher_module_sha256") &&
                    child.at("module_sha256") == item.at("teacher_module_sha256") &&
                    evidence.at("original_png_sha256") == item.at("teacher_png") &&
                    child.at("png_sha256") == item.at("teacher_png") &&
                    evidence.at("reconstructed_png_sha256") == item.at("teacher_png"),
                "Teacher program or source evidence failed");
        auto before = anpm::scene::bind(prior, first.at("binding"), ""),
             after = anpm::scene::bind(prompt, first.at("binding"), prior);
        require(before && *before == initial && after,
                "Complete descriptions must differ only on a material");
        int wanted = -1;
        for (auto &p : first.at("binding").at("ports")) {
            int mid = p.at("material_id"), base = p.at("teacher_rgb");
            int value = after->contains(mid) ? after->at(mid) : base;
            if (value == (initial.contains(mid) ? initial.at(mid) : base))
                continue;
            require(noun.empty(), "Several paints changed");
            noun = p.at("noun");
            wanted = value;
        }
        require(!noun.empty(), "The scene has no unique changed color");
        source = owned(first, noun);
        target = owned(second, noun);
        require(source.at("geometry") == target.at("geometry"), "Mesh geometry changed");
        bool match = false;
        for (auto &p : second.at("binding").at("ports"))
            if (p.at("noun") == noun) {
                auto hue = p.at("wording").back().get<string>();
                auto cut = hue.rfind('-');
                if (cut != string::npos)
                    hue.erase(0, cut + 1);
                match = matches(hue, wanted) && matches(hue, target.at("color"));
            }
        require(match, "The requested color disagrees with the nominated material");
    }
    json evaluate_paint(const Nominate &vote) {
        set<string> nouns;
        for (auto &p : first.at("binding").at("ports"))
            for (auto &q : second.at("binding").at("ports"))
                if (p.at("noun") == q.at("noun"))
                    nouns.insert(p.at("noun").get<string>());
        if (nouns.size() < 2)
            return refusal("A wrong-object control requires a second named material");
        vector<string> labels;
        string distractor;
        for (auto &n : nouns) {
            if (n != noun && distractor.empty())
                distractor = n;
            labels.push_back(upper(n) + "_COLOR");
        }
        labels.push_back("OTHER");
        auto intent = [&](string q) {
            return vote(
                "Which one object's color must change? Select OTHER for multiple effects or no referent.\n" +
                    q,
                labels);
        };
        auto scope = [&](string q) {
            return vote("COLOR means only one paint change. EXTRA means other changes as well. " + q,
                        {"COLOR", "EXTRA"});
        };
        auto nominate_mesh = [&](const json &state) {
            string q;
            vector<string> ids;
            for (auto &r : state.at("meshes")) {
                auto id = "M" + to_string(r.at("mesh_id").get<int>());
                ids.push_back(id);
                q += id + ": " + r.at("object").dump() + ", " + r.at("geometry").get<string>() + ". ";
            }
            if (ids.size() > 40)
                return string("NONE");
            ids.push_back("NONE");
            return vote(q + "Which row explicitly describes the " + noun + "? Choose NONE for ambiguity.",
                        ids);
        };
        auto requested = intent("Previous request: " + prior + "\nUpdated request: " + prompt);
        auto reversed =
            intent("Change only the " + distractor + " to cyan. Leave the " + noun + " untouched.");
        auto single = scope("Change only the " + noun + " to blue.");
        auto mixed = scope("Paint the " + noun + " red and change the camera to an overhead view.");
        auto orig = nominate_mesh(first), next = nominate_mesh(second);
        bool valid = requested == upper(noun) + "_COLOR" && reversed == upper(distractor) + "_COLOR" &&
                     single == "COLOR" && mixed == "EXTRA" &&
                     orig == "M" + to_string(source.at("mesh_id").get<int>()) &&
                     next == "M" + to_string(target.at("mesh_id").get<int>());
        auto answer = refusal("The object, scope or independent mesh checks disagreed");
        answer["votes"] = {{"request", requested}, {"wrong_object", reversed}, {"single", single},
                           {"multiple", mixed},    {"original_mesh", orig},    {"changed_mesh", next}};
        if (valid) {
            const string family = "scene.named-paint.v1";
            json learned = {{"family", family},
                            {"kind", "scene"},
                            {"key", key_for(family, noun)},
                            {"noun", noun},
                            {"label", target.at("geometry")},
                            {"sources", json::array({gid, other})}};
            answer.update({{"decision", "verified"},
                           {"reason", "One named color role verified across two admitted scenes"},
                           {"rules", json::array({learned})},
                           {"source_endpoint", source},
                           {"changed_endpoint", target}});
        }
        return answer;
    }
    json evaluate_preservation(const Nominate &vote) {
        auto surface = binding.at("surface").get<string>();
        string observed = "PAINT " + noun + " KEEP " + read, flipped = "PAINT " + read + " KEEP " + noun;
        auto roles = [&](const string &q) {
            return vote("Identify one edited object and one protected object. OTHER for ambiguity, a "
                        "condition or any extra change. " +
                            q,
                        {observed, flipped, "OTHER"});
        };
        auto action = [&](const string &q) {
            return vote("PRESERVE for no change, MODIFY for a change, OTHER for ambiguity or a condition. " +
                            q,
                        {"MODIFY", "OTHER", "PRESERVE"});
        };
        auto requested = roles(prompt);
        auto swapped = roles("Repaint the " + read + " teal. " + object_slot(surface, noun) + ".");
        auto condition = vote("Does this depend on a condition? Paint the " + noun + " red only if the " +
                                  read + " is blue.",
                              {"CONDITIONAL", "UNCONDITIONAL"});
        auto edited = vote("How many objects must change? Paint the " + noun + " blue and change the " +
                               read + " to red as well.",
                           {"TWO", "ONE"});
        auto moved = action("Move the " + read + " next to the camera.");
        json answer = refusal("Teacher disagreed on the roles or a negative control");
        answer["votes"] = {{"observed", requested},
                           {"roles_exchanged", swapped},
                           {"conditional", condition},
                           {"second_edit", edited},
                           {"modified_object", moved}};
        if (requested != observed || swapped != flipped || condition != "CONDITIONAL" || edited != "TWO" ||
            moved != "MODIFY")
            return answer;
        vector<string> sources{surface};
        auto suggestions = vote("Paraphrase the instruction using three short distinct imperative sentences, "
                                "one per line. Preserve the noun " +
                                    read + " and its meaning. Instruction: " + object_slot(surface, read),
                                {});
        istringstream lines(suggestions);
        string proposal;
        for (int i = 0; i < 3 && getline(lines, proposal); ++i) {
            // Discard generated text that cannot pass the exact same slot and
            // ownership checks as a user edit. No proposal executes here.
            proposal = norm(proposal);
            if (proposal.empty())
                continue;
            try {
                Session session;
                session.store = path;
                session.previous = summary;
                auto inspected =
                    session.edit(handle, "Paint the " + noun + " orange. " + proposal, false, true);
                if (inspected.at("target") != noun || inspected.at("protected_target") != read)
                    continue;
                proposal = inspected.at("surface");
            } catch (const exception &) {
                continue;
            }
            if (find(sources.begin(), sources.end(), proposal) != sources.end())
                continue;
            auto wording = object_slot(proposal, noun);
            if (roles("Paint the " + read + " orange. " + wording + ".") == flipped &&
                action(wording) == "PRESERVE")
                sources.push_back(proposal);
        }
        string family = "scene.preserve-color.v1";
        json learned = {{"kind", "scene"},
                        {"family", family},
                        {"key", key_for(family, surface)},
                        {"label", "write one diffuse color; preserve another whole object"},
                        {"surfaces", sources},
                        {"source_graph", gid},
                        {"validation_graph", other}};
        answer.update({{"decision", "verified"},
                       {"rules", json::array({learned})},
                       {"reason", "Protected-object wording verified on a distinct scene and reversed roles"},
                       {"independent_write", source},
                       {"independent_read", target},
                       {"authorized_paint_rule", rule.at("rule")}});
        return answer;
    }
    anpm_store *handle = nullptr;
    json summary;
};
} // namespace
std::optional<json> review_scene(const string &path, const json &item, const Nominate &vote) {
    if (!item.contains("parent_scene") || !item.contains("child_revision"))
        return nullopt;
    bool keep = item.value("variant", "") == "preservation";
    if (!keep && !item.value("qualified", false))
        return nullopt;
    unique_ptr<anpm_store, decltype(&anpm_store_close)> db(
        anpm_store_open(path.c_str(), 256u << 20, "always", 1, nullptr, nullptr), anpm_store_close);
    if (!db)
        throw runtime_error("Cannot open scene store for review");
    ScenePair data;
    data.path = path;
    data.handle = db.get();
    try {
        data.prepare(db.get(), item);
        data.summary = item.at("parent_scene").at("revision");
    } catch (const exception &e) {
        return refusal(string("Scene verification withheld. ") + e.what());
    }
    return keep ? data.evaluate_preservation(vote) : data.evaluate_paint(vote);
}
} // namespace anpm::scene
