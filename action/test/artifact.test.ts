import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { basename, join } from "node:path";
import { afterEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { errorMessage } from "../src/action.js";
import {
  type ArtifactClient,
  artifactName,
  artifactUrl,
  createReportUploader,
  MAX_NAME_LENGTH,
  type RunStep,
  UPLOAD_TIMEOUT_MS,
} from "../src/artifact.js";

const ARTIFACT_ID = 42;
const TIMEOUT_ERROR = "The upload timed out after 120 s.";
const FILES = new Map([
  ["report.json", "{}"],
  ["report.md", "## spec-ledger"],
]);

function makeStep(overrides: Partial<RunStep> = {}): RunStep {
  return {
    serverUrl: "https://github.com",
    repository: "owner/repo",
    runId: 7,
    runAttempt: 2,
    job: "check",
    action: "__self",
    ...overrides,
  };
}

/** A temp folder that is removed when the test ends. */
function makeTempDirectory(): string {
  const directory = mkdtempSync(join(tmpdir(), "artifact-test-"));
  onTestFinished(() => {
    rmSync(directory, { recursive: true, force: true });
  });
  return directory;
}

/** What the client was asked to upload. */
interface Upload {
  readonly name: string;
  readonly files: Map<string, string>;
}

/** A client that records each upload and answers with `id`. */
function fakeClient(id: number | undefined): ArtifactClient & { uploads: Upload[] } {
  const uploads: Upload[] = [];
  return {
    uploads,
    uploadArtifact: (name, paths) => {
      uploads.push({
        name,
        files: new Map(paths.map((path) => [basename(path), readFileSync(path, "utf8")])),
      });
      return Promise.resolve(id === undefined ? {} : { id });
    },
  };
}

afterEach(() => {
  vi.useRealTimers();
});

describe("artifactUrl", () => {
  it.each([
    { name: "github.com", serverUrl: "https://github.com", host: "https://github.com" },
    { name: "a trailing slash", serverUrl: "https://github.com/", host: "https://github.com" },
    {
      name: "another host",
      serverUrl: "https://ghe.example.com:8443/",
      host: "https://ghe.example.com:8443",
    },
  ])("names the server, repository, run and artifact for $name", ({ serverUrl, host }) => {
    const url = artifactUrl(makeStep({ serverUrl }), ARTIFACT_ID);

    expect(url).toBe(`${host}/owner/repo/actions/runs/7/artifacts/42`);
  });
});

describe("artifactName", () => {
  it("names the job, step and attempt", () => {
    expect(artifactName(makeStep())).toMatch(/^spec-ledger-report-check-__self-attempt-2-[0-9a-f]{8}$/);
  });

  it("replaces each character an artifact name cannot have, and spaces", () => {
    const name = artifactName(makeStep({ job: 'a"/\\:<>|*?\r\n b' }));

    expect(name).toContain("spec-ledger-report-a------------b-__self-");
  });

  it("differs for two legs of a matrix, which share a job, step and attempt", () => {
    const step = makeStep();

    expect(artifactName(step)).not.toBe(artifactName(step));
  });

  it.each([
    { name: "just below the limit", over: -1, length: MAX_NAME_LENGTH - 1 },
    { name: "at the limit", over: 0, length: MAX_NAME_LENGTH },
    { name: "just above the limit", over: 1, length: MAX_NAME_LENGTH },
  ])("keeps the attempt and random end of a name $name", ({ over, length }) => {
    const unpadded = artifactName(makeStep({ job: "" })).length;
    const job = "j".repeat(MAX_NAME_LENGTH - unpadded + over);

    const name = artifactName(makeStep({ job }));

    expect(name).toHaveLength(length);
    expect(name).toMatch(/-attempt-2-[0-9a-f]{8}$/);
  });
});

describe("createReportUploader", () => {
  it("uploads each file's text and returns the artifact's URL", async () => {
    const client = fakeClient(ARTIFACT_ID);
    const uploader = createReportUploader(client, makeStep(), makeTempDirectory());

    const url = await uploader.upload(FILES);

    expect(url).toBe("https://github.com/owner/repo/actions/runs/7/artifacts/42");
    expect(client.uploads).toEqual([
      { name: expect.stringMatching(/^spec-ledger-report-check-/) as string, files: FILES },
    ]);
  });

  it("throws when GitHub returns no artifact id", async () => {
    const uploader = createReportUploader(fakeClient(undefined), makeStep(), makeTempDirectory());

    await expect(uploader.upload(FILES)).rejects.toThrow("GitHub returned no artifact id.");
  });

  it("throws the client's error", async () => {
    const client: ArtifactClient = { uploadArtifact: () => Promise.reject(new Error("storage is full")) };
    const uploader = createReportUploader(client, makeStep(), makeTempDirectory());

    await expect(uploader.upload(FILES)).rejects.toThrow("storage is full");
  });

  it.each([
    { name: "goes on just before the timeout", elapsedMs: UPLOAD_TIMEOUT_MS - 1, errors: [] },
    { name: "fails at the timeout", elapsedMs: UPLOAD_TIMEOUT_MS, errors: [TIMEOUT_ERROR] },
    { name: "has failed just after the timeout", elapsedMs: UPLOAD_TIMEOUT_MS + 1, errors: [TIMEOUT_ERROR] },
  ])("$name when the upload never ends", async ({ elapsedMs, errors }) => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const seen: string[] = [];
    const tempDirectory = makeTempDirectory();
    await new Promise<void>((started) => {
      const client: ArtifactClient = {
        uploadArtifact: () => {
          started();
          return new Promise(() => undefined);
        },
      };
      const uploader = createReportUploader(client, makeStep(), tempDirectory);
      uploader.upload(FILES).catch((error: unknown) => seen.push(errorMessage(error)));
    });

    await vi.advanceTimersByTimeAsync(elapsedMs);

    expect(seen).toEqual(errors);
  });
});
