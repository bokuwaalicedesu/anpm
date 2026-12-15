// The CLI and scheduler share the fitted-model implementation.
namespace anpm::lsm {
int trainer_main(int argc, char **argv);
}
int main(int argc, char **argv) {
    return anpm::lsm::trainer_main(argc, argv);
}
