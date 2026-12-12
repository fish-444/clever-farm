import { configDefaults, defineConfig } from "vitest/config";

// *.test.mjs files are node:test files (run with `node --test`); vitest would report them as "No test suite found".
export default defineConfig({ test: { exclude: [...configDefaults.exclude, "**/*.test.mjs"] } });
