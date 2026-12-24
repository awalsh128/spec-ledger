import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";
import { DefaultArtifactClient } from "@actions/artifact";
import * as core from "@actions/core";
import { getExecOutput } from "@actions/exec";
import { context, getOctokit } from "@actions/github";
import { which } from "@actions/io";
import * as toolCache from "@actions/tool-cache";
import { ActionsLogger, CheckRunTransport } from "@awalsh128/winston-github-actions";
import {
  type ActionInputs,
  ActionRunner,
  type CommandRunner,
  errorMessage,
  type RunContext,
} from "./action.js";
import { createReportUploader } from "./artifact.js";
import { ensureUv, type ToolCache } from "./uv.js";

/** Reads and validates the action inputs. */
function getInputs(): ActionInputs {
  return {
    workingDirectory: core.getInput("working-directory") || ".",
    strict: core.getBooleanInput("strict"),
    ref: core.getInput("ref"),
  };
}

/** Check-run requests share this budget, so a stalled API turns into a warning instead of a hung job. */
const CHECK_RUN_TIMEOUT_MS = 60_000;

/**
 * Reads where the run happens from the runner's environment.
 *
 * @throws Error when `GITHUB_WORKSPACE` is not set.
 */
function getContext(): RunContext {
  const workspace = process.env.GITHUB_WORKSPACE;
  if (!workspace) {
    throw new Error("GITHUB_WORKSPACE is not set; run this action in a workflow job.");
  }
  // The bundle is action/dist/action/index.js, three folders below the repository root.
  const actionRoot = fileURLToPath(new URL("../../..", import.meta.url));
  const actionRepository = process.env.GITHUB_ACTION_REPOSITORY || process.env.GITHUB_REPOSITORY || "";
  return { workspace, actionRoot, actionRepository };
}

const commands: CommandRunner = {
  run: (command, args, options) => getExecOutput(command, [...args], { ...options, ignoreReturnCode: true }),
};

const tools: ToolCache = {
  which: (tool) => which(tool, false),
  find: (tool, version) => toolCache.find(tool, version),
  extractTar: (file) => toolCache.extractTar(file),
  cacheDir: (directory, tool, version) => toolCache.cacheDir(directory, tool, version),
};

const tempDirectory = process.env.RUNNER_TEMP || tmpdir();

/** Entrypoint: read inputs, run, set the outputs, write the job summary, fail when `check` failed or the run broke. */
async function main(): Promise<void> {
  const logger = new ActionsLogger();
  try {
    const token = core.getInput("github-token");
    if (token !== "") {
      logger.maskSecret(token);
    }
    const openCheckRun =
      token === ""
        ? undefined
        : () =>
            new CheckRunTransport({
              octokit: getOctokit(token, { request: { signal: AbortSignal.timeout(CHECK_RUN_TIMEOUT_MS) } }),
              name: "spec-ledger",
            });
    const { owner, repo } = context.repo;
    const uploader = createReportUploader(
      new DefaultArtifactClient(),
      {
        serverUrl: context.serverUrl,
        repository: `${owner}/${repo}`,
        runId: context.runId,
        runAttempt: context.runAttempt,
        job: context.job,
        action: context.action,
      },
      tempDirectory,
    );
    const runner = new ActionRunner(getContext(), {
      logger,
      commands,
      setupUv: () =>
        ensureUv(tools, {
          platform: process.platform,
          arch: process.arch,
          tempDirectory,
        }),
      openCheckRun,
      uploader,
    });
    const result = await runner.run(getInputs());
    core.setOutput("failing-clauses", result.outputs.failingClauses);
    core.setOutput("report-artifact-url", result.outputs.reportArtifactUrl);
    await core.summary.addRaw(result.summary).write();
    if (result.failure !== undefined) {
      core.setFailed(result.failure);
    }
  } catch (error) {
    core.setFailed(errorMessage(error));
  }
}

await main();
// An upload that timed out keeps its connection open, which would keep the step running.
process.exit();
