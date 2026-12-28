cmake_minimum_required(VERSION 3.25)
project(maxxen VERSION 1.0.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(Threads REQUIRED)

add_executable(maxxen-1.0.0
    src/main.cpp
    src/process.cpp
    src/config.cpp
    src/time_manager.cpp
    src/uci_engine.cpp
    src/engine_supervisor.cpp
    src/fusion.cpp
    src/logger.cpp
)

target_include_directories(maxxen-1.0.0 PRIVATE include third_party/chess)
target_link_libraries(maxxen-1.0.0 PRIVATE Threads::Threads)

add_executable(maxxen_fusion_tests
    tests/test_fusion.cpp
    src/fusion.cpp
)
target_include_directories(maxxen_fusion_tests PRIVATE include third_party/chess)

if(MSVC)
    target_compile_options(maxxen-1.0.0 PRIVATE /W4 /permissive-)
    target_compile_options(maxxen_fusion_tests PRIVATE /W4 /permissive-)
else()
    target_compile_options(maxxen-1.0.0 PRIVATE -Wall -Wextra -Wpedantic)
    target_compile_options(maxxen_fusion_tests PRIVATE -Wall -Wextra -Wpedantic)
endif()

# Static-link runtime libraries with MinGW-w64 so binaries stay portable.
if(MINGW)
    target_link_options(maxxen-1.0.0 PRIVATE -static -static-libgcc -static-libstdc++)
    target_link_options(maxxen_fusion_tests PRIVATE -static -static-libgcc -static-libstdc++)
endif()
