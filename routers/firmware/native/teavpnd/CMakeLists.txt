cmake_minimum_required(VERSION 3.16)
project(teavpnd VERSION 0.1.0 LANGUAGES C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS ON)
include(CTest)

find_path(UBOX_INCLUDE_DIR libubox/uloop.h REQUIRED)
find_path(UBUS_INCLUDE_DIR libubus.h REQUIRED)
find_path(JSONC_INCLUDE_DIR json-c/json.h REQUIRED)
find_library(UBOX_LIBRARY ubox REQUIRED)
find_library(UBUS_LIBRARY ubus REQUIRED)
find_library(BLOBMSG_JSON_LIBRARY blobmsg_json REQUIRED)
find_library(JSONC_LIBRARY json-c REQUIRED)

add_library(teavpn_policy STATIC src/policy.c)
target_include_directories(teavpn_policy PUBLIC src ${JSONC_INCLUDE_DIR})
target_compile_options(teavpn_policy PRIVATE -Wall -Wextra -Werror)
target_link_libraries(teavpn_policy PUBLIC ${JSONC_LIBRARY} m)

add_executable(teavpnd src/teavpnd.c)
target_include_directories(teavpnd PRIVATE ${UBOX_INCLUDE_DIR} ${UBUS_INCLUDE_DIR})
target_compile_options(teavpnd PRIVATE -Wall -Wextra -Werror)
target_link_libraries(teavpnd PRIVATE teavpn_policy ${UBUS_LIBRARY} ${UBOX_LIBRARY} ${BLOBMSG_JSON_LIBRARY})
install(TARGETS teavpnd RUNTIME DESTINATION sbin)

if(BUILD_TESTING)
    add_executable(teavpnd-policy-fixture tests/policy_fixture.c)
    target_compile_options(teavpnd-policy-fixture PRIVATE -Wall -Wextra -Werror)
    target_link_libraries(teavpnd-policy-fixture PRIVATE teavpn_policy)
    # Native fixtures only read caller-supplied JSON on stdin. They cannot
    # operate on a router, run curl, access ubus, or write production state.
    add_test(NAME policy_smoke COMMAND teavpnd-policy-fixture --self-test)
endif()
