import { fileURLToPath } from "node:url";
import * as core from "@actions/core";
import { getExecOutput } from "@actions/exec";
import { getOctokit } from "@actions/github";
import { which } from "@actions/io";
import * as toolCache from "@actions/tool-cache";
import { ActionsLogger, CheckRunTransport } from "@awalsh128/winston-github-actions";
import { type ActionInputs, type CommandRunner, errorMessage, type RunContext, runAction } from "./action.js";
import { ensureUv, type ToolCache } from "./uv.js";

/** Reads and validates the action inputs. */
function getInputs(): ActionInputs {
  return {
    workingDirectory: core.getInput("working-directory") || ".",
    strict: core.getBooleanInput("strict"),
    ref: core.getInput("ref"),
  };
}

/** Reads where the run happens from the runner's environment. */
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
  downloadTool: (url) => toolCache.downloadTool(url),
  extractTar: (file) => toolCache.extractTar(file),
  cacheDir: (directory, tool, version) => toolCache.cacheDir(directory, tool, version),
};

/** Entrypoint: read inputs, run, write the job summary, fail when `check` failed or the run broke. */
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
        : () => new CheckRunTransport({ octokit: getOctokit(token), name: "spec-ledger" });
    const result = await runAction(getInputs(), getContext(), {
      logger,
      commands,
      setupUv: () => ensureUv(tools, process.platform, process.arch),
      openCheckRun,
    });
    await core.summary.addRaw(result.summary).write();
    if (result.failure !== undefined) {
      core.setFailed(result.failure);
    }
  } catch (error) {
    core.setFailed(errorMessage(error));
  }
}

await main();
