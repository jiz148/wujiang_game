import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const source = path.resolve(here, "../../tools/summarize_hero_implementation_inputs.mjs");
const copied = path.join(here, "summary_from_current_source.mjs");
const text = (await fs.readFile(source, "utf8")).replace(
  'const rootDir = path.resolve(__dirname, "..");',
  'const rootDir = path.resolve(__dirname, "../..");',
);
await fs.writeFile(copied, text, "utf8");
await import(pathToFileURL(copied).href);
