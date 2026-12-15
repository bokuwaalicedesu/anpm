target_sources(anpm_engine PRIVATE src/semantic.cpp src/semantic_plan.cpp src/desktop_scene.cpp)
target_link_libraries(anpm_engine PRIVATE anpm_race)
if(ANPM_ENABLE_LSM)
    target_compile_definitions(anpm_engine PRIVATE ANPM_ENABLE_LSM=1)
    target_link_libraries(anpm_engine PRIVATE anpm_lsm)
endif()

