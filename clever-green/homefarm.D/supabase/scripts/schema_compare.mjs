// Schema drift check for the Supabase projects (no packages, no database connection).
//   node supabase/scripts/schema_compare.mjs a.tsv b.tsv   compare two fingerprints (schema_fingerprint.sql output)
//   node supabase/scripts/schema_compare.mjs --names a.tsv  every named object of a must be written in supabase/migrations
//   node supabase/scripts/schema_compare.mjs --self-test
// Exit code 1 when anything differs or is missing, so it can gate a release step.
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const MIGRATIONS = join(dirname(fileURLToPath(import.meta.url)), "..", "migrations");

export function parse(text) {
  const map = new Map();
  for (const line of text.split(/\r?\n/)) {
    if (!line.trim()) continue;
    const [kind, name, hash] = line.split("\t");
    map.set(`${kind}\t${name}`, hash);
  }
  return map;
}

export function compare(a, b) {
  const onlyA = [...a.keys()].filter((k) => !b.has(k));
  const onlyB = [...b.keys()].filter((k) => !a.has(k));
  const changed = [...a.keys()].filter((k) => b.has(k) && a.get(k) !== b.get(k));
  return { onlyA, onlyB, changed };
}

// The identifier a migration must contain for this object. null = name made by Postgres (pkey, fkey, *_check, *_key),
// or a grant: those are covered by compare() against a project built from the migrations, not by this name check.
export function writtenName(kind, name) {
  const last = name.split(".").pop();
  if (kind === "grant") return null;
  if (kind === "function") return name.split("(")[0];
  if (kind === "index" || kind === "constraint") return /_(pkey|fkey|key|check)$/.test(last) ? null : last;
  return last;
}

export function missingNames(fingerprint, migrationText) {
  const text = migrationText.toLowerCase();
  const missing = [];
  for (const key of fingerprint.keys()) {
    const [kind, name] = key.split("\t");
    const word = writtenName(kind, name);
    if (word !== null && !new RegExp(`\\b${word.toLowerCase()}\\b`).test(text)) missing.push(key);
  }
  return missing;
}

function selfTest() {
  const a = parse("table\tplants\th1\ncolumn\tplants.name\th2\nindex\tplants_pkey\th3\n");
  const b = parse("table\tplants\th1\ncolumn\tplants.name\tCHANGED\ntable\textra\th9\n");
  assert.deepEqual(compare(a, b), { onlyA: ["index\tplants_pkey"], onlyB: ["table\textra"], changed: ["column\tplants.name"] });
  assert.equal(writtenName("function", "move_plants(uuid[],uuid)"), "move_plants");
  assert.equal(writtenName("constraint", "plants.plants_name_check"), null);
  assert.equal(writtenName("constraint", "plants.plants_crop_choice_whole"), "plants_crop_choice_whole");
  assert.equal(writtenName("policy", "storage.objects.photos_own_delete"), "photos_own_delete");
  assert.deepEqual(missingNames(a, "create table plants (name text);"), []);
  assert.deepEqual(missingNames(parse("column\tplants.hand_added\tx\n"), "create table plants (name text);"), ["column\tplants.hand_added"]);
  console.log("self-test ok");
}

const args = process.argv.slice(2);
if (args[0] === "--self-test") {
  selfTest();
} else if (args[0] === "--names" && args[1]) {
  const text = readdirSync(MIGRATIONS).filter((f) => f.endsWith(".sql")).sort()
    .map((f) => readFileSync(join(MIGRATIONS, f), "utf8")).join("\n");
  const fp = parse(readFileSync(args[1], "utf8"));
  const missing = missingNames(fp, text);
  console.log(`${fp.size} objects, ${missing.length} not written in any migration`);
  missing.forEach((k) => console.log(`  MISSING ${k.replace("\t", " ")}`));
  process.exitCode = missing.length ? 1 : 0;
} else if (args.length === 2) {
  const { onlyA, onlyB, changed } = compare(parse(readFileSync(args[0], "utf8")), parse(readFileSync(args[1], "utf8")));
  onlyA.forEach((k) => console.log(`ONLY IN ${args[0]}: ${k.replace("\t", " ")}`));
  onlyB.forEach((k) => console.log(`ONLY IN ${args[1]}: ${k.replace("\t", " ")}`));
  changed.forEach((k) => console.log(`DIFFERENT: ${k.replace("\t", " ")}`));
  console.log(onlyA.length + onlyB.length + changed.length === 0 ? "SAME" : "DRIFT");
  process.exitCode = onlyA.length + onlyB.length + changed.length ? 1 : 0;
} else {
  console.log("usage: schema_compare.mjs a.tsv b.tsv | --names a.tsv | --self-test");
  process.exitCode = 2;
}
