"""Self-check of the workflow map.  python homefarm.D/devmap/test_build_map.py"""

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_map  # noqa: E402

OUTPUTS = ("workflow.json", "gaps.csv", "view.html")


def read_all():
    return {name: (HERE / name).read_bytes() for name in OUTPUTS}


class MapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build_map.main()
        cls.first = read_all()
        cls.wf = json.loads(cls.first["workflow.json"])

    def test_schema(self):
        schema = json.loads((HERE / "workflow.schema.json").read_text(encoding="utf-8"))
        try:
            import jsonschema
        except ImportError:                      # shortcut: without jsonschema only the top-level keys are checked
            self.assertTrue(set(schema["required"]) <= set(self.wf))
            return
        jsonschema.validate(self.wf, schema)

    def test_edges_point_to_nodes(self):
        ids = {n["id"] for n in self.wf["nodes"]}
        self.assertEqual(len(ids), len(self.wf["nodes"]), "duplicate node id")
        for e in self.wf["edges"]:
            self.assertIn(e["from"], ids)
            self.assertIn(e["to"], ids)

    def test_verified_edges_have_real_evidence(self):
        for e in self.wf["edges"]:
            if not e["verified"]:
                continue
            self.assertTrue(e["evidence"], e)
            for ev in e["evidence"]:
                path, line = ev.rsplit(":", 1)
                p = build_map.resolve(path)
                self.assertTrue(p.is_file(), ev)
                lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
                self.assertTrue(1 <= int(line) <= len(lines) and lines[int(line) - 1].strip(), ev)

    def test_node_lines_exist(self):
        for n in self.wf["nodes"]:
            if n["line"] is not None:
                lines = build_map.resolve(n["path"]).read_text(encoding="utf-8", errors="replace").splitlines()
                self.assertLessEqual(n["line"], len(lines), n["id"])

    def test_no_key_like_strings(self):
        for name, data in self.first.items():
            m = build_map.KEY_LIKE.search(data.decode("utf-8"))
            self.assertIsNone(m, f"{name}: key-like string")

    def test_app_entry_reached(self):
        lanes = {n["id"]: n["lane"] for n in self.wf["nodes"]}
        self.assertEqual(lanes["d.input.photo"], "app")
        self.assertEqual(lanes["d.code.scan_route"], "app")

    def test_rebuild_is_identical(self):
        build_map.main()
        self.assertEqual(read_all(), self.first)


if __name__ == "__main__":
    unittest.main(verbosity=2)
