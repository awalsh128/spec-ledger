// Runs the integration suite in a real VS Code: a copy of the fixture project as the workspace, the
// extension under development, and the spec-ledger server named by SPEC_LEDGER_SERVER.
import { cpSync, existsSync, mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { runTests } from "@vscode/test-electron";

const here = dirname(fileURLToPath(import.meta.url));
const extensionDevelopmentPath = resolve(here, "..");
const server = process.env.SPEC_LEDGER_SERVER ?? resolve(here, "../../../.venv/bin/spec-ledger");
// The lowest version the manifest allows, and the current one.
const versions = (process.env.VSCODE_VERSIONS ?? "1.91.0,stable").split(",");

// Without a server every test would wait out its timeout instead.
if (!existsSync(server)) {
  console.error(`No spec-ledger server at ${server}: run uv sync --all-extras, or set SPEC_LEDGER_SERVER.`);
  process.exit(1);
}

const workspace = mkdtempSync(join(tmpdir(), "spec-ledger-vscode-it-"));
try {
  cpSync(resolve(here, "../../../tests/fixtures/editor_project"), workspace, { recursive: true });
  mkdirSync(join(workspace, ".vscode"));
  writeFileSync(
    join(workspace, ".vscode", "settings.json"),
    JSON.stringify({ "specLedger.server.path": server }),
  );
  for (const version of versions) {
    console.log(`Running the integration suite in VS Code ${version}`);
    await runTests({
      version,
      extensionDevelopmentPath,
      extensionTestsPath: join(here, "suite", "index.cjs"),
      launchArgs: [workspace, "--disable-extensions", "--disable-workspace-trust"],
    });
  }
} finally {
  rmSync(workspace, { recursive: true, force: true });
}
