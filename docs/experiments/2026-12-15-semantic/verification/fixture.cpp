#include "semantic.hpp"
#include <iostream>
int main(int argc, char **argv) {
    if (argc != 3 || std::string(argv[1]) != "--qualify-isolated-copy") return 2;
    try {
        anpm::eng::StoreHandle store(argv[2]);
        std::cout << anpm::semantic::prepare_line_capability(store).dump(2) << '\n';
    } catch (const anpm::semantic::Failure &f) {
        std::cerr << f.decision << " " << f.reason << "\n";
        return 1;
    } catch (const std::exception &e) {
        std::cerr << e.what() << "\n";
        return 1;
    }
}
