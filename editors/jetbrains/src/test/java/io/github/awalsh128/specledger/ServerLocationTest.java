package io.github.awalsh128.specledger;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermissions;
import java.util.Arrays;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.junit.jupiter.params.provider.ValueSource;

class ServerLocationTest {

    private static final String RUNNABLE = "rwxr-xr-x";
    private static final String NOT_RUNNABLE = "rw-r--r--";

    @TempDir
    Path folder;

    private Path file(String folderName, String permissions) throws IOException {
        Path directory = Files.createDirectories(folder.resolve(folderName));
        Path file = directory.resolve("spec-ledger");
        Files.writeString(file, "#!/bin/sh\n");
        Files.setPosixFilePermissions(file, PosixFilePermissions.fromString(permissions));
        return file;
    }

    private static String pathOf(Path... folders) {
        return String.join(File.pathSeparator, Arrays.stream(folders).map(Path::toString).toList());
    }

    @Test
    void find_executableSetInSettings_usesItOverThePath() throws IOException {
        Path configured = file("configured", RUNNABLE);
        Path onPath = file("bin", RUNNABLE);

        var found = ServerLocation.find(configured.toString(), pathOf(onPath.getParent()));

        assertEquals(Optional.of(configured), found.executable());
    }

    @ParameterizedTest
    @NullAndEmptySource
    @ValueSource(strings = { "   " })
    void find_blankSetting_usesTheFirstRunnableSpecLedgerOnThePath(String blank) throws IOException {
        Path notRunnable = file("first", NOT_RUNNABLE);
        Path runnable = file("second", RUNNABLE);
        Path later = file("third", RUNNABLE);
        String path = pathOf(
            folder.resolve("empty"),
            notRunnable.getParent(),
            runnable.getParent(),
            later.getParent()
        );

        var found = ServerLocation.find(blank, path);

        assertEquals(Optional.of(runnable), found.executable());
    }

    @ParameterizedTest
    @NullAndEmptySource
    void find_noSettingAndNothingOnThePath_saysHowToInstallOrSetThePath(String path) {
        var found = ServerLocation.find("", path);

        assertEquals(Optional.empty(), found.executable());
        assertTrue(found.problem().contains("not found on the PATH"), found.problem());
        assertTrue(found.problem().contains("Settings > Tools > spec-ledger"), found.problem());
    }

    @Test
    void find_settingNamesAMissingFile_saysItIsNotAFile() throws IOException {
        Path missing = folder.resolve("nowhere");
        Path onPath = file("bin", RUNNABLE);

        var found = ServerLocation.find(missing.toString(), pathOf(onPath.getParent()));

        assertEquals(Optional.empty(), found.executable());
        assertEquals(
            "The spec-ledger path in Settings > Tools > spec-ledger is not a file: " + missing,
            found.problem()
        );
    }

    @Test
    void find_settingNamesAFileThatCannotRun_saysItIsNotExecutable() throws IOException {
        Path plain = file("configured", NOT_RUNNABLE);

        var found = ServerLocation.find(plain.toString(), "");

        assertEquals(Optional.empty(), found.executable());
        assertEquals(
            "The spec-ledger path in Settings > Tools > spec-ledger is not executable: " + plain,
            found.problem()
        );
    }
}
