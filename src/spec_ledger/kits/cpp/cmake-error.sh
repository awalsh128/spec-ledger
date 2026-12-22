#!/bin/sh
# Sourced by the CMake steps (fetch.sh, compile.sh) to report a failed configure.
#
# cmake_error <log>: prints the log, then one `spec-ledger:` line, which the core reports alone. That line is the
# first CMake error in the log with the message CMake prints below it. The message may hold blank lines, and ends
# where the call stack starts. A log with no CMake error gets no such line, and the core reports the log's last line.
cmake_error() {
    cat "${1}"
    awk '
        /CMake Error/ { reading = 1 }
        !reading { next }
        /^[ \t]*Call Stack/ || read_lines == 8 { exit }
        {
            read_lines++
            gsub(/^[ \t]+|[ \t]+$/, "")
            if ($0 != "") message = message (message == "" ? "" : " ") $0
        }
        END { if (message != "") print "spec-ledger: " message }
    ' "${1}"
}
