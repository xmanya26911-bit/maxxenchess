cmake_minimum_required(VERSION 3.25)
project(maxxen VERSION 1.0.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_executable(maxxen-1.0.0
    src/main.cpp
)

if(MSVC)
    target_compile_options(maxxen-1.0.0 PRIVATE /W4 /permissive-)
else()
    target_compile_options(maxxen-1.0.0 PRIVATE -Wall -Wextra -Wpedantic)
endif()

# Static-link runtime libraries with MinGW-w64 so the binary stays portable.
if(MINGW)
    target_link_options(maxxen-1.0.0 PRIVATE -static -static-libgcc -static-libstdc++)
endif()
