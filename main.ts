// make.fun entry hand-off for "Nine seconds before the deadline".
//
// The X post is the entry, and POST.json holds its URL. This little program
// copies that file from the repository root to the place the gate looks at:
//
//   node main.ts                                  # /output/POST.json
//   MAKEFUN_OUTPUT_DIR=out node main.ts           # ./out/POST.json
//   MAKEFUN_BOT_DIR=fixtures MAKEFUN_OUTPUT_DIR=out node main.ts
//
// POST.json is added after the clip is posted, so a missing source is not an
// error: the program says so and exits 0. Node 22.18+ runs this TypeScript
// directly (type stripping), and so does Node 26.

import { mkdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const repoRoot = dirname(fileURLToPath(import.meta.url));
const sourceDir = resolve(process.env.MAKEFUN_BOT_DIR ?? repoRoot);
const outputDir = resolve(process.env.MAKEFUN_OUTPUT_DIR ?? '/output');
const source = join(sourceDir, 'POST.json');
const target = join(outputDir, 'POST.json');
const staged = `${target}.${process.pid}.tmp`;

async function main(): Promise<void> {
  let raw: Buffer;
  try {
    raw = await readFile(source);
  } catch (error) {
    const code = (error as NodeJS.ErrnoException).code;
    if (code === 'ENOENT') {
      console.log(`POST.json not found at ${source} — nothing to hand off yet.`);
      return;
    }
    throw error;
  }

  await mkdir(outputDir, { recursive: true });
  await writeFile(staged, raw);
  await rename(staged, target);

  console.log(`POST.json -> ${target} (${raw.byteLength} bytes)`);
  try {
    const post = JSON.parse(raw.toString('utf8')) as { url?: unknown };
    if (typeof post.url === 'string') console.log(`post: ${post.url}`);
  } catch {
    console.warn('warning: POST.json is not valid JSON, copied byte for byte');
  }
}

main().catch(async (error: unknown) => {
  await rm(staged, { force: true }).catch(() => {});
  console.error(`post hand-off failed: ${(error as Error).message}`);
  process.exit(1);
});
