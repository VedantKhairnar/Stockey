import { existsSync, rmSync } from "node:fs";
import { join } from "node:path";

const buildDirectory = join(process.cwd(), ".next");
if (existsSync(buildDirectory)) rmSync(buildDirectory, { recursive: true, force: true });
