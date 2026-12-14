import { copyFile, mkdir } from "node:fs/promises";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const output = new URL("../backend/static/vendor/", import.meta.url);
await mkdir(output, { recursive: true });
await Promise.all([
  "dist/css/bootstrap.min.css",
  "dist/js/bootstrap.bundle.min.js",
  "LICENSE",
].map((asset) => copyFile(
  require.resolve(`bootstrap/${asset}`),
  new URL(asset === "LICENSE" ? "bootstrap.LICENSE" : asset.split("/").at(-1), output),
)));
