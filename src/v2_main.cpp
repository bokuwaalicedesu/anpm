#include "anpm/maintenance.h"
#include <iostream>
#include <string>
int main(int argc, char **argv) {
    if (argc != 4 || std::string(argv[1]) != "--store" ||
        (std::string(argv[3]) != "--review-pending" && std::string(argv[3]) != "--status")) {
        std::cerr << "Usage: anpm-learn --store PATH --review-pending|--status\n";
        return 2;
    }
    char *raw = nullptr;
    int rc = (std::string(argv[3]) == "--status" ? anpm_learning_status
                                                 : anpm_learning_step)(argv[2], &raw);
    if (rc != 1) {
        std::cerr << anpm_maintenance_error() << '\n';
        return 1;
    }
    std::cout << raw << '\n';
    anpm_maintenance_free(raw);
}
