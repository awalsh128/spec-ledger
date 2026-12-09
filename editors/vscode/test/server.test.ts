import { posix, win32 } from "node:path";

import { describe, expect, it } from "vitest";

import { findServer, isFound, runCommand, serverVersion, type Machine } from "../src/server.js";

const ROOT = "/work/project";
const BIN = "/usr/local/bin";

function fakeMachine(executables: readonly string[], overrides: Partial<Machine> = {}): Machine {
  const present = new Set(executables);
  return {
    path: `/usr/bin:${BIN}`,
    platform: "linux",
    isExecutable: (file) => present.has(file),
    ...overrides,
  };
}

describe("findServer", () => {
  it("uses the setting when it names an executable", () => {
    const host = fakeMachine(["/opt/spec-ledger/bin/spec-ledger", posix.join(BIN, "spec-ledger")]);

    const found = findServer("/opt/spec-ledger/bin/spec-ledger", ROOT, host);

    expect(found).toEqual({ command: "/opt/spec-ledger/bin/spec-ledger", args: ["lsp"], source: "setting" });
  });

  it("resolves a relative setting against the workspace folder", () => {
    const host = fakeMachine([posix.join(ROOT, ".venv/bin/spec-ledger")]);

    const found = findServer(".venv/bin/spec-ledger", ROOT, host);

    expect(found).toMatchObject({ command: posix.join(ROOT, ".venv/bin/spec-ledger"), source: "setting" });
  });

  it("reports a setting that is not executable instead of falling back to the PATH", () => {
    const host = fakeMachine([posix.join(BIN, "spec-ledger")]);

    const found = findServer("/missing/spec-ledger", ROOT, host);

    expect(found).toEqual({ reason: "setting-not-executable", detail: "/missing/spec-ledger" });
  });

  it("finds spec-ledger on the PATH when the setting is blank", () => {
    const host = fakeMachine([posix.join(BIN, "spec-ledger")]);

    const found = findServer("  ", ROOT, host);

    expect(found).toEqual({ command: posix.join(BIN, "spec-ledger"), args: ["lsp"], source: "path" });
  });

  it("takes the first PATH directory that has it", () => {
    const host = fakeMachine(["/usr/bin/spec-ledger", posix.join(BIN, "spec-ledger")]);

    const found = findServer("", ROOT, host);

    expect(isFound(found) && found.command).toBe("/usr/bin/spec-ledger");
  });

  it("finds spec-ledger.exe on Windows", () => {
    const host = fakeMachine([win32.join("C:\\tools", "spec-ledger.exe")], {
      path: "C:\\tools",
      platform: "win32",
    });

    const found = findServer("", ROOT, host);

    expect(isFound(found) && found.command).toBe(win32.join("C:\\tools", "spec-ledger.exe"));
  });

  it("skips a spec-ledger.cmd on Windows, which Node cannot run without a shell", () => {
    const host = fakeMachine([win32.join("C:\\tools", "spec-ledger.cmd")], {
      path: "C:\\tools",
      platform: "win32",
    });

    const found = findServer("", ROOT, host);

    expect(isFound(found)).toBe(false);
  });

  it.each([
    ["an empty PATH", ""],
    ["no PATH", undefined],
  ])("reports not found with %s", (_case, path) => {
    const host = fakeMachine([], { path });

    const found = findServer("", ROOT, host);

    expect(found).toEqual({ reason: "not-on-path", detail: "spec-ledger" });
  });
});

describe("serverVersion", () => {
  const COMMAND = "/usr/local/bin/spec-ledger";

  function ran(stdout: string, failure?: string) {
    const calls: (readonly string[])[] = [];
    const run = (command: string, args: readonly string[]) => {
      calls.push([command, ...args]);
      return Promise.resolve({ stdout, failure });
    };
    return { run, calls };
  }

  it("returns the version the command prints", async () => {
    const { run, calls } = ran("0.4.0\n");

    const reported = await serverVersion(COMMAND, run);

    expect(reported).toEqual({ version: "0.4.0" });
    expect(calls).toEqual([[COMMAND, "--version"]]);
  });

  it("accepts a pre-release version", async () => {
    const { run } = ran("1.3.0rc1\n");

    const reported = await serverVersion(COMMAND, run);

    expect(reported).toEqual({ version: "1.3.0rc1" });
  });

  it("accepts a version with a local label", async () => {
    const { run } = ran("1.3.0+local\n");

    const reported = await serverVersion(COMMAND, run);

    expect(reported).toEqual({ version: "1.3.0+local" });
  });

  it("rejects a version with two numbers", async () => {
    const { run } = ran("1.3\n");

    const reported = await serverVersion(COMMAND, run);

    expect(reported).toEqual({ problem: 'it printed "1.3" instead of a version' });
  });

  it("reports a command that could not run", async () => {
    const { run } = ran("", "spawn /usr/local/bin/spec-ledger ENOENT");

    const reported = await serverVersion(COMMAND, run);

    expect(reported).toEqual({ problem: "spawn /usr/local/bin/spec-ledger ENOENT" });
  });

  it("reports output that is not a version, as from a release without --version", async () => {
    const { run } = ran("usage: spec-ledger [-h] {read,check}\n");

    const reported = await serverVersion(COMMAND, run);

    expect(reported).toEqual({
      problem: 'it printed "usage: spec-ledger [-h] {read,check}" instead of a version',
    });
  });
});

describe("runCommand", () => {
  it("collects what a command prints", async () => {
    const output = await runCommand(process.execPath, ["-e", "process.stdout.write('1.2.3')"]);

    expect(output).toEqual({ stdout: "1.2.3", failure: undefined });
  });

  it("reports a command that exits with an error, with its last error line", async () => {
    const output = await runCommand(process.execPath, [
      "-e",
      "console.error('first\\nlast'); process.exit(2)",
    ]);

    expect(output.failure).toMatch(/: last$/);
  });

  it("reports a command that does not exist", async () => {
    const output = await runCommand("/nonexistent/spec-ledger", ["--version"]);

    expect(output.failure).toMatch(/ENOENT/);
  });
});
