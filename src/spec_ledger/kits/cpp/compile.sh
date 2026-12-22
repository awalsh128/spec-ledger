#!/bin/sh
# The C++ compile step. It runs once per check with no network and writes /run/spec-ledger/out/adapter. The first error
# stops the step, and the core reports it. A failed CMake configure is reported by cmake-error.sh.
# A CMake project (its image has /opt/spec-ledger/cmake/project, see fetch.sh) is built by CMake, with the adapter added
# by spec-ledger.cmake. For any other project, every .cpp and .cc under the source roots, the glue the core wrote for
# the bindings, and the adapter are compiled with CXXFLAGS (set by kit.toml) and linked.
#   /run/spec-ledger/sources  the source roots at their project paths
#   /run/spec-ledger/glue     glue.cpp, and roots.txt: one source root per line, for the include path
#   /run/spec-ledger/kit      this kit, with adapter.cpp and codec.h
set -e
umask 0000
. "$(dirname "${0}")/cmake-error.sh"

CMAKE_ROOT=/opt/spec-ledger/cmake
if [ -d "${CMAKE_ROOT}/project" ]; then
    unset CXXFLAGS
    cp -R /run/spec-ledger/sources/. "${CMAKE_ROOT}/project/"
    # The downloads are already in the build folder. CMP0170 makes one that is missing an error.
    if ! cmake -Wno-dev -S "${CMAKE_ROOT}/project" -B "${CMAKE_ROOT}/build" \
        -DCMAKE_PROJECT_TOP_LEVEL_INCLUDES=/run/spec-ledger/kit/spec-ledger.cmake \
        -DSPEC_LEDGER_FETCHED= \
        -DFETCHCONTENT_FULLY_DISCONNECTED=ON \
        -DCMAKE_POLICY_DEFAULT_CMP0170=NEW > /work/configure.log 2>&1; then
        cmake_error /work/configure.log
        exit 1
    fi
    cat /work/configure.log
    cmake --build "${CMAKE_ROOT}/build" --target spec_ledger_adapter --parallel 2
    mkdir /run/spec-ledger/out/lib
    find "${CMAKE_ROOT}" -name '*.so*' -exec cp -L {} /run/spec-ledger/out/lib/ \;
    find /run/spec-ledger/out -mindepth 1 -exec chmod a+rX {} +
    exit 0
fi

cd /work

# g++ reads each list from a response file (@file) and splits it there, so the shell never splits or globs a
# word. CXXFLAGS (from kit.toml) is a list of words; a root is quoted, since it may hold a space.
printf '%s\n' "${CXXFLAGS:-}" > /work/flags.rsp
: > /work/includes.rsp
while IFS= read -r root; do
    if [ -n "${root}" ]; then
        printf "'-I/run/spec-ledger/sources/%s'\n" "${root}" >> /work/includes.rsp
    fi
done < /run/spec-ledger/glue/roots.txt

find /run/spec-ledger/sources -type f \( -name '*.cpp' -o -name '*.cc' \) | sort > /work/sources.txt
echo /run/spec-ledger/glue/glue.cpp >> /work/sources.txt
echo /run/spec-ledger/kit/adapter.cpp >> /work/sources.txt

: > /work/objects.rsp
index=0
while IFS= read -r source; do
    index=$((index + 1))
    object="/work/unit-${index}.o"
    g++ @/work/flags.rsp @/work/includes.rsp -I/run/spec-ledger/kit -c "${source}" -o "${object}"
    echo "${object}" >> /work/objects.rsp
done < /work/sources.txt

g++ @/work/flags.rsp -o /run/spec-ledger/out/adapter @/work/objects.rsp
# The host reads the output to hash it (D-241); the output keeps the container's modes.
find /run/spec-ledger/out -mindepth 1 -exec chmod a+rX {} +
