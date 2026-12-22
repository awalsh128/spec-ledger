package io.github.awalsh128.specledger;

import java.io.File;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.Optional;

/**
 * Where the plugin finds the {@code spec-ledger} executable: the path set in Settings when there is one,
 * else {@code spec-ledger} on the PATH. Nothing is downloaded.
 */
public final class ServerLocation {

    private static final String EXECUTABLE = "spec-ledger";
    private static final String SETTINGS_PAGE = "Settings > Tools > spec-ledger";

    /** A found executable, or the message that says why none was found and what to do. */
    public record Found(Optional<Path> executable, String problem) {
        static Found at(Path executable) {
            return new Found(Optional.of(executable), "");
        }

        static Found missing(String problem) {
            return new Found(Optional.empty(), problem);
        }
    }

    private ServerLocation() {}

    /**
     * Finds the executable.
     *
     * @param configured the path from Settings; blank when unset
     * @param pathVariable the PATH as the IDE's environment sees it; may be null
     */
    public static Found find(String configured, String pathVariable) {
        String trimmed = configured == null ? "" : configured.strip();
        if (!trimmed.isEmpty()) {
            return fromSetting(Path.of(trimmed));
        }
        return onPath(pathVariable == null ? "" : pathVariable)
            .map(Found::at)
            .orElseGet(() ->
                Found.missing(
                    "spec-ledger was not found on the PATH. Install it with " +
                        "`uv tool install --from <clone> 'spec-ledger[lsp]'`, or set its path in " +
                        SETTINGS_PAGE +
                        "."
                )
            );
    }

    private static Optional<Path> onPath(String pathVariable) {
        return Arrays.stream(pathVariable.split(File.pathSeparator))
            .filter(folder -> !folder.isBlank())
            .map(folder -> Path.of(folder, EXECUTABLE))
            .filter(candidate -> Files.isRegularFile(candidate) && Files.isExecutable(candidate))
            .findFirst();
    }

    private static Found fromSetting(Path executable) {
        if (!Files.isRegularFile(executable)) {
            return Found.missing(
                "The spec-ledger path in " + SETTINGS_PAGE + " is not a file: " + executable
            );
        }
        if (!Files.isExecutable(executable)) {
            return Found.missing(
                "The spec-ledger path in " + SETTINGS_PAGE + " is not executable: " + executable
            );
        }
        return Found.at(executable);
    }
}
