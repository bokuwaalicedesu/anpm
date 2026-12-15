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
find_library(ANPM_SSL NAMES ssl libssl.so.3 libssl.so.1.1 REQUIRED)
find_path(ANPM_SQLITE_INCLUDE sqlite3.h REQUIRED)
find_library(ANPM_SQLITE NAMES sqlite3 libsqlite3.so.0 REQUIRED)

add_library(anpm_store SHARED
    src/store.cpp
    src/graph_codec.cpp
    src/goods_ir.cpp
    src/links.cpp
    src/ram_guard.cpp)
target_include_directories(anpm_store PUBLIC include PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_SQLITE_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_store PRIVATE anpm_index "${ANPM_CRYPTO}" "${ANPM_ZLIB}" "${ANPM_SQLITE}" Threads::Threads)
set_target_properties(anpm_store PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_store PRIVATE -fPIC)
endif()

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

    add_executable(anpm_store_test tests/store_test.cpp)
    target_include_directories(anpm_store_test PRIVATE "${ANPM_JSON_INCLUDE}")
    target_link_libraries(anpm_store_test PRIVATE anpm_store anpm_index)
    add_test(NAME store.canonical_native COMMAND anpm_store_test)
endif()

add_library(anpm_transport SHARED
    src/transport_http.cpp
    src/native_client.cpp
    src/connected_teacher.cpp
    src/training_supervisor.cpp
    src/router_unanswered.cpp)
target_include_directories(anpm_transport PUBLIC include PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_transport PRIVATE anpm_store "${ANPM_SSL}" "${ANPM_CRYPTO}" Threads::Threads)
set_target_properties(anpm_transport PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_transport PRIVATE -fPIC)
endif()

if(BUILD_TESTING)
    add_executable(anpm_transport_test tests/transport_test.cpp)
    target_include_directories(anpm_transport_test PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
    target_link_libraries(anpm_transport_test PRIVATE anpm_transport anpm_store "${ANPM_SSL}" "${ANPM_CRYPTO}" Threads::Threads)
    add_test(NAME transport.native_teacher_and_http COMMAND anpm_transport_test)
endif()

add_library(anpm_portable SHARED
    src/teaching_claims.cpp
    src/portable_capabilities.cpp
    src/portable_bundle.cpp
    src/portable_teaching.cpp
    src/portable_answers.cpp
    src/portable_server.cpp)
target_include_directories(anpm_portable PUBLIC include PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_portable PRIVATE anpm_store "${ANPM_ZLIB}" "${ANPM_CRYPTO}" Threads::Threads)
set_target_properties(anpm_portable PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_portable PRIVATE -fPIC)
endif()

add_executable(anpm-portable-server src/portable_server_main.cpp)
target_include_directories(anpm-portable-server PRIVATE "${ANPM_JSON_INCLUDE}")
target_link_libraries(anpm-portable-server PRIVATE anpm_portable)

if(BUILD_TESTING)
    add_executable(anpm_portable_test tests/portable_test.cpp)
    target_include_directories(anpm_portable_test PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
    target_link_libraries(anpm_portable_test PRIVATE anpm_portable anpm_store "${ANPM_ZLIB}" "${ANPM_CRYPTO}" Threads::Threads)
    add_test(NAME portable.teaching_bundle_and_server COMMAND anpm_portable_test)
endif()

add_library(anpm_sleep SHARED
    src/sleep_generation.cpp
    src/sleep_direct.cpp
    src/sleep_cycle.cpp
    src/auto_sleep.cpp
    src/component_sleep.cpp
    src/dendrite_numeric.cpp)
target_include_directories(anpm_sleep PUBLIC include PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_sleep PRIVATE anpm_store anpm_index anpm_arena "${ANPM_ZLIB}" "${ANPM_CRYPTO}" ${CMAKE_DL_LIBS} Threads::Threads)
set_target_properties(anpm_sleep PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_sleep PRIVATE -fPIC)
endif()

add_executable(anpm-consolidate src/consolidate_main.cpp)
target_include_directories(anpm-consolidate PRIVATE "${ANPM_JSON_INCLUDE}")
target_link_libraries(anpm-consolidate PRIVATE anpm_sleep anpm_store)

if(BUILD_TESTING)
    add_executable(anpm_sleep_test tests/sleep_test.cpp)
    target_include_directories(anpm_sleep_test PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
    target_link_libraries(anpm_sleep_test PRIVATE anpm_sleep anpm_store anpm_index anpm_arena "${ANPM_ZLIB}" "${ANPM_CRYPTO}" ${CMAKE_DL_LIBS} Threads::Threads)
    add_test(NAME sleep.consolidation_and_dendrites COMMAND anpm_sleep_test)
endif()

add_library(anpm_domains_core SHARED
    src/calendar_domain.cpp
    src/temperature_domain.cpp
    src/percentage_domain.cpp
    src/public_binding.cpp
    src/numeric_handler.cpp)
target_include_directories(anpm_domains_core PUBLIC include PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_domains_core PRIVATE anpm_store anpm_arena "${ANPM_ZLIB}" "${ANPM_CRYPTO}" ${CMAKE_DL_LIBS} Threads::Threads)
set_target_properties(anpm_domains_core PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_domains_core PRIVATE -fPIC)
endif()

if(BUILD_TESTING)
    add_executable(anpm_domains_core_test tests/domains_core_test.cpp)
    target_include_directories(anpm_domains_core_test PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
    target_link_libraries(anpm_domains_core_test PRIVATE anpm_domains_core anpm_store anpm_arena "${ANPM_ZLIB}" "${ANPM_CRYPTO}" ${CMAKE_DL_LIBS} Threads::Threads)
    add_test(NAME domains_core.calendar_temp_pct_numeric COMMAND anpm_domains_core_test)
endif()

add_library(anpm_grounded SHARED
    src/grounded_ops.cpp
    src/grounded_vision.cpp
    src/oven_scene.cpp)
target_include_directories(anpm_grounded PUBLIC include PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_grounded PRIVATE anpm_store anpm_arena "${ANPM_ZLIB}" "${ANPM_CRYPTO}" Threads::Threads)
set_target_properties(anpm_grounded PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_grounded PRIVATE -fPIC)
endif()

if(BUILD_TESTING)
    add_executable(anpm_grounded_test tests/grounded_test.cpp)
    target_include_directories(anpm_grounded_test PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
    target_link_libraries(anpm_grounded_test PRIVATE anpm_grounded anpm_store anpm_arena "${ANPM_ZLIB}" "${ANPM_CRYPTO}" Threads::Threads)
    add_test(NAME grounded.ops_vision_oven_scene COMMAND anpm_grounded_test)
endif()

add_library(anpm_retail SHARED
    src/money_order.cpp
    src/retail_context.cpp
    src/fixed_linear_goods.cpp)
target_include_directories(anpm_retail PUBLIC include PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_retail PRIVATE anpm_store anpm_arena anpm_transport "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" ${CMAKE_DL_LIBS} Threads::Threads)
set_target_properties(anpm_retail PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_retail PRIVATE -fPIC)
endif()

if(BUILD_TESTING)
    add_executable(anpm_retail_test tests/retail_test.cpp)
    target_include_directories(anpm_retail_test PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
    target_link_libraries(anpm_retail_test PRIVATE anpm_retail anpm_store anpm_arena anpm_transport "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" ${CMAKE_DL_LIBS} Threads::Threads)
    add_test(NAME retail.money_order_context_fixed_linear_goods COMMAND anpm_retail_test)
endif()

add_library(anpm_induced SHARED
    src/induced_programs.cpp
    src/induced_teaching.cpp
    src/choice_roles.cpp)
target_include_directories(anpm_induced PUBLIC include PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_induced PRIVATE anpm_store anpm_portable anpm_transport "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" ${CMAKE_DL_LIBS} Threads::Threads)
set_target_properties(anpm_induced PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_induced PRIVATE -fPIC)
endif()

if(BUILD_TESTING)
    add_executable(anpm_induced_test tests/induced_test.cpp)
    target_include_directories(anpm_induced_test PRIVATE "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
    target_link_libraries(anpm_induced_test PRIVATE anpm_induced anpm_store anpm_portable anpm_transport "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" ${CMAKE_DL_LIBS} Threads::Threads)
    add_test(NAME induced.programs_teaching_and_choices COMMAND anpm_induced_test)
endif()

add_library(anpm_relations SHARED
    src/role_projection.cpp
    src/event_relations.cpp
    src/discrete_scalar.cpp)
target_include_directories(anpm_relations PUBLIC include PRIVATE src "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_SQLITE_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_relations PRIVATE anpm_store anpm_race anpm_report_teacher anpm_transport anpm_index "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" "${ANPM_SQLITE}" ${CMAKE_DL_LIBS} Threads::Threads)
set_target_properties(anpm_relations PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_relations PRIVATE -fPIC)
endif()

if(BUILD_TESTING)
    add_executable(anpm_relations_test tests/relations_test.cpp)
    target_include_directories(anpm_relations_test PRIVATE src "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_SQLITE_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
    target_link_libraries(anpm_relations_test PRIVATE anpm_relations anpm_store anpm_race anpm_report_teacher anpm_transport anpm_index "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" "${ANPM_SQLITE}" ${CMAKE_DL_LIBS} Threads::Threads)
    add_test(NAME relations.roles_events_discrete_scalar COMMAND anpm_relations_test)
endif()

add_library(anpm_purchase SHARED
    src/purchase_lexicon.cpp
    src/purchase_semantics.cpp
    src/receipt_engine.cpp)
target_include_directories(anpm_purchase PUBLIC include PRIVATE src "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_purchase PRIVATE anpm_store anpm_arena anpm_transport "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" ${CMAKE_DL_LIBS} Threads::Threads)
set_target_properties(anpm_purchase PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_purchase PRIVATE -fPIC)
endif()

if(BUILD_TESTING)
    add_executable(anpm_purchase_test tests/purchase_test.cpp)
    target_include_directories(anpm_purchase_test PRIVATE src "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
    target_link_libraries(anpm_purchase_test PRIVATE anpm_purchase anpm_store anpm_arena anpm_transport "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" ${CMAKE_DL_LIBS} Threads::Threads)
    add_test(NAME purchase.lexicon_semantics_and_receipts COMMAND anpm_purchase_test)
endif()

add_library(anpm_science SHARED
    src/multi_port_rates.cpp
    src/part_transfer.cpp
    src/explanations.cpp
    src/capacity_food.cpp)
target_include_directories(anpm_science PUBLIC include PRIVATE src "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_science PRIVATE anpm_store anpm_portable anpm_transport "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" ${CMAKE_DL_LIBS} Threads::Threads)
set_target_properties(anpm_science PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_science PRIVATE -fPIC)
endif()

if(BUILD_TESTING)
    add_executable(anpm_science_test tests/science_test.cpp)
    target_include_directories(anpm_science_test PRIVATE src "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
    target_link_libraries(anpm_science_test PRIVATE anpm_science anpm_store anpm_portable anpm_transport "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" ${CMAKE_DL_LIBS} Threads::Threads)
    add_test(NAME science.rates_part_transfer_explanations_food COMMAND anpm_science_test)
endif()

add_library(anpm_counting SHARED
    src/count_lexicon.cpp
    src/count_scope.cpp
    src/count_meaning.cpp
    src/count_operands.cpp
    src/count_clarification.cpp)
target_include_directories(anpm_counting PUBLIC include PRIVATE src "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_counting PRIVATE anpm_store anpm_portable anpm_transport "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" ${CMAKE_DL_LIBS} Threads::Threads)
set_target_properties(anpm_counting PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_counting PRIVATE -fPIC)
endif()

if(BUILD_TESTING)
    add_executable(anpm_counting_test tests/counting_test.cpp)
    target_include_directories(anpm_counting_test PRIVATE src "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
    target_link_libraries(anpm_counting_test PRIVATE anpm_counting anpm_store anpm_portable anpm_transport "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" ${CMAKE_DL_LIBS} Threads::Threads)
    add_test(NAME counting.lexicon_scope_meaning_operands_clarification COMMAND anpm_counting_test)
endif()

add_library(anpm_workers SHARED
    src/router_cycle.cpp
    src/teaching_agenda.cpp
    src/curriculum_worker.cpp
    src/evidence_audit.cpp)
target_include_directories(anpm_workers PUBLIC include PRIVATE src "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_workers PRIVATE anpm_store anpm_transport anpm_portable anpm_sleep anpm_domains_core anpm_grounded anpm_retail anpm_induced anpm_relations anpm_purchase anpm_counting anpm_science anpm_report_teacher anpm_race anpm_arena anpm_index "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" ${CMAKE_DL_LIBS} Threads::Threads)
set_target_properties(anpm_workers PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_workers PRIVATE -fPIC)
endif()

add_executable(anpm-train src/train_main.cpp)
target_include_directories(anpm-train PRIVATE src "${ANPM_JSON_INCLUDE}")
target_link_libraries(anpm-train PRIVATE anpm_workers anpm_store anpm_transport "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" ${CMAKE_DL_LIBS} Threads::Threads)

if(BUILD_TESTING)
    add_executable(anpm_workers_test tests/workers_test.cpp)
    target_include_directories(anpm_workers_test PRIVATE src "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
    target_link_libraries(anpm_workers_test PRIVATE anpm_workers anpm_store anpm_transport anpm_portable anpm_sleep anpm_domains_core anpm_retail anpm_induced anpm_relations "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" ${CMAKE_DL_LIBS} Threads::Threads)
    add_test(NAME workers.router_cycle_agenda_curricula_audit COMMAND anpm_workers_test)
endif()

add_library(anpm_engine SHARED
    src/conversation.cpp
    src/conditional_plan.cpp
    src/router_text.cpp
    src/phrase_memory.cpp
    src/next_concept.cpp
    src/interval_induction.cpp
    src/request_engine.cpp)
target_include_directories(anpm_engine PUBLIC include PRIVATE src "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_SQLITE_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm_engine PRIVATE anpm_store anpm_transport anpm_portable anpm_sleep anpm_domains_core anpm_grounded anpm_retail anpm_induced anpm_relations anpm_purchase anpm_counting anpm_science anpm_race anpm_arena anpm_index "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" "${ANPM_SQLITE}" ${CMAKE_DL_LIBS} Threads::Threads)
set_target_properties(anpm_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(ANPM_SANITIZE)
    target_compile_options(anpm_engine PRIVATE -fPIC)
endif()

add_executable(anpm-serve src/serve_main.cpp)
target_include_directories(anpm-serve PRIVATE src "${ANPM_JSON_INCLUDE}")
target_link_libraries(anpm-serve PRIVATE anpm_engine anpm_store "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" ${CMAKE_DL_LIBS} Threads::Threads)

if(BUILD_TESTING)
    add_executable(anpm_engine_test tests/engine_test.cpp)
    target_include_directories(anpm_engine_test PRIVATE src "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_SQLITE_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
    target_link_libraries(anpm_engine_test PRIVATE anpm_engine anpm_store anpm_transport anpm_portable anpm_sleep anpm_domains_core anpm_grounded anpm_retail anpm_induced anpm_relations anpm_purchase anpm_counting anpm_science anpm_race anpm_arena anpm_index "${ANPM_ZLIB}" "${ANPM_CRYPTO}" "${ANPM_SSL}" "${ANPM_SQLITE}" ${CMAKE_DL_LIBS} Threads::Threads)
    add_test(NAME engine.conversation_plan_router_phrase_concept_request COMMAND anpm_engine_test)
endif()

include(cmake/semantic_api.cmake)
include(cmake/semantic_worker.cmake)
option(ANPM_ENABLE_LSM "Build the optional CPU semantic encoder and native fitting tools" ON)
if(ANPM_ENABLE_LSM)
    include(cmake/semantic_lsm.cmake)
endif()
include(cmake/semantic.cmake)
include(cmake/semantic_maintenance.cmake)
include(cmake/v2_scenes.cmake OPTIONAL)
include(cmake/v2_ui.cmake OPTIONAL)
include(cmake/v2.cmake)

include(cmake/v2_phase3.cmake OPTIONAL)
