#!/bin/sh
# Checks the repo's formatting and lints the Python code and the language kits; with --fix, it formats first.
# The commit hook and CI run it. It needs uv and the npm dev dependencies (npm ci); each kit's lint needs that
# kit's toolchain: Go, g++ or a JDK.
set -eu

# Pinned here so the hook and CI check with the same versions.
RUFF="ruff==0.17.8"
CLANG_FORMAT="clang-format==23.1.8"
GERSEMI="gersemi==0.30.0"
SHELLCHECK="shellcheck-py==0.12.0.1"
SHFMT="shfmt-py==4.3.0"

KITS=src/spec_ledger/kits
FIX=false
if [ "${1:-}" = "--fix" ]; then
    FIX=true
fi

cd "$(git rev-parse --show-toplevel)"
SCRATCH=$(mktemp -d)
trap 'rm -rf "$SCRATCH"' EXIT

# Regular files only: a kit that shares a file with another holds a link to it.
CPP_FILES=$(find "$KITS" -type f \( -name '*.cpp' -o -name '*.h' \))
CMAKE_FILES=$(find "$KITS" -type f -name '*.cmake')
SHELL_FILES=$(find "$KITS" tools -type f -name '*.sh')
GO_FILES=$(find "$KITS" -type f -name '*.go')

# A commit may go ahead without a kit's toolchain on this machine; CI has them all and skips none.
has() {
    if command -v "$1" > /dev/null 2>&1; then
        return 0
    fi
    if [ -n "${CI:-}" ]; then
        echo "lint: $1 is not installed" >&2
        exit 1
    fi
    echo "lint: skipping the $2 kit's lint; $1 is not installed" >&2
    return 1
}

# The file lists are paths without spaces, so they split on purpose.
# shellcheck disable=SC2086
if $FIX; then
    uvx "$RUFF" format .
    uvx "$RUFF" check --fix .
    npx prettier --write .
    uvx "$CLANG_FORMAT" -i $CPP_FILES
    uvx "$GERSEMI" --definitions $CMAKE_FILES --in-place $CMAKE_FILES
    uvx --from "$SHFMT" shfmt --write $SHELL_FILES
    if has gofmt Go; then
        gofmt -w $GO_FILES
    fi
else
    uvx "$RUFF" format --check .
    uvx "$RUFF" check .
    npx prettier --check .
    uvx "$CLANG_FORMAT" --dry-run --Werror $CPP_FILES
    uvx "$GERSEMI" --definitions $CMAKE_FILES --check $CMAKE_FILES
    uvx --from "$SHFMT" shfmt --diff $SHELL_FILES
    if has gofmt Go; then
        unformatted=$(gofmt -l $GO_FILES)
        if [ -n "$unformatted" ]; then
            echo "gofmt would reformat: $unformatted" >&2
            exit 1
        fi
    fi
fi

# Lint. Each adapter is checked on its own, without the glue the core writes for a check.
# shellcheck disable=SC2086
uvx --from "$SHELLCHECK" shellcheck --external-sources --source-path=SCRIPTDIR $SHELL_FILES
npx tsc -p tools/tsconfig.kits.json
if has g++ C++; then
    g++ -std=c++20 -fsyntax-only -Wall -Wextra -Wpedantic -Werror "$KITS/cpp/adapter.cpp"
fi
if has go Go; then
    # cases.go needs the glue's table of entries, so only the adapter is vetted.
    (cd "$KITS/go" && go vet adapter.go)
fi
if has javac Java; then
    # javac wants a public class in a file of its name. The adapter's exception is never serialized.
    mkdir "$SCRATCH/java"
    cp "$KITS/java/adapter.java" "$SCRATCH/java/Adapter.java"
    javac -Xlint:all,-serial -Werror -d "$SCRATCH/java" "$SCRATCH/java/Adapter.java"
fi
