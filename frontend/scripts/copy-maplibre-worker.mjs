import { copyFile, mkdir } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";

// Next/Turbopack cannot bundle MapLibre's module worker, so serve it from /public.
const require = createRequire(import.meta.url);
const packageRoot = dirname(require.resolve("maplibre-gl/package.json"));
const source = join(packageRoot, "dist", "maplibre-gl-worker.mjs");
const target = join(process.cwd(), "public", "maplibre-gl-worker.mjs");

await mkdir(dirname(target), { recursive: true });
await copyFile(source, target);
console.log(`copied MapLibre worker to ${target}`);
