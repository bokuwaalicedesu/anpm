#include "v2_lessons.hpp"
#include <iostream>
using namespace anpm::learning;
int main(int argc, char **argv) try {
    if (argc < 2)
        return 2;
    for (auto &f : fs::directory_iterator(fs::path(argv[1]) / "router-teaching-v1/pending")) {
        auto o = worker::read_json_file(f.path());
        if (o.at("kind") != "request")
            continue;
        Session s(argv[1], o);
        auto a = s.annotate(o["prompt"], o["teacher_answer"]);
        std::cout << o.at("id") << ": " << a << std::endl;
        if (a.starts_with("RATE|"))
            std::cout << s.variations(o["prompt"]) << std::endl;
    }
} catch (const std::exception &e) {
    std::cerr << e.what() << "\n";
    return 1;
}
