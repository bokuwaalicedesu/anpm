# One producer for CLI and UI. Workers depend only on the lower-level domain libraries.
target_sources(anpm_workers PRIVATE src/semantic_teaching.cpp)
target_link_libraries(anpm_engine PRIVATE anpm_workers)
