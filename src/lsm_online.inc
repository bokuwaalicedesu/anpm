// Included by the native trainer to share its tokenizer, checked publication
// primitive, base fitter, verifier and exact graph grader. No teacher transport
// or user-provided code executes on this side of the boundary.
static void require_label(bool ok, const char *error) {
    if (!ok) throw std::runtime_error(error);
}

static unsigned add_name(Features &names, const std::string &name, size_t limit) {
    require_label(valid_name(name), "Invalid supervised symbol");
    auto it = std::find(names.begin(), names.end(), name);
    if (it == names.end()) {
        require_label(names.size() < limit, "Too many supervised symbols");
        names.push_back(name);
        return names.size() - 1;
    }
    require_label(it != names.begin(), "The outside label cannot mark a span or an edge");
    return it - names.begin();
}

static Row supervised_row(const json &e, Model &candidate) {
    Row r;
    r.text = e.at("prompt").get<std::string>();
    r.tokens = tokenize(r.text);
    require_label(!r.tokens.empty(), "Empty supervision");
    r.labels.assign(r.tokens.size(), 0);
    std::map<std::string, std::vector<size_t>> by_type;
    const auto &spans = e.at("spans");
    require_label(spans.is_array() && spans.size() <= max_span_count, "Invalid supervised spans");
    std::vector<size_t> indices;
    for (const auto &s : spans) {
        const auto &begin = s.at("begin"), &end = s.at("end");
        require_label(begin.is_number_integer() && end.is_number_integer(), "Noninteger span");
        auto it = std::find_if(r.tokens.begin(), r.tokens.end(),
                               [&](const auto &t) {return t.begin == begin && t.end == end;});
        require_label(it != r.tokens.end(), "Span differs from encoder token boundaries");
        size_t i = it - r.tokens.begin();
        require_label(!r.labels[i], "Two meanings for one supervised token");
        auto tag = s.at("label").get<std::string>();
        r.labels[i] = add_name(candidate.tag_names, tag, 128);
        if (s.contains("text"))
            require_label(s.at("text") == r.text.substr(it->begin, it->end - it->begin),
                          "Supervised text differs from source");
        indices.push_back(i);
    }
    if (!e.contains("relations")) {
        for (size_t i = 0; i < r.tokens.size(); ++i) {
            if (!r.labels[i]) continue;
            const auto &role = candidate.tag_names[r.labels[i]];
            by_type[role].push_back(i);
            if (role == "PLACE1" || role == "PLACE2") by_type["PLACING"].push_back(i);
        }
        derive_pairs(r, by_type);
    } else {
        auto &links = e.at("relations");
        require_label(links.is_array() && links.size() <= 512, "Invalid supervised edge count");
        for (const auto &link : links) {
            require_label(link.at("from").is_number_integer() && link.at("to").is_number_integer(),
                          "Noninteger edge");
            auto a = indices.at(link.at("from").get<size_t>());
            auto b = indices.at(link.at("to").get<size_t>());
            auto t = add_name(candidate.edge_names, link.at("label").get<std::string>(), 48);
            require_label(a != b && r.links.emplace(std::make_pair(a,b), t).second,
                          "Self or duplicate supervised relation");
        }
    }
    return r;
}

static json checked_example(const Row &row, const std::string &proof, const std::string &split,
                            const Features &role_names, const Features &link_names) {
    require_label(proof.size() == 64 && proof.find_first_not_of("0123456789abcdef") ==
                  std::string::npos, "Expected native verifier proof digest");
    require_label(split == "train" || split == "retention", "Unknown evidence partition");
    json entry = {{"proof", proof}, {"prompt", row.text}, {"split", split},
                  {"spans", json::array()}, {"relations", json::array()}};
    std::map<size_t, size_t> ids;
    for (size_t i = 0; i < row.tokens.size(); ++i) {
        if (!row.labels[i]) continue;
        ids.emplace(i, ids.size());
        entry["spans"].push_back({{"begin", row.tokens[i].begin}, {"end", row.tokens[i].end},
                                  {"label", role_names.at(row.labels[i])}});
    }
    for (auto &[pair, label] : row.links)
        entry["relations"].push_back({{"from", ids.at(pair.first)}, {"to", ids.at(pair.second)},
                                       {"label", link_names.at(label)}});
    return entry;
}

// Keep the already learned encoder and non-linear classifier frozen. A teacher
// update expands the output alphabet and adjusts sparse softmax residuals with
// a bounded multiclass margin update. Both old and new records are rehearsed.
// Low-weight broad features minimize effects on unrelated utterances.
static void grow(Net &net, unsigned width) {
    if (net.n == width) return;
    require_label(width > net.n, "An update cannot remove roles");
    for (auto &[name, row] : net.features)
        row.insert(row.begin() + net.n, width - net.n, name == "bias" ? -5.f : 0.f);
    Weights head(net.width * width, 0);
    for (unsigned j = 0; j < net.width; ++j)
        std::copy_n(net.classifier.begin()+j*net.n, net.n, head.begin()+j*width);
    net.classifier = std::move(head);
    net.n = width;
}
static bool move_margin(Net &net, const Features &features, unsigned target, float margin, const Net &original, bool rehearse,
                        const std::set<std::string> *frozen = nullptr) {
    Weights hidden;
    auto pred = net.forward(features, hidden);
    unsigned rival = target == 0 ? 1 : 0;
    for (unsigned i = 0; i < net.n; ++i)
        if (i != target && pred[i] > pred[rival]) rival = i;
    float loss = margin + pred[rival] - pred[target];
    if (loss <= 0) return false;
    // Some annotated base pairs are inherently indistinguishable to the
    // current feature map. Rehearse only margins this teacher already held,
    // rather than repeatedly changing them whenever an unrelated row arrives.
    if (rehearse) {
        auto previous = original.forward(features, hidden);
        for (unsigned j = 0; j < previous.size(); ++j)
            if (j != target && previous[target] - previous[j] < margin)
                return false;
    }
    // A novel directed role pair or phrase feature can be adjusted without
    // perturbing coefficients shared with the prior domains. A global bias
    // would let a new relation suppress unrelated links during softmax.
    auto scale = [&](const std::string &key) {
        if (key == "bias" || (frozen && frozen->contains(key))) return 0.f;
        if (key.starts_with("s:") || key.starts_with("last:")) return 0.005f;
        if (!original.features.contains(key)) return key.starts_with("w:") ? 128.f : 36.f;
        if (key.starts_with("w:@")) return 0.005f;
        if (key.starts_with("w:")) return 2.f;
        return 1.f;
    };
    float norm = 0;
    for (const auto &k : features) norm += scale(k);
    if (norm <= 0) return false;
    auto step = std::min(0.75f, loss / (2 * norm));
    for (const auto &k : features) {
        if (frozen && frozen->contains(k)) continue;
        auto &v = net.features[k];
        if (v.empty()) v.resize(net.n + net.width);
        v[target] += scale(k) * step;
        v[rival] -= scale(k) * step;
    }
    return true;
}
static void train_residuals(Model &m, const Model &prior, const std::vector<Row> &admit, const std::vector<Row> &replay,
                            json &report, const std::set<std::string> &frozen) {
    grow(m.spans, m.tag_names.size());
    grow(m.links, m.edge_names.size());
    size_t span_updates = 0, edge_updates = 0;
    auto sweep = [&](const std::vector<Row> &rows, float margin, bool old) {
        for (const auto &r : rows) {
            for (size_t i = 0; i < r.tokens.size(); ++i) {
                span_updates += move_margin(m.spans, context(r.tokens,i), r.labels[i], margin,
                                            prior.spans,old, frozen.empty() ? nullptr : &frozen);
                if (!r.labels[i]) continue;
                for (size_t j = 0; j < r.tokens.size(); ++j) {
                    if (i == j || !r.labels[j]) continue;
                    auto edge = r.links.find({i,j});
                    edge_updates += move_margin(m.links,
                        pair_features(r.tokens,r.labels,i,j,m.tag_names),
                        edge == r.links.end() ? 0u : edge->second, margin, prior.links,old);
                }
            }
        }
    };
    report["ram_samples"].push_back(headroom());
    for (int epoch = 0; epoch < 12; ++epoch) {
        if (epoch % 4 == 0) {
            sweep(replay, 1.1f, true);
            report["ram_samples"].push_back(headroom());
        }
        sweep(admit, 4.0f, false);
    }
    report["span_updates"] = span_updates;
    report["edge_updates"] = edge_updates;
}


static json checked_scores(const Model &model, const std::vector<Row> &panel,
                           const Model *prior = nullptr) {
    auto metrics = grade_rows(model, panel, true);
    json lost = json::array();
    std::optional<json> before;
    if (prior) before.emplace(grade_rows(*prior, panel, true));
    auto exact = [](const json &row) {
        return row.at("graph_exact").get<bool>() &&
               !row.at("prediction").contains("uncertain");
    };
    unsigned resolved = 0, known = 0;
    for (size_t i = 0; i < panel.size(); ++i) {
        bool ok = exact(metrics["cases"][i]);
        resolved += ok;
        if (before && exact((*before)["cases"][i])) {
            ++known;
            if (!ok) lost.push_back(digest(panel[i].text));
        }
    }
    metrics.erase("cases");
    metrics["exact_confident"] = resolved;
    if (prior) {
        metrics["prior_confident"] = known;
        metrics["regressions"] = lost;
    }
    return metrics;
}
static std::string initial_model(const fs::path &data, const std::string &corpus, json &report) {
    // Only load the immutable shipped baseline, never another store's active head.
    if (const char *home = std::getenv("HOME")) {
        auto p = fs::path(home) / ".cache/anpm/semantic-v1/base.lsm";
        if (fs::is_regular_file(p) && fs::file_size(p) <= 16*1024*1024) {
            auto bytes = read(p);
            auto candidate = load_bytes(bytes);
            if (candidate.corpus == digest(corpus) && candidate.spans.width == hidden_width &&
                candidate.tag_names == labels && candidate.edge_names == edges) {
                report["base"] = "pretrained";
                return bytes;
            }
        }
    }
    report["base"] = "fitted";
    return fit_checked(corpus, false, report["base_fit"]);
}
static json train_verified(const fs::path &store, const fs::path &data, const json &verified, const Gate &gate) {
    auto started = Clock::now();
    require_label(fs::is_directory(store) && !store.empty(), "Missing training store");
    require_label(verified.is_array() && verified.size() <= 1024, "Invalid teaching batch");
    const auto sidecars = store / "semantic-examples.v1";
    const auto home = store / "semantic-model.v2";
    const auto active = home / "active.lsm";
    json report = {{"schema","anpm.semantic-update.v2"}, {"training_runs",0},
                   {"decision","no_verified_examples"}, {"worker_examples",0},
                   {"active_model",active_path(store)}};
    std::set<std::string> events;
    if (fs::is_directory(sidecars))
        for (const auto &file : fs::directory_iterator(sidecars)) {
            if (file.path().extension() == ".json")
                events.insert(file.path().stem().string());
            require_label(events.size() <= 1024, "Too many worker examples");
        }
    if (events.empty() && verified.empty()) return report;
    fs::create_directories(home);
    FD trainer(open((home/"training.lock").c_str(), O_CREAT|O_RDWR|O_CLOEXEC|O_NOFOLLOW,0600));
    require_label(flock(trainer.fd,LOCK_EX)==0,"Cannot serialize background training");
    report["ram_samples"].push_back(headroom());
    const auto expected = active_id(active);
    report["prior"] = expected;
    auto corpus = read(data/"train.txt");
    auto base_digest = digest(corpus);
    auto bytes = expected == "empty" ? initial_model(data, corpus, report) : read(active);
    auto prior = load_bytes(bytes);
    require_label(expected == "empty" || prior.id == expected, "Changed LSM generation");
    report["model_id"] = prior.id;
    report["active_model"] = active_path(store);
    auto model = prior;
    auto ledger_path = [&](const std::string &id) {return home/(id+".examples.cbor");};
    json ledger = {{"schema","anpm.semantic-ledger.v2"}, {"base",base_digest},
                   {"examples",json::object()}};
    if (prior.corpus != base_digest) {
        const auto path = ledger_path(prior.id);
        require_label(!fs::is_symlink(path) && fs::file_size(path) <= 8*1024*1024,
                      "Invalid training ledger");
        auto buf = read(path);
        require_label(digest(buf) == prior.corpus, "Ledger does not match the active model");
        ledger = json::from_cbor(buf);
        require_label(ledger.at("base")==base_digest && ledger.at("schema")=="anpm.semantic-ledger.v2",
                      "Base corpus changed since previous update");
    }
    auto &records = ledger.at("examples");
    const size_t old_count = records.size();
    auto dev = dataset(read(data/"dev.txt"),false);
    auto retention = dataset(read(data/"retention.txt"),false);
    std::set<std::string> evaluation;
    for (auto &row : dev) evaluation.insert(row.text);
    for (auto &row : retention) evaluation.insert(row.text);
    auto collect = [&](json normalized) {
        auto prompt = normalized.at("prompt").get<std::string>();
        require_label(!evaluation.contains(prompt), "Example overlaps the promotion gate");
        auto key = digest(prompt);
        if (records.contains(key)) {
            auto prior_row = records.at(key);
            prior_row.erase("proof");
            normalized.erase("proof");
            require_label(prior_row == normalized, "Conflicting labels or data partition");
            return;
        }
        require_label(records.size() < 1024, "Verified rehearsal budget exceeded");
        records[key] = std::move(normalized);
    };
    for (const auto &entry : verified) {
        auto parsed = supervised_row(entry,model);
        collect(checked_example(parsed,entry.at("proof"),entry.value("split","train"),
                               model.tag_names,model.edge_names));
    }
    for (const auto &event : events) {
        const auto example = verified_event(store,event.c_str());
        try {
            auto r = parse(align_example(example,corpus),0);
            collect(checked_example(r,example.at("proof"),"train",labels,edges));
        } catch (const std::runtime_error &ex) {
            report["unusable_worker_rows"].push_back({{"event",event},{"reason",ex.what()}});
        }
    }
    report["worker_examples"] = events.size();
    report["before_examples"] = old_count;
    report["after_examples"] = records.size();
    if (old_count == records.size()) {
        report["decision"] = old_count ? "unchanged" : "no_verified_examples";
        return report;
    }
    auto serialized = json::to_cbor(ledger);
    require_label(serialized.size() <= 8*1024*1024,"Teaching ledger size exceeded");
    std::string packed(serialized.begin(),serialized.end());
    model.corpus = digest(packed);
    const auto fence = home/"rollback.source";
    if (fs::exists(fence) && read(fence) == model.corpus) {
        report["decision"] = "withheld";
        report["reason"] = "operator_rollback";
        return report;
    }
    std::vector<Row> training, checks;
    for (auto &entry : records) {
        auto r = supervised_row(entry,model);
        (entry.at("split") == "train" ? training : checks).push_back(std::move(r));
    }
    report["training_rows"] = training.size();
    report["control_rows"] = checks.size();
    if (training.empty()) {
        report["decision"]="withheld";
        report["reason"]="no_training_rows";
        return report;
    }
    auto replay = dataset(corpus,true);
    for (const auto &r : replay)
        require_label(!records.contains(digest(r.text)) ||
                      records.at(digest(r.text)).at("split") != "retention",
                      "Control belongs to training corpus");
    report["replay_rows"] = replay.size();
    // Relabeling this copy exposes new label names for grading only. Its
    // original networks cannot predict classes which were never available.
    prior.tag_names = model.tag_names;
    prior.edge_names = model.edge_names;
    // Retry once from the same prior when new answers have no verified basis.
    // The failed weights never become active, even transiently.
    std::set<std::string> frozen;
    for (unsigned attempt = 0; attempt < 2; ++attempt) {
        std::map<std::string, std::string> inspected;
        report["training_runs"] = attempt + 1;
        train_residuals(model,prior,training,replay,report,frozen);
        auto candidate = serialize(model);
        auto saved = load_bytes(candidate);
        model.id = saved.id;
        for (const auto &row:training)
            require_label(infer(model,row.text,true)==infer(saved,row.text,true),
                          "Published logits differ from candidate");
        auto d = checked_scores(saved,dev,&prior);
        auto r = checked_scores(saved,retention,&prior);
        auto t = checked_scores(saved,training,&prior);
        auto c = checked_scores(saved,checks,&prior);
        report["dev"]=d;
        report["retention"]=r;
        report["evidence"]=t;
        report["controls"]=c;
        report["model_bytes"]=candidate.size();
        report["candidate"]=saved.id;
        report["corpus_sha256"]=model.corpus;
        report["artifact_sha256"]=digest(candidate);
        bool ok = d["regressions"].empty() && d["explicit_veto"][0] == d["explicit_veto"][1] &&
                  d["exact_confident"].get<size_t>() >= dev.size()/2 &&
                  r["exact_confident"] == r["rows"] && t["exact_confident"] == t["rows"] &&
                  c["exact_confident"] == c["rows"];
        if (gate) {
            try {
                report["serving"] = gate([&](const std::string &text) {
                    if (!attempt && inspected.size() < 2048 && text.size() <= 4096)
                        inspected.emplace(digest(text),text);
                    return infer(saved, text, true);
                });
            } catch (const std::exception &e) {
                report["serving"] = {{"pass", false}, {"reason", e.what()}};
            }
            const auto &check = report.at("serving");
            ok = ok && check.is_object() && check.contains("pass") &&
                 check.at("pass").is_boolean() && check.at("pass").get<bool>();
        }
        if (!ok && !attempt && gate && report["serving"].is_object() &&
            report["serving"].contains("unverified_answer") &&
            report["serving"]["unverified_answer"] == true) {
            // Preserve feature contributions at the uncertain spans of a
            // previously deferred probe. Never use its proposed answer as a label.
            for (auto &row : report["serving"].value("rows",json::array())) {
                if (row.value("pass",true) || row.value("expected","") != "unverified_language")
                    continue;
                auto it = inspected.find(row.value("input_sha256",""));
                if (it == inspected.end()) continue;
                auto old = infer(prior,it->second,false);
                auto tokens = tokenize(it->second);
                for (auto &u : old.value("uncertain",json::array())) {
                    for (size_t i=0; i<tokens.size(); ++i) {
                        if (tokens[i].begin != u.at("begin").get<size_t>()) continue;
                        auto features = context(tokens,i);
                        frozen.insert(features.begin(),features.end());
                    }
                }
            }
            report["frozen_features"] = frozen.size();
            report["rejected_candidate"] = {{"id", saved.id}, {"serving", report["serving"]}};
            report["ram_samples"].push_back(headroom());
            model = prior;
            model.corpus = digest(packed);
            continue;
        }
        if (!ok) {
            report["decision"]="withheld";
            report["reason"]="promotion_gate";
        } else {
            report["ram_samples"].push_back(headroom());
            FD lock(open((home/"publish.lock").c_str(), O_CREAT|O_RDWR|O_CLOEXEC|O_NOFOLLOW,0600));
            require_label(flock(lock.fd,LOCK_EX)==0, "Cannot lock LSM promotion");
            require_label(active_id(active) == expected, "Stale LSM promotion");
            publish(ledger_path(saved.id),packed);
            publish(home/(saved.id+".lsm"),candidate);
            publish(home/"rollback.lsm",bytes);
            publish(active,candidate);
            report["decision"]="published";
            report["model_id"]=saved.id;
            report["active_model"]=active.string();
        }
        break;
    }
    report["elapsed_ms"]=std::chrono::duration<double,std::milli>(Clock::now()-started).count();
    return report;
}

