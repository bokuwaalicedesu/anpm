#!/usr/bin/env bash
# Invoke from the Ubuntu WSL shell through scripts/dev.sh run.
set -euo pipefail
backend=${1:-cpu}
case "$backend" in cpu|cuda) ;; *) echo 'Usage: setup-inkling-engine.sh [cpu|cuda]' >&2; exit 2 ;; esac

tag=b12622
revision=19bc41dbb41e858eebc269b49ccdec1f0d28880c
upstream=https://github.com/ggml-org/llama.cpp.git
work=${ANPM_ENGINE_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/anpm}
src="$work/src/llama.cpp"
build="$work/build/llama.cpp-$tag-$backend"
mkdir -p "$work/src" "$build"
exec 9>"$build/.setup.lock"
flock 9
exec 8>"$work/src/.clone.lock"
flock 8
if [[ ! -e "$src" ]]; then
    git clone --depth 1 --branch "$tag" "$upstream" "$src"
fi
flock -u 8
if [[ $(git -C "$src" remote get-url origin) != "$upstream" ]]; then
    echo "Unexpected source checkout at $src" >&2
    exit 1
fi
if [[ $(git -C "$src" rev-parse HEAD) != "$revision" ]]; then
    printf 'Existing checkout is on another commit. Set ANPM_ENGINE_DIR to a fresh directory to reproduce %s.\n' "$tag" >&2
    exit 1
fi
# Preserve edits in this dedicated checkout so local experiments can rebuild.
git -C "$src" status --short --untracked-files=no

cuda_options=(-DGGML_CUDA=OFF)
if [[ "$backend" == cuda ]]; then
    # NVIDIA's public component archives are pinned to CUDA 12.8 Update 1.
    toolkit="${ANPM_CUDA_ROOT:-$work/toolchains/cuda-12.8.1}"
    if [[ -z "${ANPM_CUDA_ROOT:-}" && ( ! -e "$toolkit/.anpm-12.8.1-complete" || ! -f "$toolkit/include/nvml.h" ) ]]; then
        download="$work/downloads"
        mkdir -p "$download" "$toolkit"
        base=https://developer.download.nvidia.com/compute/cuda/redist
        while read -r component version hash; do
            pack="${component}-linux-x86_64-${version}-archive.tar.xz"
            archive="$download/$pack"
            if [[ ! -f "$archive" ]] || ! (cd "$download" && echo "$hash  $pack" | sha256sum --check --status); then
                curl --fail --location --show-error --silent --retry 3 -o "$archive.part" "$base/$component/linux-x86_64/$pack"
                printf '%s  %s\n' "$hash" "$archive.part" | sha256sum --check
                mv "$archive.part" "$archive"
            fi
            # Shared cuBLAS is used by this build. Its static archives are large.
            tar -xJf "$archive" --strip-components=1 -C "$toolkit" --exclude='*/lib/libcublas*_static.a'
        done <<'PACKAGES'
cuda_nvcc 12.8.93 9961b3484b6b71314063709a4f9529654f96782ad39e72bf1e00f070db8210d3
cuda_cccl 12.8.90 0740e9e01e4f15e17c5ab8d68bba4f8ec0eb6b84edccba4ac45112d2d2174e4b
cuda_cudart 12.8.90 8d566b5fe745c46842dc16945cf36686227536decd2302c372be86da37faca68
cuda_nvml_dev 12.8.90 d68109dcbf59691909c05b01213e5c3d19b4b27f7e7c18e42c6adc0a7f4f6f31
libcublas 12.8.4.1 21718957c2cf000bacd69d36c95708a2319199e39e056f8b4f0f68e3b9f323bb
PACKAGES
        # The standalone nvcc looks for lib64, while the redistributions use lib.
        [[ -e "$toolkit/lib64" ]] || ln -s lib "$toolkit/lib64"
        touch "$toolkit/.anpm-12.8.1-complete"
    fi
    export PATH="$toolkit/bin:$PATH"
    "$toolkit/bin/nvcc" --version
    cuda_options=(-DGGML_CUDA=ON "-DCMAKE_BUILD_RPATH=$toolkit/lib64"
                  "-DCMAKE_EXE_LINKER_FLAGS=-Wl,-rpath-link,$toolkit/lib64"
                  "-DCUDAToolkit_ROOT=$toolkit" "-DCMAKE_CUDA_COMPILER=$toolkit/bin/nvcc"
                  "-DCMAKE_CUDA_ARCHITECTURES=${ANPM_CUDA_ARCH:-89}" "-DCMAKE_CUDA_HOST_COMPILER=$(command -v g++-13)")
fi

cmake -S "$src" -B "$build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_COMPILER=gcc-13 -DCMAKE_CXX_COMPILER=g++-13 \
    -DGGML_NATIVE=OFF -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON \
    -DGGML_BMI2=ON -DGGML_AVX_VNNI=OFF "${cuda_options[@]}" \
    -DLLAMA_BUILD_TESTS=ON -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF \
    -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF -DLLAMA_OPENSSL=OFF
targets=(llama-server llama-bench test-gguf)
if [[ "$backend" == cpu ]]; then
    targets+=(llama-tokenize)
fi
cmake --build "$build" --parallel "${ANPM_BUILD_JOBS:-4}" --target "${targets[@]}"
ctest --test-dir "$build" -R '^test-gguf$' --no-tests=error --output-on-failure
"$build/bin/llama-server" --version
devices=$("$build/bin/llama-server" --list-devices 2>&1)
printf '%s\n' "$devices"
if [[ "$backend" == cuda && "$devices" != *"CUDA0:"* ]]; then
    echo "The CUDA build could not enumerate a CUDA device." >&2
    exit 1
fi
printf 'Source %s\nServer %s\n' "$src" "$build/bin/llama-server"
