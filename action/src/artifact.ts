/** Uploads the report as an artifact of the workflow run, and builds its name and URL. */

import { randomUUID } from "node:crypto";
import { mkdtemp, writeFile } from "node:fs/promises";
import { join } from "node:path";
import type { ReportUploader } from "./action.js";

/** How long the upload may take, in milliseconds, before it fails. */
export const UPLOAD_TIMEOUT_MS = 120_000;

/** The most characters an artifact's name has. */
export const MAX_NAME_LENGTH = 120;

/** The step of the workflow run that uploads the report. */
export interface RunStep {
  /** `GITHUB_SERVER_URL`, with or without a trailing slash. */
  readonly serverUrl: string;
  /** `GITHUB_REPOSITORY`, as `owner/repo`. */
  readonly repository: string;
  readonly runId: number;
  readonly runAttempt: number;
  /** `GITHUB_JOB`: the job's id. */
  readonly job: string;
  /** `GITHUB_ACTION`: the step's id, or a name such as `__self` when it has none. */
  readonly action: string;
}

/** The part of `@actions/artifact`'s client used here, so tests can stand in for it. */
export interface ArtifactClient {
  uploadArtifact(name: string, files: string[], rootDirectory: string): Promise<{ id?: number }>;
}

/**
 * Returns an uploader that writes the files to a new folder under `tempDirectory` and uploads them from there.
 * Its upload fails when GitHub returns no artifact id, or takes longer than {@link UPLOAD_TIMEOUT_MS}.
 */
export function createReportUploader(
  client: ArtifactClient,
  step: RunStep,
  tempDirectory: string,
): ReportUploader {
  return {
    async upload(files) {
      const folder = await mkdtemp(join(tempDirectory, "spec-ledger-report-"));
      const paths: string[] = [];
      for (const [name, text] of files) {
        const path = join(folder, name);
        await writeFile(path, text);
        paths.push(path);
      }
      const { id } = await withTimeout(client.uploadArtifact(artifactName(step), paths, folder));
      if (id === undefined) {
        throw new Error("GitHub returned no artifact id.");
      }
      return artifactUrl(step, id);
    },
  };
}

/**
 * Names the artifact after the job, step and attempt. The random end keeps matrix legs, which share all three,
 * from taking each other's name.
 */
export function artifactName(step: RunStep): string {
  const end = `-attempt-${String(step.runAttempt)}-${randomUUID().slice(0, 8)}`;
  const start = `spec-ledger-report-${step.job}-${step.action}`.replaceAll(/[^\w.-]/g, "-");
  return start.slice(0, MAX_NAME_LENGTH - end.length) + end;
}

/** Returns the page GitHub serves the artifact from. */
export function artifactUrl(step: RunStep, id: number): string {
  const path = `/${step.repository}/actions/runs/${String(step.runId)}/artifacts/${String(id)}`;
  return new URL(path, step.serverUrl).href;
}

/**
 * Returns what `upload` resolves to. The client cannot be cancelled, so a late upload goes on unwatched.
 *
 * @throws Error when it takes longer than {@link UPLOAD_TIMEOUT_MS}, or the upload's own error.
 */
async function withTimeout<T>(upload: Promise<T>): Promise<T> {
  let timer: NodeJS.Timeout | undefined;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      reject(new Error(`The upload timed out after ${String(UPLOAD_TIMEOUT_MS / 1000)} s.`));
    }, UPLOAD_TIMEOUT_MS);
  });
  try {
    return await Promise.race([upload, timeout]);
  } finally {
    clearTimeout(timer);
  }
}
