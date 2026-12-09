/**
 * Starts `spec-ledger lsp` for each workspace folder that holds a `spec-ledger.yaml`, and hands the editor
 * what it says. The server owns every status; this file only starts it and logs.
 */

import { ExtensionLogger } from "@awalsh128/winston-vscode";
import * as vscode from "vscode";
import { LanguageClient, type LanguageClientOptions, type ServerOptions } from "vscode-languageclient/node";

import { STATUSES_NOTIFICATION, parseSpecStatuses } from "./presentation.js";
import { findServer, isFound, machine, runCommand, serverVersion, type ServerNotFound } from "./server.js";
import { OPEN_REVIEW_PAGE, StatusView } from "./status-view.js";

const DISPLAY_NAME = "spec-ledger";
const CONFIG_FILE = "spec-ledger.yaml";
const CONFIG_SECTION = "specLedger";
const SERVER_PATH_SETTING = `${CONFIG_SECTION}.server.path`;
const INSTALL_URL = "https://github.com/awalsh128/spec-ledger/blob/main/docs/user-guide.md#-install";
// The server's command; vscode-languageclient registers it when the server starts.
const SERVER_OPEN_REVIEW = "spec-ledger.openReview";

/** What every server shares: the log and the view of its statuses. */
interface Shared {
  readonly log: ExtensionLogger;
  readonly view: StatusView;
}

const clients = new Map<string, LanguageClient>();
// The restart in progress; a new one waits for it, so two never start servers for the same folder.
let restarting: Promise<void> = Promise.resolve();

/** Starts a server for each folder with a configuration, and again when folders or the setting change. */
export async function activate(context: vscode.ExtensionContext): Promise<void> {
  const log = new ExtensionLogger({ name: DISPLAY_NAME, configSection: CONFIG_SECTION });
  const view = new StatusView(context);
  const shared: Shared = { log, view };
  const configWatcher = vscode.workspace.createFileSystemWatcher(`**/${CONFIG_FILE}`, false, true, false);
  context.subscriptions.push(
    log,
    view,
    vscode.commands.registerCommand("specLedger.restartServer", () => restartAll(shared)),
    configWatcher,
    // A configuration created or removed after the window opened starts or stops a server.
    configWatcher.onDidCreate(() => restartAll(shared)),
    configWatcher.onDidDelete(() => restartAll(shared)),
    vscode.commands.registerCommand(OPEN_REVIEW_PAGE, () => openReviewPage(log)),
    vscode.commands.registerCommand("specLedger.showOutput", () => {
      log.outputChannel.show();
    }),
    vscode.workspace.onDidChangeWorkspaceFolders(() => restartAll(shared)),
    vscode.workspace.onDidChangeConfiguration((event) => {
      if (event.affectsConfiguration(SERVER_PATH_SETTING)) {
        void restartAll(shared);
      }
    }),
  );
  await startAll(shared);
}

/** Stops every server. */
export async function deactivate(): Promise<void> {
  await restarting;
  await stopAll();
}

function restartAll(shared: Shared): Promise<void> {
  restarting = restarting.then(async () => {
    await stopAll(shared.log);
    shared.view.clear();
    await startAll(shared);
  });
  return restarting;
}

/**
 * Starts a server for the first folder with a configuration. Only one runs: each server registers the
 * same review command, which VS Code allows once per window. The others are named in a notice.
 */
async function startAll(shared: Shared): Promise<void> {
  const configured: vscode.WorkspaceFolder[] = [];
  for (const folder of vscode.workspace.workspaceFolders ?? []) {
    if (await hasConfig(folder)) {
      configured.push(folder);
    }
  }
  const [first, ...skipped] = configured;
  if (first === undefined) {
    return;
  }
  await startClient(first, shared);
  if (skipped.length > 0) {
    const names = skipped.map((folder) => folder.name).join(", ");
    shared.log.warn(`spec-ledger runs for ${first.name} only; skipped ${names}`);
    void vscode.window.showInformationMessage(
      `spec-ledger runs for one folder per window: ${first.name}. Not started for ${names}; open it in its own window.`,
    );
  }
}

async function openReviewPage(log: ExtensionLogger): Promise<void> {
  try {
    await vscode.commands.executeCommand(SERVER_OPEN_REVIEW, {});
  } catch (error) {
    log.error(`The review page could not be opened: ${String(error)}`);
    void vscode.window.showErrorMessage("spec-ledger: the review page could not be opened; see the output.");
  }
}

/** Stops every server; one that fails to stop is logged and does not keep the others running. */
async function stopAll(log?: ExtensionLogger): Promise<void> {
  const running = [...clients.values()];
  clients.clear();
  const stopped = await Promise.allSettled(running.map((client) => client.stop()));
  for (const result of stopped) {
    if (result.status === "rejected") {
      log?.warn(`A spec-ledger server did not stop cleanly: ${String(result.reason)}`);
    }
  }
}

async function hasConfig(folder: vscode.WorkspaceFolder): Promise<boolean> {
  try {
    await vscode.workspace.fs.stat(vscode.Uri.joinPath(folder.uri, CONFIG_FILE));
    return true;
  } catch {
    return false;
  }
}

async function startClient(folder: vscode.WorkspaceFolder, shared: Shared): Promise<void> {
  const { log, view } = shared;
  const configured = vscode.workspace.getConfiguration(CONFIG_SECTION, folder).get<string>("server.path", "");
  const found = findServer(configured, folder.uri.fsPath, machine());
  if (!isFound(found)) {
    log.warn(`No spec-ledger server for ${folder.name}: ${found.reason} (${found.detail})`);
    void tellNotFound(found);
    return;
  }

  const reported = await serverVersion(found.command, runCommand);
  if ("problem" in reported) {
    log.warn(`${found.command} did not report a version for ${folder.name}: ${reported.problem}`);
    void tellNoVersion(found.command, reported.problem);
    return;
  }

  log.info(
    `Starting ${found.command} ${found.args.join(" ")} (version ${reported.version}) for ${folder.name} (from the ${found.source})`,
  );
  const serverOptions: ServerOptions = {
    command: found.command,
    args: [...found.args],
    options: { cwd: folder.uri.fsPath },
  };
  const clientOptions: LanguageClientOptions = {
    documentSelector: [
      {
        scheme: "file",
        language: "markdown",
        pattern: { baseUri: folder.uri.toString(), pattern: "**/*.md" },
      },
    ],
    workspaceFolder: folder,
    outputChannel: log.outputChannel,
  };
  const client = new LanguageClient(
    `spec-ledger:${folder.name}`,
    "spec-ledger",
    serverOptions,
    clientOptions,
  );
  // Registered before the start, which opens the documents already open and so draws their first statuses.
  client.onNotification(STATUSES_NOTIFICATION, (params: unknown) => {
    const spec = parseSpecStatuses(params);
    if (spec === undefined) {
      log.warn(`Ignored a ${STATUSES_NOTIFICATION} notification of an unknown shape`);
      return;
    }
    view.update(spec);
  });
  clients.set(folder.uri.toString(), client);
  try {
    await client.start();
  } catch (error) {
    clients.delete(folder.uri.toString());
    log.error(`The spec-ledger server for ${folder.name} did not start: ${String(error)}`);
    await client.stop().catch(() => undefined);
  }
}

async function tellNotFound(found: ServerNotFound): Promise<void> {
  const message =
    found.reason === "setting-not-executable"
      ? `spec-ledger: ${SERVER_PATH_SETTING} is not a command that can be run: ${found.detail}`
      : "spec-ledger was not found on the PATH. Install it with the lsp extra, or set its path.";
  await offerFixes(message);
}

async function tellNoVersion(command: string, problem: string): Promise<void> {
  const message =
    `spec-ledger at ${command} did not report its version (${problem}). ` +
    "It may be missing, broken or too old for the editor: install it again with the lsp extra, or set its path.";
  await offerFixes(message);
}

async function offerFixes(message: string): Promise<void> {
  const choice = await vscode.window.showErrorMessage(message, "Set Path", "Install Steps");
  if (choice === "Set Path") {
    await vscode.commands.executeCommand("workbench.action.openSettings", SERVER_PATH_SETTING);
  } else if (choice === "Install Steps") {
    await vscode.env.openExternal(vscode.Uri.parse(INSTALL_URL));
  }
}
