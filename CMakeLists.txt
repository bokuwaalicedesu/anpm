cmake_minimum_required(VERSION 3.20)
project(anpm VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

option(ANPM_SANITIZE "Run native checks with address and undefined-behavior sanitizers" OFF)
if(ANPM_SANITIZE)
    if(NOT CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang" OR WIN32)
        message(FATAL_ERROR "ANPM_SANITIZE currently requires GCC or Clang on a Unix host")
    endif()
    add_compile_options(-fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer)
    add_link_options(-fsanitize=address,undefined)
    if(CMAKE_SYSTEM_NAME STREQUAL "Linux" AND CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
        # GCC 13 ASan intermittently hangs at startup with PIE on the baseline WSL host.
        add_compile_options(-fno-pie)
        add_link_options(-no-pie)
    endif()
endif()

find_package(Threads REQUIRED)
add_library(anpm_index SHARED src/packed_index.cpp)
target_include_directories(anpm_index PUBLIC include)
add_library(anpm_arena SHARED src/arena.cpp src/direct.cpp)
target_link_libraries(anpm_arena PRIVATE Threads::Threads)
target_include_directories(anpm_arena PUBLIC include)
# Keep the library PIC even in the non-PIE GCC sanitizer test configuration.
set_target_properties(anpm_arena anpm_index PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_arena PRIVATE -fPIC)
    target_compile_options(anpm_index PRIVATE -fPIC)
endif()

# Decode the same checked language programs used by the pinned local Inkling harness.
set(ANPM_NATIVE_DEV "$ENV{HOME}/.local/share/anpm/toolchains/native-dev" CACHE PATH "Optional user-local development headers")
find_path(ANPM_JSON_INCLUDE nlohmann/json.hpp HINTS "$ENV{HOME}/.local/share/anpm/src/llama.cpp/vendor" REQUIRED)
find_path(ANPM_ZLIB_INCLUDE zlib.h HINTS "${ANPM_NATIVE_DEV}/usr/include" REQUIRED)
find_path(ANPM_CRYPTO_INCLUDE openssl/sha.h HINTS "${ANPM_NATIVE_DEV}/usr/include" REQUIRED)
find_library(ANPM_ZLIB NAMES z libz.so.1 REQUIRED)
find_library(ANPM_CRYPTO NAMES crypto libcrypto.so.3 libcrypto.so.1.1 REQUIRED)
add_library(anpm_race SHARED src/race.cpp src/race_store.cpp)
target_include_directories(anpm_race PUBLIC include PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_race PRIVATE anpm_index "${ANPM_CRYPTO}" "${ANPM_ZLIB}" Threads::Threads)
if(ANPM_SANITIZE)
    target_compile_options(anpm_race PRIVATE -fPIC)
endif()

include(CTest)
if(BUILD_TESTING)
    find_package(Python3 3.12 REQUIRED COMPONENTS Interpreter)
    add_executable(anpm_index_test tests/packed_index_test.cpp)
    target_link_libraries(anpm_index_test PRIVATE anpm_index Threads::Threads)
    add_test(NAME index.immutable_lookup COMMAND anpm_index_test)
    add_executable(anpm_arena_test tests/arena_test.cpp)
    target_link_libraries(anpm_arena_test PRIVATE anpm_arena Threads::Threads)
    add_test(NAME arena.stable_ports COMMAND anpm_arena_test)

    add_executable(anpm_direct_test tests/direct_test.cpp)
    target_link_libraries(anpm_direct_test PRIVATE anpm_arena)
    add_test(NAME arena.direct_packed_helpers COMMAND anpm_direct_test)

    add_executable(anpm_env_probe tests/env_probe.cpp)
    add_test(NAME environment.cpp_python_binary
        COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/check_environment.py"
                "$<TARGET_FILE:anpm_env_probe>")
    add_test(NAME viewer.trace_and_replay
        COMMAND "${Python3_EXECUTABLE}" -m unittest discover
                -s "${CMAKE_CURRENT_SOURCE_DIR}/tests" -p "test_path_viewer*.py")
    add_test(NAME desktop.composition
        COMMAND "${Python3_EXECUTABLE}" -m unittest discover
                -s "${CMAKE_CURRENT_SOURCE_DIR}/tests" -p "test_path_desktop.py")
    add_test(NAME moc.calendar_integration
        COMMAND "${Python3_EXECUTABLE}" -m unittest discover
                -s "${CMAKE_CURRENT_SOURCE_DIR}/tests" -p "test_moc*.py")
    set_tests_properties(environment.cpp_python_binary viewer.trace_and_replay desktop.composition moc.calendar_integration PROPERTIES TIMEOUT 20)
endif()

add_library(anpm_report_teacher SHARED src/race_report_teacher.cpp)
target_include_directories(anpm_report_teacher PUBLIC include)
set_target_properties(anpm_report_teacher PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_report_teacher PRIVATE -fPIC)
endif()
if(BUILD_TESTING)
    add_executable(anpm_report_teacher_test tests/race_report_teacher_test.cpp)
    target_link_libraries(anpm_report_teacher_test PRIVATE anpm_report_teacher)
    add_test(NAME race.report_teaching COMMAND anpm_report_teacher_test)
endif()

add_executable(anpm-race src/race_query.cpp)
target_link_libraries(anpm-race PRIVATE anpm_race)

if(BUILD_TESTING)
    add_executable(anpm_race_reader_test tests/race_reader_test.cpp)
    target_include_directories(anpm_race_reader_test PRIVATE "${ANPM_JSON_INCLUDE}")
    target_link_libraries(anpm_race_reader_test PRIVATE anpm_race)
    add_test(NAME race.native_evidence_selection COMMAND anpm_race_reader_test)
endif()
