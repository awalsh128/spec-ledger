#!/bin/sh
# The dependency step of a CMake project, run in the image build with the network. The working directory holds the
# project's CMake files and nothing else. Configuring them downloads what FetchContent declares. CMake then fails to
# generate, because the sources are not here, so success is the file spec-ledger.cmake writes once every
# CMakeLists.txt has run, not CMake's exit status. Without that file, cmake-error.sh reports why.
set -eu
. "$(dirname "$0")/cmake-error.sh"
ROOT=/opt/spec-ledger/cmake
FETCHED=$ROOT/fetched
unset CXXFLAGS

mkdir -p "$ROOT"
cp -R . "$ROOT/project"
cmake -Wno-dev -S "$ROOT/project" -B "$ROOT/build" \
    -DCMAKE_PROJECT_TOP_LEVEL_INCLUDES=/opt/spec-ledger/kit/spec-ledger.cmake \
    -DSPEC_LEDGER_FETCHED="$FETCHED" > /tmp/configure.log 2>&1 || true
if [ ! -f "$FETCHED" ]; then
    cmake_error /tmp/configure.log
    exit 1
fi
rm /tmp/configure.log
# The compile step runs as this user and writes to a copy of the folder.
chown -R 65534:65534 "$ROOT"
