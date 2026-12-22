#!/bin/sh
# The Go compile step. It runs once per check in the kit's image with no network, and writes two programs:
#   /run/spec-ledger/out/adapter  speaks the protocol, and has none of the project's code in it
#   /run/spec-ledger/out/cases    cases.go and glue.go, built inside the project's module
# The build files come from the image, where the dependency step put them; the source roots come from the mount
# at /run/spec-ledger/sources, at their project paths.
set -e
umask 0000
export GOCACHE=/work/cache GOPROXY=off
CASES=specledgercases

# build <output> <package>: the first error goes on a line the core looks for, without the compiler's `# package`
# heading. An import error names the import on its second line.
build() {
    if ! go build -trimpath -o "${1}" "${2}" 2> /work/errors.txt; then
        echo "error: $(grep -v '^#' /work/errors.txt | head -n 2)"
        exit 1
    fi
}

mkdir /work/project
for entry in /run/spec-ledger/*; do
    case "${entry}" in
        /run/spec-ledger/kit | /run/spec-ledger/sources | /run/spec-ledger/out | /run/spec-ledger/glue) ;;
        *) cp -R "${entry}" /work/project/ ;;
    esac
done
cp -R /run/spec-ledger/sources/. /work/project/

build /run/spec-ledger/out/adapter /run/spec-ledger/kit/adapter.go
cd /work/project
mkdir "${CASES}"
cp /run/spec-ledger/kit/cases.go /run/spec-ledger/glue/glue.go "${CASES}/"
build /run/spec-ledger/out/cases "./${CASES}"
# The host reads the output to hash it.
chmod -R a+rX /run/spec-ledger/out/*
