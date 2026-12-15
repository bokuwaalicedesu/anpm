#pragma once
#include "scene_backend.hpp"
#include "scene_render.hpp"
namespace anpm::scene {
struct Session {
    string store, cid;
    fs::path parent;
    int width = 1024, height = 768;
    json previous = nullptr;
    void read();
    json edit(anpm_store *, const string &, bool, bool inspect = false);
    json probes = json::array(), review = nullptr;
    void seal(anpm_store *, const fs::path &, json &, const json &);
};
json ask(const string &, json, bool);
json teach(const string &, const string &, const json &, const json &, Renderer &, const fs::path &);
} // namespace anpm::scene
