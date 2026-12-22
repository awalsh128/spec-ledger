package io.github.awalsh128.specledger;

import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.components.PersistentStateComponent;
import com.intellij.openapi.components.Service;
import com.intellij.openapi.components.State;
import com.intellij.openapi.components.Storage;
import org.jetbrains.annotations.NotNull;

/** The plugin's one setting, kept for the whole IDE: the path to the spec-ledger executable. */
@Service(Service.Level.APP)
@State(name = "SpecLedgerSettings", storages = @Storage("spec-ledger.xml"))
public final class SpecLedgerSettings implements PersistentStateComponent<SpecLedgerSettings.Values> {

    /** The stored values. A blank server path means: look on the PATH. */
    public static final class Values {

        public String serverPath = "";
    }

    private Values values = new Values();

    public static SpecLedgerSettings getInstance() {
        return ApplicationManager.getApplication().getService(SpecLedgerSettings.class);
    }

    public String serverPath() {
        return values.serverPath;
    }

    public void setServerPath(String serverPath) {
        values.serverPath = serverPath == null ? "" : serverPath.strip();
    }

    @Override
    public @NotNull Values getState() {
        return values;
    }

    @Override
    public void loadState(@NotNull Values state) {
        values = state;
    }
}
