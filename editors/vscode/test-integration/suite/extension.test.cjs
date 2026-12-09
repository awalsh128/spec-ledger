// The extension in a real VS Code with the real server, on the fixture project the runner opened.
const assert = require("node:assert/strict");
const { join } = require("node:path");

const vscode = require("vscode");

const WAIT_MS = 30_000;
const CLAUSE_LINE = 2; // "Gold members get 10% off.", from 0

function specUri() {
  const folder = vscode.workspace.workspaceFolders?.[0];
  assert.ok(folder, "the runner opens the fixture project");
  return vscode.Uri.file(join(folder.uri.fsPath, "pricing.md"));
}

/** Calls `ask` until it returns something truthy, or fails after WAIT_MS. */
async function eventually(what, ask) {
  const deadline = Date.now() + WAIT_MS;
  for (;;) {
    const found = await ask();
    if (found) {
      return found;
    }
    if (Date.now() > deadline) {
      assert.fail(`timed out waiting for ${what}`);
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
}

describe("spec-ledger in VS Code", () => {
  let document;

  before(async () => {
    document = await vscode.workspace.openTextDocument(specUri());
    await vscode.window.showTextDocument(document);
  });

  afterEach(async () => {
    // An edit left unsaved by a test is dropped, so the file on disk stays as the fixture wrote it.
    await vscode.window.showTextDocument(document);
    await vscode.commands.executeCommand("workbench.action.files.revert");
  });

  it("shows a status line above the clause naming its status and the code hash", async () => {
    const lens = await eventually("the clause's status line", async () => {
      const lenses = await vscode.commands.executeCommand("vscode.executeCodeLensProvider", document.uri);
      return lenses?.find((each) => each.command?.title.startsWith("c1 · "));
    });

    assert.equal(lens.range.start.line, CLAUSE_LINE);
    assert.match(lens.command.title, /^c1 · unchecked: not checked: no binding \(code [0-9a-f]{12}\)$/);
    assert.equal(lens.command.command, "spec-ledger.openReview");
    assert.deepEqual(lens.command.arguments, [{ spec: "pricing.md", clause: "c1" }]);
  });

  it("shows the clause's status on hover", async () => {
    const hovers = await eventually("a hover on the clause", async () => {
      const found = await vscode.commands.executeCommand(
        "vscode.executeHoverProvider",
        document.uri,
        new vscode.Position(CLAUSE_LINE, 0),
      );
      return found?.length ? found : undefined;
    });

    const text = hovers
      .flatMap((hover) => hover.contents.map((part) => part.value ?? String(part)))
      .join("\n");
    assert.match(text, /\*\*c1\*\*: unchecked/);
  });

  it("warns while typing that an edit to the clause will need re-accepting", async () => {
    const editor = await vscode.window.showTextDocument(document);
    const at = document.lineAt(CLAUSE_LINE).text.indexOf("10%");

    await editor.edit((edit) => edit.replace(new vscode.Range(CLAUSE_LINE, at, CLAUSE_LINE, at + 3), "15%"));

    const warning = await eventually("the re-accepting warning", () =>
      vscode.languages.getDiagnostics(document.uri).find((each) => each.message.includes("re-accept")),
    );
    assert.equal(warning.severity, vscode.DiagnosticSeverity.Warning);
    assert.equal(warning.range.start.line, CLAUSE_LINE);
    assert.match(warning.message, /^c1: this edit will need re-accepting/);
  });

  it("offers the commands that open the review page", async () => {
    const commands = await eventually("the server's review command", async () => {
      const all = await vscode.commands.getCommands(true);
      return all.includes("spec-ledger.openReview") ? all : undefined;
    });

    assert.ok(commands.includes("specLedger.openReviewPage"));
  });
});
