import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  ActionsLogger,
  type AnnotationProperties,
  CheckRunTransport,
  type ChecksOctokit,
  type Core,
} from "@awalsh128/winston-github-actions";
import {
  type ActionInputs,
  ActionRunner,
  type CommandResult,
  type CommandRunner,
  errorMessage,
  type ReportUploader,
  type RunContext,
} from "../src/action.js";
import type { Report } from "../src/report.js";

const REPORT = readFileSync(new URL("fixtures/report.json", import.meta.url), "utf8");
const CONTEXT: RunContext = {
  workspace: "/work/repo",
  actionRoot: "/actions/spec-ledger",
  actionRepository: "owner/spec-ledger",
};
const INPUTS: ActionInputs = { workingDirectory: "project", strict: false, ref: "" };
const UV = "/tools/uv";
const BIN = "/home/runner/.local/bin";
const SPEC_LEDGER = `${BIN}/spec-ledger`;
const OK: CommandResult = { exitCode: 0, stdout: "", stderr: "" };

/** One logged workflow command, as the fake `@actions/core` saw it. */
interface CoreCall {
  readonly kind: "info" | "debug" | "notice" | "warning" | "error" | "startGroup" | "endGroup";
  readonly message: string;
  readonly properties?: AnnotationProperties;
}

/** Records what the logger sends to `@actions/core`. */
function fakeCore(): Core & { calls: CoreCall[] } {
  const calls: CoreCall[] = [];
  return {
    calls,
    info: (message) => calls.push({ kind: "info", message }),
    debug: (message) => calls.push({ kind: "debug", message }),
    notice: (message, properties) => calls.push({ kind: "notice", message: String(message), properties }),
    warning: (message, properties) => calls.push({ kind: "warning", message: String(message), properties }),
    error: (message, properties) => calls.push({ kind: "error", message: String(message), properties }),
    isDebug: () => false,
    startGroup: (name) => calls.push({ kind: "startGroup", message: name }),
    endGroup: () => calls.push({ kind: "endGroup", message: "" }),
    setSecret: () => undefined,
  };
}

/** Answers each command by its first arguments; records every call. */
class FakeCommands implements CommandRunner {
  readonly calls: { command: string; args: readonly string[]; cwd: string }[] = [];

  constructor(private readonly answers: Record<string, CommandResult>) {}

  run(command: string, args: readonly string[], options: { cwd: string }): Promise<CommandResult> {
    this.calls.push({ command, args, cwd: options.cwd });
    const key = [command === UV ? "uv" : "spec-ledger", ...args].join(" ");
    return Promise.resolve(this.answers[key] ?? OK);
  }
}

function commandsWith(answers: Record<string, CommandResult> = {}): FakeCommands {
  return new FakeCommands({
    "uv tool dir --bin": { ...OK, stdout: `${BIN}\n` },
    "spec-ledger report --fresh --json": { exitCode: 1, stdout: REPORT, stderr: "" },
    ...answers,
  });
}

const ARTIFACT_URL = "https://github.com/owner/repo/actions/runs/1/artifacts/2";

/** Records the files of each upload, or rejects them all with `failure`. */
class FakeUploader implements ReportUploader {
  readonly uploads: ReadonlyMap<string, string>[] = [];

  constructor(private readonly failure?: Error) {}

  upload(files: ReadonlyMap<string, string>): Promise<string> {
    if (this.failure) {
      return Promise.reject(this.failure);
    }
    this.uploads.push(files);
    return Promise.resolve(ARTIFACT_URL);
  }
}

/** A Checks API that records each request, or rejects them all with `failure`. */
function fakeOctokit(failure?: Error): ChecksOctokit & { annotations: number } {
  const octokit = {
    annotations: 0,
    rest: {
      checks: {
        create: (params: { output: { annotations: unknown[] } }) => {
          if (failure) {
            return Promise.reject(failure);
          }
          octokit.annotations += params.output.annotations.length;
          return Promise.resolve({ data: { id: 1 } });
        },
        update: () => Promise.resolve({}),
      },
    },
  };
  return octokit;
}

function reportWith(
  count: number,
  status: string,
  problems: Partial<Pick<Report, "removed" | "errors">> = {},
): string {
  const clauses = Array.from({ length: count }, (_, index) => ({
    spec: "pricing.md",
    clause: `c${String(index)}`,
    line: index + 1,
    status,
    reason: "recorded fail",
  }));
  return JSON.stringify({
    code_hash: null,
    counts: { [status]: count },
    clauses,
    removed: [],
    errors: [],
    ...problems,
  });
}

async function run(
  commands: FakeCommands,
  options: {
    inputs?: Partial<ActionInputs>;
    context?: Partial<RunContext>;
    octokit?: ChecksOctokit;
    uploader?: ReportUploader;
  } = {},
) {
  const core = fakeCore();
  const logger = new ActionsLogger({ core, env: {} });
  const { octokit } = options;
  const openCheckRun = octokit
    ? () => new CheckRunTransport({ octokit, target: { owner: "o", repo: "r", sha: "abc" } })
    : undefined;
  const runner = new ActionRunner(
    { ...CONTEXT, ...options.context },
    {
      logger,
      commands,
      setupUv: () => Promise.resolve(UV),
      openCheckRun,
      uploader: options.uploader ?? new FakeUploader(),
    },
  );
  const result = await runner.run({ ...INPUTS, ...options.inputs });
  return { result, calls: core.calls };
}

describe("ActionRunner.run", () => {
  it("annotates a failing clause as an error at its spec line, relative to the workspace", async () => {
    const { calls } = await run(commandsWith());

    expect(calls).toContainEqual({
      kind: "error",
      message: "c1: failing: recorded fail (e1) at 111111111111; search: not searched",
      properties: { file: "project/pricing.md", startLine: 3 },
    });
  });

  it("annotates a clause whose spec text changed as a warning", async () => {
    const { calls } = await run(commandsWith());

    expect(calls).toContainEqual(
      expect.objectContaining({ kind: "warning", properties: { file: "project/pricing.md", startLine: 7 } }),
    );
  });

  it("annotates a clause whose text is gone from the spec as a warning on the first line", async () => {
    const clause = {
      spec: "pricing.md",
      clause: "c1",
      line: null,
      status: "orphaned",
      reason: "not checked",
    };
    const stdout = JSON.stringify({
      code_hash: null,
      counts: { orphaned: 1 },
      clauses: [clause],
      removed: [],
      errors: [],
    });
    const commands = commandsWith({
      "spec-ledger report --fresh --json": { exitCode: 0, stdout, stderr: "" },
    });

    const { calls } = await run(commands);

    expect(calls).toContainEqual({
      kind: "warning",
      message: "c1: orphaned: not checked",
      properties: { file: "project/pricing.md", startLine: 1 },
    });
  });

  it("annotates neither verified nor unchecked clauses", async () => {
    const { calls } = await run(commandsWith());

    const annotated = calls.filter((call) => call.properties !== undefined);
    expect(annotated.map((call) => call.properties?.startLine)).toEqual([3, 7]);
  });

  it("opens one log group for each step", async () => {
    const { calls } = await run(commandsWith());

    const groups = calls.filter((call) => call.kind === "startGroup").map((call) => call.message);
    expect(groups).toEqual([
      "Set up uv",
      "Install spec-ledger",
      "spec-ledger check",
      "spec-ledger report",
      "Upload the report",
    ]);
  });

  it.each([
    { name: "relative", workingDirectory: "project" },
    { name: "absolute", workingDirectory: "/work/repo/project" },
  ])(
    "annotates the spec relative to the workspace for a $name working directory",
    async ({ workingDirectory }) => {
      const { calls } = await run(commandsWith(), { inputs: { workingDirectory } });

      const files = calls.filter((call) => call.kind === "error").map((call) => call.properties?.file);
      expect(files).toEqual(["project/pricing.md"]);
    },
  );

  it.each([
    { name: "one failing clause", report: undefined, failingClauses: 1 },
    { name: "no failing clause", report: reportWith(2, "unchecked"), failingClauses: 0 },
    { name: "eleven failing clauses", report: reportWith(11, "failing"), failingClauses: 11 },
  ])("outputs the failing clause count for $name", async ({ report, failingClauses }) => {
    const answers: Record<string, CommandResult> =
      report === undefined ? {} : { "spec-ledger report --fresh --json": { ...OK, stdout: report } };

    const { result } = await run(commandsWith(answers));

    expect(result.outputs.failingClauses).toBe(failingClauses);
  });

  it.each([
    { name: "passes", exitCode: 0, failure: undefined },
    { name: "fails", exitCode: 1, failure: "spec-ledger check exited with 1." },
  ])("fails the step only when check $name", async ({ exitCode, failure }) => {
    const commands = commandsWith({ "spec-ledger check .": { ...OK, exitCode } });

    const { result } = await run(commands);

    expect(result.failure).toBe(failure);
  });

  it.each([
    { strict: false, args: ["check", "."] },
    { strict: true, args: ["check", ".", "--strict"] },
  ])("runs check in the project folder with strict $strict", async ({ strict, args }) => {
    const commands = commandsWith();

    await run(commands, { inputs: { strict } });

    expect(commands.calls).toContainEqual({ command: SPEC_LEDGER, args, cwd: "/work/repo/project" });
  });

  it.each([
    { ref: "", source: "/actions/spec-ledger" },
    { ref: "v1", source: "git+https://github.com/owner/spec-ledger@v1" },
  ])("installs spec-ledger from $source when ref is '$ref'", async ({ ref, source }) => {
    const commands = commandsWith();

    await run(commands, { inputs: { ref } });

    expect(commands.calls[0]?.args).toEqual(["tool", "install", "--force", source]);
  });

  it("throws when a ref is given but the action's repository is unknown", async () => {
    const commands = commandsWith();

    const result = run(commands, { inputs: { ref: "v1" }, context: { actionRepository: "" } });

    await expect(result).rejects.toThrow('Cannot install spec-ledger from ref "v1"');
    expect(commands.calls).toEqual([]);
  });

  it("throws when spec-ledger cannot be installed", async () => {
    const commands = commandsWith({
      [`uv tool install --force ${CONTEXT.actionRoot}`]: { exitCode: 2, stdout: "", stderr: "no pyproject" },
    });

    await expect(run(commands)).rejects.toThrow("exited with 2: no pyproject");
  });

  it("throws with the report's error when it prints no JSON", async () => {
    const commands = commandsWith({
      "spec-ledger report --fresh --json": { exitCode: 1, stdout: "", stderr: "no spec-ledger.yaml" },
    });

    await expect(run(commands)).rejects.toThrow("report exited with 1: no spec-ledger.yaml");
  });

  it.each([
    { name: "with a failing clause", status: "failing" },
    { name: "without a failing clause", status: "unchecked" },
  ])("annotates and summarizes the errors and removed clauses $name", async ({ status }) => {
    const stdout = reportWith(1, status, {
      removed: ["c9: recorded fail (e1), awaiting your confirmation"],
      errors: ["a.ledger.yaml: bad"],
    });
    const commands = commandsWith({
      "spec-ledger report --fresh --json": { exitCode: 1, stdout, stderr: "" },
    });

    const { result, calls } = await run(commands);

    const problems = [
      "removed clause c9: recorded fail (e1), awaiting your confirmation",
      "error: a.ledger.yaml: bad",
    ];
    for (const message of problems) {
      expect(calls).toContainEqual({ kind: "error", message, properties: undefined });
      expect(result.summary).toContain(`- ${message}`);
    }
  });

  it("says the report failed when the report names no reason", async () => {
    const commands = commandsWith({
      "spec-ledger report --fresh --json": { exitCode: 1, stdout: reportWith(1, "unchecked"), stderr: "" },
    });

    const { calls } = await run(commands);

    expect(calls).toContainEqual(
      expect.objectContaining({
        kind: "error",
        message: "spec-ledger report exited with 1 without a failing clause.",
      }),
    );
  });

  it.each([
    { count: 9, reported: 0 },
    { count: 10, reported: 0 },
    { count: 11, reported: 11 },
  ])("reports $count annotations as a check run with $reported", async ({ count, reported }) => {
    const octokit = fakeOctokit();
    const commands = commandsWith({
      "spec-ledger report --fresh --json": { exitCode: 1, stdout: reportWith(count, "failing"), stderr: "" },
    });

    await run(commands, { octokit });

    expect(octokit.annotations).toBe(reported);
  });

  it("opens no check run for 8 errors and 5 warnings, which a step shows in full", async () => {
    const octokit = fakeOctokit();
    const clauses = Array.from({ length: 13 }, (_, index) => ({
      spec: "pricing.md",
      clause: `c${String(index)}`,
      line: index + 1,
      status: index < 8 ? "failing" : "source_changed",
      reason: "recorded fail",
    }));
    const stdout = JSON.stringify({
      code_hash: null,
      counts: { failing: 8, source_changed: 5 },
      clauses,
      removed: [],
      errors: [],
    });
    const commands = commandsWith({
      "spec-ledger report --fresh --json": { exitCode: 1, stdout, stderr: "" },
    });

    await run(commands, { octokit });

    expect(octokit.annotations).toBe(0);
  });

  it("warns and carries on when the check run cannot be created", async () => {
    const commands = commandsWith({
      "spec-ledger report --fresh --json": { exitCode: 1, stdout: reportWith(11, "failing"), stderr: "" },
    });

    const { calls } = await run(commands, { octokit: fakeOctokit(new Error("Resource not accessible")) });

    expect(calls).toContainEqual(
      expect.objectContaining({
        kind: "warning",
        message: "Could not report the annotations as a check run: Resource not accessible",
      }),
    );
  });

  it("logs every annotation as a workflow command when there is no token for a check run", async () => {
    const commands = commandsWith({
      "spec-ledger report --fresh --json": { exitCode: 1, stdout: reportWith(11, "failing"), stderr: "" },
    });

    const { calls } = await run(commands);

    expect(calls.filter((call) => call.kind === "error" && call.properties !== undefined)).toHaveLength(11);
  });
});

describe("ActionRunner.run, the report artifact", () => {
  it.each([
    { name: "passes", exitCode: 0 },
    { name: "fails", exitCode: 1 },
  ])("uploads the report as printed and as Markdown when check $name", async ({ exitCode }) => {
    const uploader = new FakeUploader();
    const commands = commandsWith({ "spec-ledger check .": { ...OK, exitCode } });

    const { result } = await run(commands, { uploader });

    const [files] = uploader.uploads;
    expect(uploader.uploads).toHaveLength(1);
    expect([...(files?.keys() ?? [])]).toEqual(["report.json", "report.md"]);
    expect(files?.get("report.json")).toBe(REPORT);
    expect(files?.get("report.md")).toContain("| pricing.md | 3 | c1 | failing |");
    expect(result.outputs.reportArtifactUrl).toBe(ARTIFACT_URL);
  });

  it("links the artifact from one notice that counts the failing clauses", async () => {
    const { calls } = await run(commandsWith());

    const notices = calls.filter((call) => call.kind === "notice");
    expect(notices).toEqual([
      {
        kind: "notice",
        message: `spec-ledger report: 1 failing of 4 clauses. Full report: ${ARTIFACT_URL}`,
        properties: undefined,
      },
    ]);
  });

  it("links the artifact from the job summary", async () => {
    const { result } = await run(commandsWith());

    expect(result.summary).toContain(`\n\n[Download the full report](${ARTIFACT_URL})\n`);
  });

  it.each([
    { name: "passes", exitCode: 0, failure: undefined },
    { name: "fails", exitCode: 1, failure: "spec-ledger check exited with 1." },
  ])("only warns when the upload fails and check $name", async ({ exitCode, failure }) => {
    const uploader = new FakeUploader(new Error("storage is full"));
    const commands = commandsWith({ "spec-ledger check .": { ...OK, exitCode } });

    const { result, calls } = await run(commands, { uploader });

    expect(calls).toContainEqual({
      kind: "warning",
      message: "Could not upload the report as an artifact; the job summary still has it: storage is full",
      properties: undefined,
    });
    expect(calls.filter((call) => call.kind === "notice")).toEqual([]);
    expect(result.failure).toBe(failure);
    expect(result.outputs).toEqual({ failingClauses: 1, reportArtifactUrl: "" });
    expect(result.summary).not.toContain("Download the full report");
  });
});

describe("errorMessage", () => {
  it.each([
    { name: "an Error", thrown: new Error("broke"), message: "broke" },
    { name: "a string", thrown: "broke", message: "broke" },
    { name: "a number", thrown: 3, message: "3" },
  ])("returns the message of $name", ({ thrown, message }) => {
    expect(errorMessage(thrown)).toBe(message);
  });
});
