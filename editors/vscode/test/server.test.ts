import { posix, win32 } from "node:path";

import { describe, expect, it } from "vitest";

import { findServer, isFound, type Machine } from "../src/server.js";

const ROOT = "/work/project";
const BIN = "/usr/local/bin";

function fakeMachine(executables: readonly string[], overrides: Partial<Machine> = {}): Machine {
  const present = new Set(executables);
  return {
    path: `/usr/bin:${BIN}`,
    pathExtensions: undefined,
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

  it("tries the PATHEXT suffixes on Windows", () => {
    const host = fakeMachine([win32.join("C:\\tools", "spec-ledger.CMD")], {
      path: "C:\\tools",
      platform: "win32",
      pathExtensions: ".EXE;.CMD",
    });

    const found = findServer("", ROOT, host);

    expect(isFound(found) && found.command).toBe(win32.join("C:\\tools", "spec-ledger.CMD"));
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
