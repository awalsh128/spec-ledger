package io.github.awalsh128.specledger;

import com.intellij.execution.configurations.GeneralCommandLine;
import com.intellij.openapi.project.Project;
import com.intellij.util.EnvironmentUtil;
import com.redhat.devtools.lsp4ij.LanguageServerFactory;
import com.redhat.devtools.lsp4ij.client.LanguageClientImpl;
import com.redhat.devtools.lsp4ij.server.CannotStartProcessException;
import com.redhat.devtools.lsp4ij.server.OSProcessStreamConnectionProvider;
import com.redhat.devtools.lsp4ij.server.StreamConnectionProvider;
import org.eclipse.lsp4j.jsonrpc.services.JsonNotification;
import org.jetbrains.annotations.NotNull;

/** Starts {@code spec-ledger lsp} for LSP4IJ, from the path in Settings or the PATH. */
public final class SpecLedgerServerFactory implements LanguageServerFactory {

    /** The server's id in plugin.xml. */
    public static final String SERVER_ID = "spec-ledger";

    @Override
    public @NotNull StreamConnectionProvider createConnectionProvider(@NotNull Project project) {
        return new Connection(project);
    }

    @Override
    public @NotNull LanguageClientImpl createLanguageClient(@NotNull Project project) {
        return new Client(project);
    }

    /** The server process, started in the project's folder so it reports on that project. */
    private static final class Connection extends OSProcessStreamConnectionProvider {

        Connection(Project project) {
            // The IDE's environment holds the login shell's PATH on macOS, unlike the process's own.
            var found = ServerLocation.find(
                SpecLedgerSettings.getInstance().serverPath(),
                EnvironmentUtil.getValue("PATH")
            );
            var executable = found
                .executable()
                .orElseThrow(() -> new CannotStartProcessException(found.problem()));
            var commandLine = new GeneralCommandLine(executable.toString(), "lsp").withParentEnvironmentType(
                GeneralCommandLine.ParentEnvironmentType.CONSOLE
            );
            if (project.getBasePath() != null) {
                commandLine.withWorkDirectory(project.getBasePath());
            }
            setCommandLine(commandLine);
        }
    }

    /** LSP4IJ's client, also accepting the statuses the VS Code client draws, which this plugin does not use. */
    public static final class Client extends LanguageClientImpl {

        Client(Project project) {
            super(project);
        }

        @JsonNotification("specLedger/statuses")
        public void statuses(Object params) {
            // Code lenses and diagnostics show the same statuses here.
        }
    }
}
