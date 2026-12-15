cmake_minimum_required(VERSION 3.20)
cmake_policy(SET CMP0141 NEW)
set(CMAKE_MSVC_DEBUG_INFORMATION_FORMAT Embedded)  # /Z7: /Zi needs mspdbsrv, which fails under Wine

# Cross-compiling from Linux: pass -DCMAKE_TOOLCHAIN_FILE=cmake/clang-cl-xwin.cmake (used by CI)
# or cmake/msvc-wine.cmake. On Windows, a normal Visual Studio / Build Tools generator works.
project(LivePositions VERSION 1.1.0 LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreadedDLL")  # must match AsaApi.dll: std::string crosses the DLL boundary

set(DEPS "${CMAKE_CURRENT_SOURCE_DIR}/deps")
set(ASAAPI_SRC "${DEPS}/AsaApi/AsaApi/Core/Public" CACHE PATH "AsaApi public headers")
set(ASAAPI_LIB "${DEPS}/AsaApi.lib" CACHE FILEPATH "AsaApi import library (from the AsaApi release zip)")
set(FMT_INCLUDE "${DEPS}/fmt/include" CACHE PATH "fmt headers")

add_library(LivePositions SHARED src/main.cpp)
target_compile_definitions(LivePositions PRIVATE UNICODE _UNICODE NOMINMAX FMT_HEADER_ONLY)
target_compile_options(LivePositions PRIVATE /utf-8 /EHsc /O2 /permissive-)
target_include_directories(LivePositions PRIVATE ${ASAAPI_SRC} ${ASAAPI_SRC}/API/UE ${ASAAPI_SRC}/API/UE/Windows ${FMT_INCLUDE})
target_link_libraries(LivePositions PRIVATE ${ASAAPI_LIB})
