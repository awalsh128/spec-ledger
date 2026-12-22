#!/bin/sh
# Installs CMake in the image of a CMake project: Kitware's own build, pinned by version and SHA-256. The 3.x line
# still accepts projects whose cmake_minimum_required is too old for CMake 4.
set -eu
VERSION=3.31.10

machine=$(uname -m)
case "${machine}" in
    x86_64) digest=3cb3dd247b6a1de2d0f4b20c6fd4326c9024e894cebc9dc8699758887e566ca7 ;;
    aarch64) digest=a343c6294f770742904e6a6792e0956b5ff8212abfb63cac99237de2e210fa0f ;;
    *)
        echo "error: the C++ kit has no CMake for ${machine}"
        exit 1
        ;;
esac

archive=/tmp/cmake.tar.gz
curl --silent --show-error --fail --location --output "${archive}" \
    "https://github.com/Kitware/CMake/releases/download/v${VERSION}/cmake-${VERSION}-linux-${machine}.tar.gz"
echo "${digest}  ${archive}" | sha256sum --check
tar --extract --gzip --file "${archive}" --strip-components=1 --directory /usr/local \
    --exclude='*/doc' --exclude='*/man' --exclude='*/bin/cmake-gui' --exclude='*/bin/ccmake' --exclude='*/bin/cpack'
rm "${archive}"
