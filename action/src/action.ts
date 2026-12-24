/** The action's core: install spec-ledger, run `check` and `report`, and turn the report into annotations. */

import { posix, relative, resolve, sep } from "node:path";
import type { ActionsLogger, CheckRunTransport } from "@awalsh128/winston-github-actions";
import { FAILING, type ClauseEntry, ORPHANED, parseReport, type Report, SOURCE_CHANGED } from "./report.js";
import { summarize } from "./summary.js";

/** Workflow commands show at most this many error annotations, and as many warnings, per step. */
export const WORKFLOW_ANNOTATION_LIMIT = 10;

/** Validated inputs of the action. Field names are camelCase versions of the `action.yml` inputs. */
export interface ActionInputs {
  /** The project folder, holding `spec-ledger.yaml`, relative to the workspace or absolute. */
  readonly workingDirectory: string;
  /** Passes `--strict` to `spec-ledger check`. */
  readonly strict: boolean;
  /** A git ref of the action's repository to install spec-ledger from; empty installs the action's own copy. */
  readonly ref: string;
}

/** Where the run happens, read from the runner's environment by the entrypoint. */
export interface RunContext {
  /** `GITHUB_WORKSPACE`: annotation paths are relative to it. */
  readonly workspace: string;
  /** The root of the repository the action runs from, which holds spec-ledger's `pyproject.toml`. */
  readonly actionRoot: string;
  /** `owner/repo` of the action, for installing from `ref`. */
  readonly actionRepository: string;
}

/** What one command printed and how it exited. */
export interface CommandResult {
  readonly exitCode: number;
  readonly stdout: string;
  readonly stderr: string;
}

/** Runs a command to the end and never throws on a non-zero exit. */
export interface CommandRunner {
  /** `silent` keeps the command's output out of the workflow log. */
  run(
    command: string,
    args: readonly string[],
    options: { cwd: string; silent?: boolean },
  ): Promise<CommandResult>;
}

/** Keeps the report's files as an artifact of the workflow run. */
export interface ReportUploader {
  /**
   * Uploads the files as one artifact and returns the URL it is downloaded from.
   *
   * @param files - The text of each file, by file name.
   * @throws Error when the artifact cannot be uploaded.
   */
  upload(files: ReadonlyMap<string, string>): Promise<string>;
}

/** What the action depends on, passed in so tests can stand in for the runner and the network. */
export interface ActionDependencies {
  readonly logger: ActionsLogger;
  readonly commands: CommandRunner;
  /** Returns the path of a uv executable, installing uv when needed. */
  readonly setupUv: () => Promise<string>;
  /** Returns a transport that reports annotations as a check run; undefined when there is no token. */
  readonly openCheckRun: (() => CheckRunTransport) | undefined;
  readonly uploader: ReportUploader;
}

/** Outputs of the action. Field names are camelCase versions of the `action.yml` outputs. */
export interface ActionOutputs {
  /** The number of clauses whose status is `failing` in the fresh report. */
  readonly failingClauses: number;
  /** Where the report's artifact is downloaded from; empty when it was not uploaded. */
  readonly reportArtifactUrl: string;
}

/** What the run found. The entrypoint writes the summary and fails the step when `failure` is set. */
export interface ActionResult {
  /** The job summary, as Markdown. */
  readonly summary: string;
  /** Why the step fails; undefined when `check` passed. */
  readonly failure: string | undefined;
  readonly outputs: ActionOutputs;
}

/** The annotation each status gets; other statuses get none. */
const ANNOTATION_LEVELS: ReadonlyMap<string, Annotation["level"]> = new Map([
  [FAILING, "error"],
  [SOURCE_CHANGED, "warn"],
  [ORPHANED, "warn"],
]);

/** A located annotation, before it is logged. */
interface Annotation {
  readonly level: "error" | "warn";
  readonly path: string;
  readonly line: number;
  readonly message: string;
}

/** Runs spec-ledger on one project. It never reads `process.env` or `@actions/core`. */
export class ActionRunner {
  constructor(
    private readonly context: RunContext,
    private readonly dependencies: ActionDependencies,
  ) {}

  /**
   * Installs spec-ledger, runs `check` and then `report --fresh --json`, annotates the spec lines of failing and
   * changed or orphaned clauses, builds the job summary, and uploads the report as an artifact that a notice and
   * the summary link to.
   *
   * @throws Error when spec-ledger cannot be installed or its report cannot be read.
   */
  async run(inputs: ActionInputs): Promise<ActionResult> {
    const project = resolve(this.context.workspace, inputs.workingDirectory);
    const uv = await this.inGroup("Set up uv", () => this.dependencies.setupUv());
    const specLedger = await this.inGroup("Install spec-ledger", () => this.install(uv, inputs.ref));

    const checkArgs = inputs.strict ? ["check", ".", "--strict"] : ["check", "."];
    const check = await this.inGroup("spec-ledger check", () =>
      this.dependencies.commands.run(specLedger, checkArgs, { cwd: project }),
    );
    const { report, json, problems } = await this.inGroup("spec-ledger report", () =>
      this.readReport(specLedger, project),
    );

    await this.annotate(this.annotations(report, project));
    for (const problem of problems) {
      this.dependencies.logger.error(problem);
    }
    const failure =
      check.exitCode === 0 ? undefined : `spec-ledger check exited with ${String(check.exitCode)}.`;
    const failingClauses = report.clauses.filter((clause) => clause.status === FAILING).length;
    const summary = summarize(report, problems);
    const files = new Map([
      ["report.json", json],
      ["report.md", summary],
    ]);
    const reportArtifactUrl = await this.inGroup("Upload the report", () => this.upload(files));
    const outputs = { failingClauses, reportArtifactUrl };
    if (reportArtifactUrl === "") {
      return { summary, failure, outputs };
    }
    const count = `${String(failingClauses)} failing of ${String(report.clauses.length)} clauses`;
    this.dependencies.logger.info(`spec-ledger report: ${count}. Full report: ${reportArtifactUrl}`, {
      notice: true,
    });
    // GitHub does not document whether an annotation's URL is a link; one in the summary always is.
    const link = `[Download the full report](${reportArtifactUrl})`;
    return { summary: `${summary}\n${link}\n`, failure, outputs };
  }

  private async inGroup<T>(title: string, work: () => Promise<T>): Promise<T> {
    const group = this.dependencies.logger.group(title);
    try {
      return await work();
    } finally {
      group.dispose();
    }
  }

  /**
   * Installs spec-ledger as a uv tool and returns the path of its command.
   *
   * @throws Error when `ref` is set but the action's repository is unknown, or a uv command fails.
   */
  private async install(uv: string, ref: string): Promise<string> {
    const { actionRoot, actionRepository } = this.context;
    if (ref !== "" && actionRepository === "") {
      throw new Error(`Cannot install spec-ledger from ref "${ref}": the action's repository is unknown.`);
    }
    const source = ref === "" ? actionRoot : `git+https://github.com/${actionRepository}@${ref}`;
    const cwd = this.context.workspace;
    await this.mustRun(uv, ["tool", "install", "--force", source], cwd);
    const binDirectory = (await this.mustRun(uv, ["tool", "dir", "--bin"], cwd, true)).stdout.trim();
    return resolve(binDirectory, "spec-ledger");
  }

  /**
   * Runs a command and returns what it printed.
   *
   * @throws Error naming the command, its exit code and its stderr when it exits non-zero.
   */
  private async mustRun(
    command: string,
    args: string[],
    cwd: string,
    silent = false,
  ): Promise<CommandResult> {
    const result = await this.dependencies.commands.run(command, args, { cwd, silent });
    if (result.exitCode !== 0) {
      throw new Error(
        `${[command, ...args].join(" ")} exited with ${String(result.exitCode)}: ${result.stderr.trim()}`,
      );
    }
    return result;
  }

  /**
   * Reads `report --fresh --json`, which counts only what its own run of the checks found, so evidence
   * committed to the branch cannot read as a pass (design Q-56). `json` is the report as printed, and
   * `problems` are the reasons besides a failing clause that the report exits non-zero.
   *
   * @throws Error when the report prints no JSON, or JSON that is not a report.
   */
  private async readReport(
    specLedger: string,
    project: string,
  ): Promise<{ report: Report; json: string; problems: string[] }> {
    const { commands, logger } = this.dependencies;
    const result = await commands.run(specLedger, ["report", "--fresh", "--json"], {
      cwd: project,
      silent: true,
    });
    if (result.stdout.trim() === "") {
      throw new Error(`spec-ledger report exited with ${String(result.exitCode)}: ${result.stderr.trim()}`);
    }
    const report = parseReport(result.stdout);
    for (const [status, count] of report.counts) {
      logger.info(`${status}: ${String(count)}`);
    }
    const problems = [
      ...report.removed.map((clause) => `removed clause ${clause}`),
      ...report.errors.map((error) => `error: ${error}`),
    ];
    const failing = report.clauses.some((clause) => clause.status === FAILING);
    if (result.exitCode !== 0 && !failing && problems.length === 0) {
      problems.push(`spec-ledger report exited with ${String(result.exitCode)} without a failing clause.`);
    }
    return { report, json: result.stdout, problems };
  }

  /** Returns the artifact's URL, or an empty string after a warning when the upload fails. */
  private async upload(files: ReadonlyMap<string, string>): Promise<string> {
    const { logger, uploader } = this.dependencies;
    try {
      return await uploader.upload(files);
    } catch (error) {
      // On GitHub Enterprise Server the client also logs its own warning; only this one says where the report is.
      logger.warn(
        `Could not upload the report as an artifact; the job summary still has it: ${errorMessage(error)}`,
      );
      return "";
    }
  }

  /** An error for each failing clause and a warning for each clause whose spec text changed or is gone. */
  private annotations(report: Report, project: string): Annotation[] {
    const annotations: Annotation[] = [];
    for (const clause of report.clauses) {
      const level = ANNOTATION_LEVELS.get(clause.status);
      if (level === undefined) {
        continue;
      }
      const path = this.workspacePath(project, clause.spec);
      annotations.push({ level, path, line: clause.line ?? 1, message: annotationMessage(clause) });
    }
    return annotations;
  }

  /** Logs the annotations, through a check run as well when there are more than the workflow shows. */
  private async annotate(annotations: readonly Annotation[]): Promise<void> {
    const { logger, openCheckRun } = this.dependencies;
    const errors = annotations.filter((annotation) => annotation.level === "error").length;
    const mostOfOneLevel = Math.max(errors, annotations.length - errors);
    const checkRun = mostOfOneLevel > WORKFLOW_ANNOTATION_LIMIT ? openCheckRun?.() : undefined;
    if (checkRun !== undefined) {
      // The rule misreads winston-transport's class declaration; CheckRunTransport extends TransportStream.
      // eslint-disable-next-line @typescript-eslint/no-unsafe-class-instance-assignment
      logger.add(checkRun);
    }
    for (const annotation of annotations) {
      const located = logger.forLocation({ path: annotation.path, line: annotation.line });
      located.log(annotation.level, annotation.message);
    }
    if (checkRun === undefined) {
      return;
    }
    // The rule misreads winston-transport's class declaration, as above.
    // eslint-disable-next-line @typescript-eslint/no-unsafe-class-instance-assignment
    logger.remove(checkRun);
    try {
      await checkRun.flush();
    } catch (error) {
      // A pull request from a fork gets a read-only token; the workflow annotations still show.
      logger.warn(`Could not report the annotations as a check run: ${errorMessage(error)}`);
    }
  }

  /** The spec's path relative to the workspace, with forward slashes, as annotations take it. */
  private workspacePath(project: string, spec: string): string {
    return relative(this.context.workspace, resolve(project, spec)).split(sep).join(posix.sep);
  }
}

function annotationMessage(clause: ClauseEntry): string {
  return `${clause.clause}: ${clause.status.replaceAll("_", " ")}: ${clause.reason}`;
}

/** Returns the message of a thrown value. */
export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
