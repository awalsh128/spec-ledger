import { chmodSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { machine } from "../src/server.js";

describe("machine().isExecutable", () => {
  let directory: string;

  beforeEach(() => {
    directory = mkdtempSync(join(tmpdir(), "spec-ledger-vscode-"));
  });

  afterEach(() => {
    rmSync(directory, { recursive: true, force: true });
  });

  it.each([
    ["an executable file", 0o755, true],
    ["a file without the execute bit", 0o644, false],
  ])("returns %s as %s", (_case, mode, expected) => {
    const file = join(directory, "spec-ledger");
    writeFileSync(file, "#!/bin/sh\n");
    chmodSync(file, mode);

    const executable = machine().isExecutable(file);

    expect(executable).toBe(expected);
  });

  it("returns false for a directory", () => {
    const folder = join(directory, "spec-ledger");
    mkdirSync(folder);

    const executable = machine().isExecutable(folder);

    expect(executable).toBe(false);
  });

  it("returns false for a missing file", () => {
    const executable = machine().isExecutable(join(directory, "missing"));

    expect(executable).toBe(false);
  });
});
