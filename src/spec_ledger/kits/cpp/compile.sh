#!/bin/sh
# The C++ compile step. It runs once per check in the gcc image with no network. Every .cpp and .cc under the source
# roots, the glue the core wrote for the bindings, and the adapter are compiled with CXXFLAGS (set by kit.toml) and
# linked into /run/spec-ledger/out/adapter. The first compile error stops the step, and the core reports it.
#   /run/spec-ledger/sources  the source roots at their project paths
#   /run/spec-ledger/glue     glue.cpp, and roots.txt: one source root per line, for the include path
#   /run/spec-ledger/kit      this kit, with adapter.cpp and codec.h
set -e
umask 0000
cd /work

INCLUDES=""
while IFS= read -r root; do
    if [ -n "$root" ]; then
        INCLUDES="$INCLUDES -I/run/spec-ledger/sources/$root"
    fi
done < /run/spec-ledger/glue/roots.txt

find /run/spec-ledger/sources -type f \( -name '*.cpp' -o -name '*.cc' \) | sort > /work/sources.txt
echo /run/spec-ledger/glue/glue.cpp >> /work/sources.txt
echo /run/spec-ledger/kit/adapter.cpp >> /work/sources.txt

OBJECTS=""
index=0
while IFS= read -r source; do
    index=$((index + 1))
    object="/work/unit-$index.o"
    # CXXFLAGS and INCLUDES are lists of words, so they split on purpose.
    g++ $CXXFLAGS $INCLUDES -I/run/spec-ledger/kit -c "$source" -o "$object"
    OBJECTS="$OBJECTS $object"
done < /work/sources.txt

g++ $CXXFLAGS -o /run/spec-ledger/out/adapter $OBJECTS
# The host reads the output to hash it (D-241); the output keeps the container's modes.
find /run/spec-ledger/out -mindepth 1 -exec chmod a+rX {} +
