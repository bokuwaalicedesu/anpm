// Request-correlated observations for ordinary text generation. Only the
// inference thread touches an observed request's counters and the event journal.
#pragma once
#include <cstdlib>
#include <fstream>
#include <map>
#include <mutex>

struct observed_inference {
    std::string id;
    std::string name_space;
    llama_tokens prompt;
    int prompt_rows = 0;
    int decode_rows = 0;
    int64_t started = 0;
    json result;
};

class inference_observer {
    std::ofstream journal;
    std::mutex mutex;
    std::map<int, std::weak_ptr<observed_inference>> pending;

public:
    inference_observer() {
        if (const char * path = std::getenv("ANPM_EVENTS")) {
            journal.open(path, std::ios::app);
            if (!journal.is_open()) throw std::runtime_error("Cannot open Inkling observation journal");
        }
    }

    void bind(int task, const std::shared_ptr<observed_inference> & observation) {
        std::lock_guard<std::mutex> lock(mutex);
        pending[task] = observation;
    }
    void unbind(int task) {
        std::lock_guard<std::mutex> lock(mutex);
        pending.erase(task);
    }
    std::shared_ptr<observed_inference> take(int task) {
        std::lock_guard<std::mutex> lock(mutex);
        const auto it = pending.find(task);
        if (it == pending.end()) return {};
        auto observation = it->second.lock();
        pending.erase(it);
        return observation;
    }

    bool tracing() const { return journal.is_open(); }
    void event(const observed_inference & run, json item) {
        if (!tracing()) return;
        item["request_id"] = run.id;
        item["route"] = "inkling";
        item["monotonic_us"] = ggml_time_us();
        journal << safe_json_to_str(item) << '\n' << std::flush;
    }
    void begin(observed_inference & run) {
        run.started = ggml_time_us();
        event(run, {{"kind","route"},{"prompt_tokens",run.prompt.size()},
                    {"namespace",run.name_space},{"reason","ordinary_inference"}});
    }
    void finish(observed_inference & run, const char * reason) {
        // Retain the existing measurement fields for frozen benchmark readers.
        const json storage = {{"paths",0},{"edges",0},{"nodes",0},{"file_bytes",0},
                              {"payload_bytes",0},{"reserved_bytes",0}};
        run.result = {{"request_id",run.id},{"namespace",run.name_space},{"route","inkling"},
                      {"runtime","inkling-observer-v1"},{"eligible",false},{"recorded",false},
                      {"lookup_us",0},{"record_us",0},{"before",storage},{"after",storage},
                      {"prompt_rows",run.prompt_rows},{"decode_rows",run.decode_rows},
                      {"prompt_ids",run.prompt},{"elapsed_us",ggml_time_us()-run.started}};
        event(run, {{"kind","finish"},{"reason",reason},{"anpm",run.result}});
    }
};
