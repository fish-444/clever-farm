// Copies the demo files from ../mockup (the one source copy) into public/demo before dev and build.
// public/demo is git-ignored: edit the files in mockup/, not here.
import { cpSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const web = join(dirname(fileURLToPath(import.meta.url)), "..");
const mockup = join(web, "..", "mockup");
const out = join(web, "public", "demo");
const files = [
  ["demo/shelf_scan_fixture.json", "shelf_scan_fixture.json"],
  ["demo/photos/shelf_example.jpg", "photos/shelf_example.jpg"],
  ["vendor/three.min.js", "viewer/three.min.js"],
  ["vendor/OrbitControls.js", "viewer/OrbitControls.js"],
  ["viewer3d.js", "viewer/viewer3d.js"],
  ["shapes_sheet.html", "viewer/shapes.html"], // D83 check sheet of the 20 shapes
  ["../web/lib/scan/crop_shape_map.json", "viewer/crop_shape_map.json"],
];
for (const [from, to] of files) {
  mkdirSync(dirname(join(out, to)), { recursive: true });
  cpSync(join(mockup, from), join(out, to));
}
console.log(`demo assets: ${files.length} files -> public/demo`);
