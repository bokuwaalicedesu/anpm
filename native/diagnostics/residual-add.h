// Single-token, single-slot diagnostic for Inkling's FFN residual addition.
#pragma once
#include "ggml-backend.h"
#include "nlohmann/json.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <filesystem>
#include <limits>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

// Inputs must be sampled when their producing nodes finish. ggml's allocator
// may reuse an operand buffer for the ADD output before its own callback fires.
struct ResidualAdd {
    const int slot;
    const std::string phase;
    std::array<std::string,3> names;
    std::array<const ggml_tensor *,3> tensors{};
    std::array<std::vector<float>,3> values;
    std::array<nlohmann::json,3> metadata;
    bool enabled = false;

    ResidualAdd(int selected, std::string when)
        : slot(selected), phase(std::move(when)) {
        const std::string index = "-" + std::to_string(slot);
        names = {"ffn_inp" + index, "ffn_out" + index, "l_out" + index};
    }

    int role(const ggml_tensor *t) const {
        if (!enabled) return -1;
        const auto i = std::find(names.begin(), names.end(), t->name);
        return i == names.end() ? -1 : static_cast<int>(i - names.begin());
    }

    void sample(int index, const ggml_tensor *t) {
        if (tensors[index]) throw std::runtime_error("Duplicate residual tensor marker");
        if (t->type != GGML_TYPE_F32 || t->nb[0] != sizeof(float) ||
            t->ne[0] < 1 || t->ne[0] > 100000 || t->ne[1] < 1 || t->ne[2] != 1 || t->ne[3] != 1) {
            throw std::runtime_error("Expected a dense FP32 channel row at residual marker");
        }
        if (index == 2) {
            if (t->op != GGML_OP_ADD || !tensors[0] || !tensors[1] ||
                t->src[0] != tensors[0] || t->src[1] != tensors[1] ||
                !ggml_are_same_shape(t, t->src[0]) || !ggml_are_same_shape(t, t->src[1])) {
                throw std::runtime_error("Selected ADD differs from observed operand nodes or shapes");
            }
        }
        auto &row = values[index];
        row.resize(t->ne[0]);
        ggml_backend_tensor_get(t, row.data(), (t->ne[1]-1)*t->nb[1], row.size()*sizeof(float));
        for (float x : row) {
            if (!std::isfinite(x)) throw std::runtime_error("Non-finite residual sample");
        }
        tensors[index] = t;
        const auto *storage = t->view_src ? t->view_src : t;
        metadata[index] = {{"name", t->name}, {"op", ggml_op_name(t->op)}, {"dtype", "f32"},
                           {"shape", {t->ne[0],t->ne[1],t->ne[2],t->ne[3]}}, {"sampled_row", t->ne[1]-1},
                           {"buffer", storage->buffer ? ggml_backend_buffer_name(storage->buffer) : "unknown"}};
    }

    nlohmann::json save(const std::filesystem::path &file) const {
        static_assert(std::endian::native == std::endian::little);
        static_assert(sizeof(float) == 4 && std::numeric_limits<float>::is_iec559);
        if (values[2].empty()) throw std::runtime_error("Residual ADD did not execute in the selected phase");
        const uint32_t width = static_cast<uint32_t>(values[2].size());
        size_t mismatches = 0;
        double largest_error = 0;
        for (uint32_t i=0; i<width; ++i) {
            float sum = values[0][i] + values[1][i];
            if (!std::isfinite(sum)) throw std::runtime_error("Non-finite recomputed FP32 sum");
            mismatches += std::bit_cast<uint32_t>(sum) != std::bit_cast<uint32_t>(values[2][i]);
            largest_error = std::max(largest_error, std::abs(static_cast<double>(sum) - values[2][i]));
        }
        FILE *out = std::fopen(file.c_str(), "wbx");
        if (!out) throw std::runtime_error("Cannot create new residual payload");
        bool ok = std::fwrite("ANPMADD1", 1, 8, out) == 8 && std::fwrite(&width, sizeof(width), 1, out) == 1;
        for (const auto &part : values) {
            ok = ok && std::fwrite(part.data(), sizeof(float), width, out) == width;
        }
        if (std::fclose(out) != 0 || !ok) {
            std::filesystem::remove(file);
            throw std::runtime_error("Residual payload write failed");
        }
        return {{"schema", "anpm.residual-add.v1"}, {"file", file.filename().string()},
                {"operation", "GGML_OP_ADD"}, {"phase", phase}, {"slot", slot}, {"width", width},
                {"operand_a", metadata[0]}, {"operand_b", metadata[1]}, {"result", metadata[2]},
                {"mismatched_fp32_bits", mismatches}, {"max_absolute_error", largest_error}};
    }
};
