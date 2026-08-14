import { cp, mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const scriptDirectory = path.dirname(fileURLToPath(import.meta.url));
const frontendRoot = path.resolve(scriptDirectory, "..");
const source = path.join(frontendRoot, "node_modules", "cesium", "Build", "Cesium");
const destination = path.join(frontendRoot, "public", "cesium");

await mkdir(destination, { recursive: true });
await cp(source, destination, { recursive: true, force: true });
console.log("Copied Cesium runtime assets to public/cesium");
