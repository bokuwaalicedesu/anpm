#include "anpm/desktop_scene.h"
#include "anpm/grounded.h"

#include <nlohmann/json.hpp>
#include <regex>
#include <string>

// Preserve the desktop's pre-existing dialog shortcuts. Only the grounded
// engine can decide whether a stored scene can actually answer the request.
extern "C" int anpm_desktop_scene_requested(const char *store, const char *prompt) {
    if (!prompt || !*prompt) return 0;
    try {
        std::string text(prompt);
        if (text.size() > 65536) return 0;
        text.erase(0, text.find_first_not_of(" \t\r\n"));
        if (anpm_scene_edit_intent(text.c_str(), nullptr) == 1) return 1;
        static const std::regex explicit_command(
            R"(^(please\s+)?((draw|render)\s+|(generate|create|make)\s+(an? |the )?(image|picture|illustration|rendering)\s+(of|showing)\b))",
            std::regex_constants::icase);
        if (std::regex_search(text, explicit_command)) return 1;
        static const std::regex maybe_scene(R"(^(generate|create)\s+)", std::regex_constants::icase);
        if (!store || !*store || !std::regex_search(text, maybe_scene)) return 0;
        nlohmann::json query = {{"prompt", text}, {"width", 1024}, {"height", 768}, {"candidates", false}};
        char *out = nullptr;
        int rc = anpm_scene_memory_lookup(store, query.dump().c_str(), &out);
        if (out) anpm_grounded_free(out);
        return rc == 1;
    } catch (...) {
        return 0;
    }
}
