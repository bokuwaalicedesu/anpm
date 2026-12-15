#include "anpm/engine.h"
#include "anpm/graph_codec.h"
#include "anpm/store.h"

#include <nlohmann/json.hpp>

#include <unistd.h>

#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <iostream>
#include <optional>
#include <sstream>
#include <string>

using json = nlohmann::json;

namespace {

std::string default_store_dir() {
    if (const char *env = std::getenv("ANPM_CHECKPOINT_DIR"); env && *env) return env;
    if (const char *xdg = std::getenv("XDG_STATE_HOME"); xdg && *xdg) {
        return (std::filesystem::path(xdg) / "anpm/pathways").string();
    }
    const char *home = std::getenv("HOME");
    return (std::filesystem::path(home ? home : ".") / ".local/state/anpm/pathways").string();
}

void print_usage(std::ostream &os) {
    os << "Usage: anpm-serve [options]\n"
       << "  --store <dir>        ANPM pathway store directory (default: $ANPM_CHECKPOINT_DIR or ~/.local/state/anpm/pathways)\n"
       << "  --prompt <text>      Prompt to serve (reads stdin if omitted)\n"
       << "  --reference <iso>    Fixed ISO-8601 reference timestamp with timezone offset\n"
       << "  --zone <iana>        Default IANA timezone (default: Asia/Tokyo)\n"
       << "  --image <path>       Optional PNG attachment path\n"
       << "  --grounded           Enable grounded domain routing\n"
       << "  --max-tokens <int>   Maximum general response token budget\n"
       << "  --no-teacher         Block all teacher/network calls (local ANPM pathways only)\n"
       << "  --semantic-mode MODE assist (default), shadow, or off\n"
       << "  --semantic-model FILE  Local fitted encoder bundle\n"
       << "  --offline            Alias for --no-teacher\n"
       << "  --check-live         Run a strictly read-only probe without writing to --store\n"
       << "  --save               Append completed run to history JSONL (disabled under --check-live)\n"
       << "  --json               Print full structured JSON output\n"
       << "  -h, --help           Show this help message\n";
}

std::string trim_str(const std::string &s) {
    size_t a = 0, b = s.size();
    while (a < b && (s[a] == ' ' || s[a] == '\t' || s[a] == '\r' || s[a] == '\n')) ++a;
    while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t' || s[b - 1] == '\r' || s[b - 1] == '\n')) {
        --b;
    }
    return s.substr(a, b - a);
}

int run_check_live_store_probe(const std::string &store_dir, bool as_json) {
    anpm_store *st = anpm_store_open(store_dir.c_str(), 256ULL * 1024ULL * 1024ULL, "always", 1,
                                     nullptr, nullptr);
    if (!st) {
        std::cerr << "anpm-serve: failed to open store '" << store_dir
                  << "': " << anpm_store_last_error() << "\n";
        return 1;
    }
    char *rec_out = nullptr;
    int rrc = anpm_store_records(st, 0, &rec_out);
    json recs = (rrc == 1 && rec_out) ? json::parse(rec_out) : json::array();
    if (rec_out) anpm_store_free(rec_out);
    anpm_store_close(st);

    char *pm_out = nullptr;
    json phrase_stats = json::object();
    if (anpm_phrase_memory_save(store_dir.c_str(), R"({"action":"stats"})", &pm_out) == 1 &&
        pm_out) {
        phrase_stats = json::parse(pm_out);
        anpm_engine_free(pm_out);
    } else if (pm_out) {
        anpm_engine_free(pm_out);
    }

    /* Read-only nomination probe (verifies ARTR1 router bank decodes cleanly) */
    char *nom_out = nullptr;
    int nrc = anpm_router_text_nomination("What day is tomorrow?", store_dir.c_str(), &nom_out);
    json nom = (nrc == 1 && nom_out) ? json::parse(nom_out) : json(nullptr);
    if (nom_out) anpm_engine_free(nom_out);

    json report = {{"ok", true},
                   {"mode", "check_live"},
                   {"read_only", true},
                   {"store", store_dir},
                   {"record_count", recs.size()},
                   {"phrase_memory", phrase_stats},
                   {"sample_nomination", nom}};
    if (as_json) {
        std::cout << report.dump(2) << "\n";
    } else {
        std::cout << "Store OK (read-only): " << store_dir << " | records=" << recs.size()
                  << " | phrases_admitted=" << phrase_stats.value("admitted", 0) << "\n";
    }
    return 0;
}

} // namespace

int main(int argc, char **argv) {
    std::string store_dir = default_store_dir();
    std::optional<std::string> prompt, semantic_mode, semantic_model;
    std::optional<std::string> reference;
    std::string zone = "Asia/Tokyo";
    std::optional<std::string> image_path;
    bool grounded = false;
    std::optional<int> max_tokens;
    bool no_teacher = false;
    bool check_live = false;
    bool save = false;
    bool as_json = false;

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        auto need_val = [&](const char *flag) -> std::string {
            if (i + 1 >= argc) {
                std::cerr << "anpm-serve: missing value for " << flag << "\n";
                std::exit(2);
            }
            return argv[++i];
        };
        if (arg == "-h" || arg == "--help") {
            print_usage(std::cout);
            return 0;
        } else if (arg == "--store") {
            store_dir = need_val("--store");
        } else if (arg == "--prompt") {
            prompt = need_val("--prompt");
        } else if (arg == "--reference") {
            reference = need_val("--reference");
        } else if (arg == "--zone") {
            zone = need_val("--zone");
        } else if (arg == "--image") {
            image_path = need_val("--image");
        } else if (arg == "--grounded") {
            grounded = true;
        } else if (arg == "--max-tokens") {
            std::string val = need_val("--max-tokens");
            try {
                max_tokens = std::stoi(val);
            } catch (...) {
                std::cerr << "anpm-serve: invalid --max-tokens: " << val << "\n";
                return 2;
            }
        } else if (arg == "--semantic-mode") {
            semantic_mode = need_val("--semantic-mode");
        } else if (arg == "--semantic-model") {
            semantic_model = need_val("--semantic-model");
        } else if (arg == "--no-teacher" || arg == "--offline") {
            no_teacher = true;
        } else if (arg == "--check-live") {
            check_live = true;
        } else if (arg == "--save") {
            save = true;
        } else if (arg == "--json") {
            as_json = true;
        } else if (!arg.empty() && arg[0] != '-' && !prompt.has_value()) {
            prompt = arg;
        } else {
            std::cerr << "anpm-serve: unknown option '" << arg << "'\n";
            print_usage(std::cerr);
            return 2;
        }
    }

    /* Read stdin if --prompt was not supplied and stdin is piped */
    if (!prompt.has_value() && !::isatty(STDIN_FILENO)) {
        std::ostringstream ss;
        ss << std::cin.rdbuf();
        std::string stdin_text = trim_str(ss.str());
        if (!stdin_text.empty()) prompt = stdin_text;
    }

    if (check_live && !prompt.has_value()) {
        return run_check_live_store_probe(store_dir, as_json);
    }

    if (!prompt.has_value() || trim_str(*prompt).empty()) {
        std::cerr << "anpm-serve: --prompt is required (or pipe prompt on stdin, or use --check-live)\n";
        return 2;
    }

    json opts = {{"default_zone", zone},
                 {"save", check_live ? false : save},
                 {"grounded", grounded},
                 {"teacher_blocked", no_teacher || check_live},
                 {"offline", no_teacher || check_live},
                 {"read_only", check_live}};
    if(semantic_mode) opts["semantic_mode"]=*semantic_mode;
    if(semantic_model) opts["semantic_model"]=*semantic_model;
    if (reference.has_value()) opts["instant"] = *reference;
    if (image_path.has_value()) opts["image"] = *image_path;
    if (max_tokens.has_value()) opts["general_max_tokens"] = *max_tokens;

    char *run_out = nullptr;
    int rc = anpm_engine_ask(store_dir.c_str(), prompt->c_str(), opts.dump().c_str(), nullptr,
                             nullptr, nullptr, nullptr, &run_out);
    if (rc != 1 || !run_out) {
        std::cerr << "anpm-serve: error: " << anpm_engine_last_error() << "\n";
        if (run_out) anpm_engine_free(run_out);
        return 1;
    }

    json run = json::parse(run_out);
    anpm_engine_free(run_out);

    if (as_json) {
        std::cout << run.dump(2) << "\n";
    } else {
        if (run.contains("answer") && run["answer"].is_string() &&
            !run["answer"].get<std::string>().empty()) {
            std::cout << run["answer"].get<std::string>() << "\n";
        } else {
            std::string route = run.value("route", "unknown");
            std::string reason =
                (run.contains("reason") && run["reason"].is_string()) ? run["reason"].get<std::string>() : "";
            std::cout << "[" << route << "] "
                      << (reason.empty() ? "No local answer produced" : reason) << "\n";
        }
    }

    bool ok = run.value("accepted", false) ||
              (run.contains("answer") && run["answer"].is_string() &&
               !run["answer"].get<std::string>().empty());
    return (ok || check_live) ? 0 : 1;
}
