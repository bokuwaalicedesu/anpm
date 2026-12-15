# Native curriculum command used by the desktop and headless research sessions.
add_executable(anpm-order-training src/order_training_main.cpp)
target_include_directories(anpm-order-training PRIVATE src "${ANPM_JSON_INCLUDE}" "${ANPM_CRYPTO_INCLUDE}" "${ANPM_NATIVE_DEV}/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}")
target_link_libraries(anpm-order-training PRIVATE anpm_workers anpm_store anpm_transport anpm_retail anpm_sleep "${ANPM_CRYPTO}" Threads::Threads)
