//! spec-ledger for Zed: starts `spec-ledger lsp` for Markdown, from the path in the `lsp` settings or the
//! PATH. Nothing is downloaded.

use zed_extension_api::{self as zed, LanguageServerId, Result, Worktree, settings::LspSettings};

/// The server's id in `extension.toml`, and its key under `lsp` in Zed's settings.
const SERVER_ID: &str = "spec-ledger";
const EXECUTABLE: &str = "spec-ledger";
const DEFAULT_ARGUMENTS: [&str; 1] = ["lsp"];

/// What the person configured under `lsp.spec-ledger.binary`, if anything.
#[derive(Debug, Default, PartialEq)]
pub struct Configured {
    pub path: Option<String>,
    pub arguments: Option<Vec<String>>,
}

/// The program and arguments that start the server.
#[derive(Debug, PartialEq)]
pub struct ServerCommand {
    pub program: String,
    pub arguments: Vec<String>,
}

/// Chooses the server: the configured path when set, else `on_path` (spec-ledger found on the PATH).
/// Configured arguments replace `lsp`. Errs with how to install it or set the path when neither exists.
pub fn server_command(
    configured: Configured,
    on_path: Option<String>,
) -> std::result::Result<ServerCommand, String> {
    let program = configured
        .path
        .filter(|path| !path.trim().is_empty())
        .or(on_path)
        .ok_or_else(|| {
            "spec-ledger was not found on the PATH. Install it with \
             `uv tool install --from <clone> 'spec-ledger[lsp]'`, or set \
             `lsp.spec-ledger.binary.path` in Zed's settings."
                .to_string()
        })?;
    let arguments = configured.arguments.unwrap_or_else(|| {
        DEFAULT_ARGUMENTS
            .iter()
            .map(|argument| argument.to_string())
            .collect()
    });
    Ok(ServerCommand { program, arguments })
}

struct SpecLedgerExtension;

impl zed::Extension for SpecLedgerExtension {
    fn new() -> Self {
        SpecLedgerExtension
    }

    fn language_server_command(
        &mut self,
        _id: &LanguageServerId,
        worktree: &Worktree,
    ) -> Result<zed::Command> {
        // Settings Zed cannot read count as none, so the PATH still works.
        let binary = LspSettings::for_worktree(SERVER_ID, worktree)
            .ok()
            .and_then(|settings| settings.binary);
        let configured = binary
            .map(|binary| Configured {
                path: binary.path,
                arguments: binary.arguments,
            })
            .unwrap_or_default();
        let command = server_command(configured, worktree.which(EXECUTABLE))?;
        // The shell's environment, so the server finds docker and git as it would in a terminal.
        Ok(zed::Command {
            command: command.program,
            args: command.arguments,
            env: worktree.shell_env(),
        })
    }
}

zed::register_extension!(SpecLedgerExtension);

#[cfg(test)]
mod tests {
    use super::*;

    const ON_PATH: &str = "/usr/local/bin/spec-ledger";
    const CONFIGURED: &str = "/opt/spec-ledger/spec-ledger";

    fn configured_path(path: &str) -> Configured {
        Configured {
            path: Some(path.to_string()),
            arguments: None,
        }
    }

    #[test]
    fn server_command_configured_path_is_used_over_the_path() {
        let command = server_command(configured_path(CONFIGURED), Some(ON_PATH.to_string()));

        assert_eq!(
            command,
            Ok(ServerCommand {
                program: CONFIGURED.to_string(),
                arguments: vec!["lsp".to_string()]
            })
        );
    }

    #[test]
    fn server_command_nothing_configured_uses_spec_ledger_on_the_path() {
        let command = server_command(Configured::default(), Some(ON_PATH.to_string()));

        assert_eq!(command.map(|found| found.program), Ok(ON_PATH.to_string()));
    }

    #[test]
    fn server_command_blank_configured_path_falls_back_to_the_path() {
        let command = server_command(configured_path("  "), Some(ON_PATH.to_string()));

        assert_eq!(command.map(|found| found.program), Ok(ON_PATH.to_string()));
    }

    #[test]
    fn server_command_configured_arguments_replace_lsp() {
        let arguments = vec!["lsp".to_string(), "--verbose".to_string()];
        let configured = Configured {
            path: None,
            arguments: Some(arguments.clone()),
        };

        let command = server_command(configured, Some(ON_PATH.to_string()));

        assert_eq!(command.map(|found| found.arguments), Ok(arguments));
    }

    #[test]
    fn server_command_nothing_configured_or_on_the_path_says_how_to_fix_it() {
        let command = server_command(Configured::default(), None);

        let message = command.unwrap_err();
        assert!(message.contains("not found on the PATH"), "{message}");
        assert!(message.contains("lsp.spec-ledger.binary.path"), "{message}");
    }
}
