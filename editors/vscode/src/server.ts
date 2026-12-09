/** Finds the `spec-ledger` command that serves the language server. Free of the VS Code API, so it is tested alone. */

import { execFile } from "node:child_process";
import { accessSync, constants, statSync } from "node:fs";
import { posix, win32 } from "node:path";

/** The command name looked up on the `PATH`. */
export const COMMAND_NAME = "spec-ledger";

/** The arguments that start the language server over stdin and stdout. */
export const SERVER_ARGS: readonly string[] = ["lsp"];

/** Where the command came from, so the log and a failure message can say which choice was used. */
export type ServerSource = "setting" | "path";

/** A command that starts the language server. */
export interface ServerCommand {
  readonly command: string;
  readonly args: readonly string[];
  readonly source: ServerSource;
}

/** Why no command was found. A bad setting is reported as such rather than falling back to the `PATH`. */
export interface ServerNotFound {
  readonly reason: "setting-not-executable" | "not-on-path";
  readonly detail: string;
}

/** What the lookup reads from the machine; the real one is `machine()`. */
export interface Machine {
  readonly path: string | undefined;
  readonly pathExtensions: string | undefined; // Windows `PATHEXT`
  readonly platform: NodeJS.Platform;
  isExecutable(file: string): boolean;
}

/**
 * Returns the command to start the server: the `specLedger.server.path` setting when it is set, else
 * `spec-ledger` on the `PATH`. A relative setting resolves against `workspaceRoot`.
 */
export function findServer(
  configuredPath: string,
  workspaceRoot: string,
  host: Machine,
): ServerCommand | ServerNotFound {
  const paths = host.platform === "win32" ? win32 : posix;
  const configured = configuredPath.trim();
  if (configured) {
    const file = paths.isAbsolute(configured) ? configured : paths.resolve(workspaceRoot, configured);
    if (!host.isExecutable(file)) {
      return { reason: "setting-not-executable", detail: file };
    }
    return { command: file, args: SERVER_ARGS, source: "setting" };
  }

  const found = onPath(COMMAND_NAME, host);
  if (found === undefined) {
    return { reason: "not-on-path", detail: COMMAND_NAME };
  }
  return { command: found, args: SERVER_ARGS, source: "path" };
}

/** Returns whether the lookup found a command. */
export function isFound(result: ServerCommand | ServerNotFound): result is ServerCommand {
  return "command" in result;
}

/** How long `spec-ledger --version` may take before the server is called broken. */
export const VERSION_TIMEOUT_MS = 10_000;

// What `spec-ledger --version` prints: a PEP 440 version, such as 1.3.0, 1.3.0rc1 or 1.3.0+local.
const VERSION = /^\d+\.\d+\.\d+[0-9A-Za-z.+-]*$/;

/** What running a command gave back; `failure` says why it could not run or finish. */
export interface CommandOutput {
  readonly stdout: string;
  readonly failure: string | undefined;
}

/** Runs a command and collects its output; the real one is `runCommand`. */
export type RunCommand = (command: string, args: readonly string[]) => Promise<CommandOutput>;

/** The server's version, or why it did not report one. */
export type ServerVersion = { readonly version: string } | { readonly problem: string };

/**
 * Asks the command for its version with `--version`. A command that cannot run, fails, or prints anything
 * but a version is a problem: it is missing, broken, or too old to serve the editor.
 */
export async function serverVersion(command: string, run: RunCommand): Promise<ServerVersion> {
  const output = await run(command, ["--version"]);
  if (output.failure !== undefined) {
    return { problem: output.failure };
  }
  const printed = output.stdout.trim();
  if (!VERSION.test(printed)) {
    return { problem: `it printed ${JSON.stringify(printed.slice(0, 80))} instead of a version` };
  }
  return { version: printed };
}

/** Runs a command without a shell, with `VERSION_TIMEOUT_MS` to finish. */
export function runCommand(command: string, args: readonly string[]): Promise<CommandOutput> {
  return new Promise((resolve) => {
    execFile(
      command,
      [...args],
      { timeout: VERSION_TIMEOUT_MS, windowsHide: true },
      (error, stdout, stderr) => {
        const lastLine = stderr.trim().split("\n").at(-1) ?? "";
        const failure = error
          ? [error.message.split("\n")[0], lastLine].filter(Boolean).join(": ")
          : undefined;
        resolve({ stdout, failure });
      },
    );
  });
}

/** Returns the lookup's view of this machine. */
export function machine(): Machine {
  return {
    path: process.env["PATH"],
    pathExtensions: process.env["PATHEXT"],
    platform: process.platform,
    isExecutable,
  };
}

function onPath(name: string, host: Machine): string | undefined {
  const paths = host.platform === "win32" ? win32 : posix;
  const directories = (host.path ?? "").split(paths.delimiter).filter((directory) => directory !== "");
  // Windows finds `spec-ledger.exe` or `.cmd` from the bare name; other systems use the name as is.
  const suffixes =
    host.platform === "win32" ? ["", ...(host.pathExtensions ?? ".EXE;.CMD;.BAT").split(";")] : [""];
  for (const directory of directories) {
    for (const suffix of suffixes) {
      const candidate = paths.join(directory, name + suffix);
      if (host.isExecutable(candidate)) {
        return candidate;
      }
    }
  }
  return undefined;
}

function isExecutable(file: string): boolean {
  try {
    if (!statSync(file).isFile()) {
      return false;
    }
    accessSync(file, constants.X_OK);
    return true;
  } catch {
    return false;
  }
}
