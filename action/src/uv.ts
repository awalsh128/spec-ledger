/** Finds uv on the runner, or installs a pinned release of it with its checksum verified. */

import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { join } from "node:path";

/** The uv release installed when none is on the PATH. */
export const UV_VERSION = "0.13.13";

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

/** The parts of `@actions/io` and `@actions/tool-cache` used here, so tests can stand in for them. */
export interface ToolCache {
  /** Returns the tool's path on the PATH, or an empty string when it is not there. */
  which(tool: string): Promise<string>;
  /** Returns the cached tool's directory, or an empty string when it is not cached. */
  find(tool: string, version: string): string;
  downloadTool(url: string): Promise<string>;
  extractTar(file: string): Promise<string>;
  cacheDir(directory: string, tool: string, version: string): Promise<string>;
}

/**
 * Returns the path of a uv executable: the one on the PATH, else the pinned release from the tool cache,
 * downloading it first when it is not cached.
 *
 * @param platform - Node's `process.platform`.
 * @param arch - Node's `process.arch`.
 * @param archives - The archive to download for each `<platform>-<arch>`.
 * @throws Error when the platform has no pinned release, or the download's checksum does not match.
 */
export async function ensureUv(
  tools: ToolCache,
  platform: string,
  arch: string,
  archives: ReadonlyMap<string, UvArchive> = UV_ARCHIVES,
): Promise<string> {
  const onPath = await tools.which("uv");
  if (onPath !== "") {
    return onPath;
  }
  const archive = archives.get(`${platform}-${arch}`);
  if (archive === undefined) {
    throw new Error(`No uv release is pinned for ${platform}-${arch}; install uv before this action.`);
  }
  const cached = tools.find("uv", UV_VERSION);
  if (cached !== "") {
    return join(cached, "uv");
  }
  const name = `uv-${archive.target}`;
  const url = `https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/${name}.tar.gz`;
  const downloaded = await tools.downloadTool(url);
  const digest = createHash("sha256")
    .update(await readFile(downloaded))
    .digest("hex");
  if (digest !== archive.sha256) {
    throw new Error(`The uv download from ${url} has SHA-256 ${digest}, not the pinned ${archive.sha256}.`);
  }
  const extracted = await tools.extractTar(downloaded);
  // The archive holds one folder named after the target, with uv and uvx inside.
  const directory = await tools.cacheDir(join(extracted, name), "uv", UV_VERSION);
  return join(directory, "uv");
}
