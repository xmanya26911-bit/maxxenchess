cmake_minimum_required(VERSION 3.25)
project(maxxen VERSION 1.0.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

find_package(Threads REQUIRED)

add_library(fathom STATIC third_party/fathom/src/tbprobe.c)
target_include_directories(fathom PUBLIC third_party/fathom/src)
target_compile_definitions(fathom PRIVATE TB_NO_THREADS)
if(NOT MSVC)
    target_compile_options(fathom PRIVATE -w)
endif()

add_executable(maxxen-1.0.0
    src/main.cpp
    src/process.cpp
    src/config.cpp
    src/time_manager.cpp
    src/uci_engine.cpp
    src/engine_supervisor.cpp
    src/fusion.cpp
    src/logger.cpp
    src/ranker.cpp
    src/syzygy.cpp
)

target_include_directories(maxxen-1.0.0 PRIVATE include third_party/chess third_party/fathom/src)
target_link_libraries(maxxen-1.0.0 PRIVATE Threads::Threads fathom)

add_executable(maxxen_fusion_tests
    tests/test_fusion.cpp
    src/fusion.cpp
    src/ranker.cpp
    src/syzygy.cpp
)
target_include_directories(maxxen_fusion_tests PRIVATE include third_party/chess third_party/fathom/src)
target_link_libraries(maxxen_fusion_tests PRIVATE fathom)

add_executable(maxxen_ranker_cli
    tests/ranker_cli.cpp
    src/ranker.cpp
    src/fusion.cpp
    src/syzygy.cpp
)
target_include_directories(maxxen_ranker_cli PRIVATE include third_party/chess third_party/fathom/src)
target_link_libraries(maxxen_ranker_cli PRIVATE fathom)

add_executable(maxxen_config_uci_tests
    tests/test_config_uci.cpp
    src/config.cpp
    src/uci_engine.cpp
    src/process.cpp
)
target_include_directories(maxxen_config_uci_tests PRIVATE include third_party/chess third_party/fathom/src)
target_link_libraries(maxxen_config_uci_tests PRIVATE Threads::Threads)

add_executable(maxxen_supervisor_tests
    tests/test_supervisor_tri.cpp
    src/config.cpp
    src/uci_engine.cpp
    src/process.cpp
    src/engine_supervisor.cpp
    src/fusion.cpp
    src/logger.cpp
    src/ranker.cpp
    src/syzygy.cpp
    src/time_manager.cpp
)
target_include_directories(maxxen_supervisor_tests PRIVATE include third_party/chess third_party/fathom/src)
target_link_libraries(maxxen_supervisor_tests PRIVATE Threads::Threads fathom)

if(MSVC)
    target_compile_options(maxxen-1.0.0 PRIVATE /W4 /permissive-)
    target_compile_options(maxxen_fusion_tests PRIVATE /W4 /permissive-)
    target_compile_options(maxxen_ranker_cli PRIVATE /W4 /permissive-)
    target_compile_options(maxxen_config_uci_tests PRIVATE /W4 /permissive-)
    target_compile_options(maxxen_supervisor_tests PRIVATE /W4 /permissive-)
else()
    target_compile_options(maxxen-1.0.0 PRIVATE -Wall -Wextra -Wpedantic)
    target_compile_options(maxxen_fusion_tests PRIVATE -Wall -Wextra -Wpedantic)
    target_compile_options(maxxen_ranker_cli PRIVATE -Wall -Wextra -Wpedantic)
    target_compile_options(maxxen_config_uci_tests PRIVATE -Wall -Wextra -Wpedantic)
    target_compile_options(maxxen_supervisor_tests PRIVATE -Wall -Wextra -Wpedantic)
endif()

# Static-link runtime libraries with MinGW-w64 so binaries stay portable.
if(MINGW)
    target_link_options(maxxen-1.0.0 PRIVATE -static -static-libgcc -static-libstdc++)
    target_link_options(maxxen_fusion_tests PRIVATE -static -static-libgcc -static-libstdc++)
    target_link_options(maxxen_ranker_cli PRIVATE -static -static-libgcc -static-libstdc++)
    target_link_options(maxxen_config_uci_tests PRIVATE -static -static-libgcc -static-libstdc++)
    target_link_options(maxxen_supervisor_tests PRIVATE -static -static-libgcc -static-libstdc++)
endif()
