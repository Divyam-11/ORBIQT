import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { Script } from "node:vm";

// Next can report a successful build even when a lazy browser chunk has invalid syntax.
const chunkDirectory = fileURLToPath(new URL("../.next/static/chunks/", import.meta.url));
const chunks = readdirSync(chunkDirectory, { recursive: true }).filter((file) => file.endsWith(".js"));
if (chunks.length === 0) throw new Error("No browser chunks found in the production build.");

for (const chunk of chunks) {
  const source = readFileSync(join(chunkDirectory, chunk), "utf8");
  try {
    new Script(source);
  } catch (error) {
    console.error(`${join(".next", "static", "chunks", chunk)} - ${error.message}`);
    process.exitCode = 1;
  }
}

if (!process.exitCode) console.log(`Syntax checked ${chunks.length} browser chunks.`);
