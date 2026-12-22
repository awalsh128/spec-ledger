/** Finds uv on the runner, or installs a pinned release of it with its checksum verified. */

import { createHash } from "node:crypto";
import { mkdtemp, writeFile } from "node:fs/promises";
import { join } from "node:path";

/** The uv release installed when none is on the PATH. */
export const UV_VERSION = "0.13.13";

/** How long the uv download may take, in milliseconds, before it fails. */
export const DOWNLOAD_TIMEOUT_MS = 120_000;

/** One release archive of uv: its target triple and the SHA-256 the release publishes for it. */
export interface UvArchive {
  readonly target: string;
  readonly sha256: string;
}

/** The archive of {@link UV_VERSION} for each `<platform>-<arch>` of Node. */
export const UV_ARCHIVES: ReadonlyMap<string, UvArchive> = new Map([
  [
    "linux-x64",
    {
      target: "x86_64-unknown-linux-gnu",
      sha256: "f5721ccf97321af0b405ca7d615a830a332848e3dfb293bcd93e95c829ab37a9",
    },
  ],
  [
    "linux-arm64",
    {
      target: "aarch64-unknown-linux-gnu",
      sha256: "0fde2c32458c8679c6abfd391a99a3c313527d777859ac2331aa9882bff0aa9e",
    },
  ],
  [
    "darwin-x64",
    {
      target: "x86_64-apple-darwin",
      sha256: "3d03adbdd9f943190a6cc21042396d084f5389a2f2fdeea947616ed8f39d90f5",
    },
  ],
  [
    "darwin-arm64",
    {
      target: "aarch64-apple-darwin",
      sha256: "9e859ab62a9ad9a37ad8f33bb6982fd1529f1d6cd166355b77eb30fec703a5e5",
    },
  ],
]);

/** The runner uv is set up on. */
export interface UvHost {
  /** Node's `process.platform`. */
  readonly platform: string;
  /** Node's `process.arch`. */
  readonly arch: string;
  /** A folder the download can be written under, such as `RUNNER_TEMP`. */
  readonly tempDirectory: string;
}

/** The parts of `@actions/io` and `@actions/tool-cache` used here, so tests can stand in for them. */
export interface ToolCache {
  /** Returns the tool's path on the PATH, or an empty string when it is not there. */
  which(tool: string): Promise<string>;
  /** Returns the cached tool's directory, or an empty string when it is not cached. */
  find(tool: string, version: string): string;
  extractTar(file: string): Promise<string>;
  cacheDir(directory: string, tool: string, version: string): Promise<string>;
}

/**
 * Returns the path of a uv executable: the one on the PATH, else the pinned release from the tool cache,
 * downloading it first when it is not cached.
 *
 * @param archives - The archive to download for each `<platform>-<arch>`.
 * @param timeoutMs - How long the download may take.
 * @throws Error when the platform has no pinned release, or the download fails, times out or its checksum
 *   does not match.
 */
export async function ensureUv(
  tools: ToolCache,
  host: UvHost,
  archives: ReadonlyMap<string, UvArchive> = UV_ARCHIVES,
  timeoutMs: number = DOWNLOAD_TIMEOUT_MS,
): Promise<string> {
  const onPath = await tools.which("uv");
  if (onPath !== "") {
    return onPath;
  }
  const platform = `${host.platform}-${host.arch}`;
  const archive = archives.get(platform);
  if (archive === undefined) {
    throw new Error(`No uv release is pinned for ${platform}; install uv before this action.`);
  }
  const cached = tools.find("uv", UV_VERSION);
  if (cached !== "") {
    return join(cached, "uv");
  }
  const name = `uv-${archive.target}`;
  const url = `https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/${name}.tar.gz`;
  const bytes = await download(url, timeoutMs);
  const digest = createHash("sha256").update(bytes).digest("hex");
  if (digest !== archive.sha256) {
    throw new Error(`The uv download from ${url} has SHA-256 ${digest}, not the pinned ${archive.sha256}.`);
  }
  const downloaded = join(await mkdtemp(join(host.tempDirectory, "uv-")), `${name}.tar.gz`);
  await writeFile(downloaded, bytes);
  const extracted = await tools.extractTar(downloaded);
  // The archive holds one folder named after the target, with uv and uvx inside.
  const directory = await tools.cacheDir(join(extracted, name), "uv", UV_VERSION);
  return join(directory, "uv");
}

/**
 * Returns the body of `url`, aborting when the whole download takes longer than `timeoutMs`.
 *
 * @throws Error when the request fails, answers with an error status or times out.
 */
async function download(url: string, timeoutMs: number): Promise<Uint8Array> {
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(timeoutMs) });
    if (!response.ok) {
      throw new Error(`The uv download from ${url} failed with HTTP ${String(response.status)}.`);
    }
    return new Uint8Array(await response.arrayBuffer());
  } catch (error) {
    if (error instanceof DOMException && error.name === "TimeoutError") {
      throw new Error(`The uv download from ${url} timed out after ${String(timeoutMs / 1000)} s.`, {
        cause: error,
      });
    }
    throw error;
  }
}
