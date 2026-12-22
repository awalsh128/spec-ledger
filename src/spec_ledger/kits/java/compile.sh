# shellcheck shell=sh
# Compiles the project in the compile container and writes the classes and runtime jars to /run/spec-ledger/out.
# The build files come from the image, where the dependency step put them; the source roots come from the mount
# at /run/spec-ledger/sources, at their project paths, so Gradle's default source sets find them. Files are made
# world-writable so the host can remove the output afterwards.
umask 0000
set -e
cd /work
for entry in /run/spec-ledger/*; do
    case "${entry}" in
        /run/spec-ledger/kit | /run/spec-ledger/sources | /run/spec-ledger/out) ;;
        *) cp -R "${entry}" /work/ ;;
    esac
done
cp -R /run/spec-ledger/sources/. /work/
sh ./gradlew --offline --no-daemon --console=plain --init-script /run/spec-ledger/kit/export.gradle specLedgerExport
# The host reads the output to hash it (D-241). Copied jars keep the cache's modes, which need not be readable.
find /run/spec-ledger/out -mindepth 1 -exec chmod a+rX {} +
