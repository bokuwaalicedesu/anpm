# Domain discovery lives above libanpm_portable so the dependency graph stays acyclic.
add_library(anpm_portable_host SHARED src/portable_host.cpp)
target_include_directories(anpm_portable_host PUBLIC include PRIVATE "${ANPM_JSON_INCLUDE}")
target_link_libraries(anpm_portable_host PUBLIC anpm_portable PRIVATE anpm_induced anpm_purchase anpm_transport anpm_store)
if(ANPM_SANITIZE)
    target_compile_options(anpm_portable_host PRIVATE -fPIC)
endif()
target_link_libraries(anpm-portable-server PRIVATE anpm_portable_host)
