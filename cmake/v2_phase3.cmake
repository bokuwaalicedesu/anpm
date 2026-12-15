add_executable(anpm-phase3 src/phase3_main.cpp)
target_include_directories(anpm-phase3 PRIVATE include "${ANPM_JSON_INCLUDE}" "${ANPM_ZLIB_INCLUDE}"
    "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm-phase3 PRIVATE anpm_engine anpm_transport anpm_store
    "${ANPM_CRYPTO}" "${ANPM_ZLIB}" Threads::Threads)
