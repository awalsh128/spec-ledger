package io.github.awalsh128.specledger;

import com.intellij.openapi.fileChooser.FileChooser;
import com.intellij.openapi.fileChooser.FileChooserDescriptorFactory;
import com.intellij.openapi.options.Configurable;
import com.intellij.openapi.project.ProjectManager;
import com.intellij.openapi.ui.TextFieldWithBrowseButton;
import com.intellij.util.ui.FormBuilder;
import com.redhat.devtools.lsp4ij.LanguageServerManager;
import javax.swing.JComponent;
import javax.swing.JPanel;
import org.jetbrains.annotations.Nls;

/** Settings > Tools > spec-ledger: the server path. Applying it restarts the server in every open project. */
public final class SpecLedgerConfigurable implements Configurable {

    private TextFieldWithBrowseButton serverPath;

    @Override
    public @Nls String getDisplayName() {
        return "spec-ledger";
    }

    @Override
    public JComponent createComponent() {
        serverPath = new TextFieldWithBrowseButton();
        var executable = FileChooserDescriptorFactory.createSingleFileNoJarsDescriptor().withTitle(
            "spec-ledger Executable"
        );
        serverPath.addActionListener(event ->
            FileChooser.chooseFile(executable, null, null, chosen -> serverPath.setText(chosen.getPath()))
        );
        return FormBuilder.createFormBuilder()
            .addLabeledComponent("Server path (blank: spec-ledger on the PATH):", serverPath)
            .addComponentFillVertically(new JPanel(), 0)
            .getPanel();
    }

    @Override
    public boolean isModified() {
        return !serverPath.getText().strip().equals(SpecLedgerSettings.getInstance().serverPath());
    }

    @Override
    public void apply() {
        SpecLedgerSettings.getInstance().setServerPath(serverPath.getText());
        for (var project : ProjectManager.getInstance().getOpenProjects()) {
            var servers = LanguageServerManager.getInstance(project);
            servers.stop(SpecLedgerServerFactory.SERVER_ID);
            servers.start(SpecLedgerServerFactory.SERVER_ID);
        }
    }

    @Override
    public void reset() {
        serverPath.setText(SpecLedgerSettings.getInstance().serverPath());
    }

    @Override
    public void disposeUIResources() {
        serverPath = null;
    }
}
