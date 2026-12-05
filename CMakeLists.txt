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

include(CTest)
if(BUILD_TESTING)
    find_package(Python3 3.12 REQUIRED COMPONENTS Interpreter)
    add_executable(anpm_env_probe tests/env_probe.cpp)
    add_test(NAME environment.cpp_python_binary
        COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/check_environment.py"
                "$<TARGET_FILE:anpm_env_probe>")
    set_tests_properties(environment.cpp_python_binary PROPERTIES TIMEOUT 20)
endif()
