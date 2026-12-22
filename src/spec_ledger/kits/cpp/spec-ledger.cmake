# Added to a project's own CMake run through CMAKE_PROJECT_TOP_LEVEL_INCLUDES, so the project's files stay as they are.
# Once every CMakeLists.txt has run, it either records that the downloads are done (the image's dependency step, which
# sets SPEC_LEDGER_FETCHED) or adds the adapter as one more program, linked to the project's library.
include_guard(GLOBAL)

# The check runs the adapter from another folder, where compile.sh puts every shared library under lib.
set(CMAKE_BUILD_RPATH "$ORIGIN;$ORIGIN/lib")

# Sets `out` to the library targets defined in `directory` and below. What FetchContent added is skipped, because its
# folders are outside the project.
function(_spec_ledger_libraries directory out)
    set(found)
    get_property(targets DIRECTORY "${directory}" PROPERTY BUILDSYSTEM_TARGETS)
    foreach(target IN LISTS targets)
        get_target_property(type ${target} TYPE)
        if(type MATCHES "^(STATIC|SHARED|OBJECT|INTERFACE)_LIBRARY$")
            list(APPEND found ${target})
        endif()
    endforeach()

    get_property(children DIRECTORY "${directory}" PROPERTY SUBDIRECTORIES)
    foreach(child IN LISTS children)
        cmake_path(IS_PREFIX CMAKE_SOURCE_DIR "${child}" NORMALIZE inside)
        if(inside)
            _spec_ledger_libraries("${child}" nested)
            list(APPEND found ${nested})
        endif()
    endforeach()
    set(${out} "${found}" PARENT_SCOPE)
endfunction()

# Sets `out` to the library the calls link against: the chosen target, or the project's only one.
function(_spec_ledger_library out)
    _spec_ledger_libraries("${CMAKE_SOURCE_DIR}" libraries)
    list(JOIN libraries ", " names)
    set(chosen "$ENV{SPEC_LEDGER_CMAKE_TARGET}")
    if(chosen)
        if(NOT TARGET "${chosen}")
            message(
                FATAL_ERROR
                "spec-ledger.yaml names the CMake target ${chosen}, which the project does not define. "
                "Its library targets: ${names}"
            )
        endif()
        set(${out} "${chosen}" PARENT_SCOPE)
        return()
    endif()

    list(LENGTH libraries count)
    if(count EQUAL 0)
        message(
            FATAL_ERROR
            "the project has no library target, so there is nothing for the calls to link against"
        )
    elseif(count GREATER 1)
        message(
            FATAL_ERROR
            "the project has ${count} library targets (${names}). "
            "Name one in spec-ledger.yaml, as in cmake: { target: name }"
        )
    endif()
    set(${out} "${libraries}" PARENT_SCOPE)
endfunction()

function(_spec_ledger_finish)
    if(SPEC_LEDGER_FETCHED)
        file(TOUCH "${SPEC_LEDGER_FETCHED}")
        return()
    endif()

    _spec_ledger_library(library)
    file(STRINGS /run/spec-ledger/glue/roots.txt roots)
    list(TRANSFORM roots PREPEND "${CMAKE_SOURCE_DIR}/")
    add_executable(spec_ledger_adapter /run/spec-ledger/glue/glue.cpp /run/spec-ledger/kit/adapter.cpp)
    target_include_directories(spec_ledger_adapter PRIVATE /run/spec-ledger/kit ${roots})
    target_link_libraries(spec_ledger_adapter PRIVATE "${library}")
    target_compile_features(spec_ledger_adapter PRIVATE cxx_std_20)
    # A project may build with -Werror or without exceptions, which the kit's own sources are not written for.
    target_compile_options(spec_ledger_adapter PRIVATE -w -fexceptions)
    set_target_properties(
        spec_ledger_adapter
        PROPERTIES OUTPUT_NAME adapter RUNTIME_OUTPUT_DIRECTORY /run/spec-ledger/out
    )
endfunction()

cmake_language(DEFER DIRECTORY "${CMAKE_SOURCE_DIR}" CALL _spec_ledger_finish)
