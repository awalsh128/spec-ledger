import { build } from "esbuild";

/** Bundles the extension and its dependencies into dist/extension.cjs, the one file that ships. CommonJS,
 * because VS Code loads extensions with require(). */
await build({
  entryPoints: ["src/extension.ts"],
  bundle: true,
  outfile: "dist/extension.cjs",
  format: "cjs",
  platform: "node",
  target: "node20",
  external: ["vscode"],
  minify: true,
  sourcemap: false,
  logLevel: "warning",
});
