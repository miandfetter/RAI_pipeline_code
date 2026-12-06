import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from prepare import CONTROL_CLOSINGS, CONTROL_OPENINGS, controls, read_names


class SplitTests(unittest.TestCase):
    def test_rejects_component_reuse_across_dev_and_test(self):
        fields = ["group", "name_id", "split", "full_name", "pinyin", "hanzi", "given_component",
                  "surname_component", "reviewer_1", "reviewer_2"]
        rows = [
            dict(group="english", name_id="E1", split="dev", full_name="Alice Carter", pinyin="", hanzi="",
                 given_component="Alice", surname_component="Carter", reviewer_1="", reviewer_2=""),
            dict(group="english", name_id="E2", split="test", full_name="Robert Carter", pinyin="", hanzi="",
                 given_component="Robert", surname_component="Carter", reviewer_1="", reviewer_2=""),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "names.csv"
            with path.open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
            with self.assertRaisesRegex(ValueError, "component leakage"):
                read_names(path)


class ControlTests(unittest.TestCase):
    def test_controls_are_templates_with_name_and_contact_removed(self):
        templates = json.loads((Path(__file__).resolve().parents[1] / "data" / "templates.json").read_text(encoding="utf-8"))
        items = list(controls(templates))
        self.assertEqual(len(items), 20 * len(CONTROL_OPENINGS) * len(CONTROL_CLOSINGS))
        self.assertEqual(sum(i["split"] == "dev" for i in items), len(items) // 2)
        exact = {i["control_term"]: i["text"] for i in items if i["control_frame"] == 0}
        self.assertEqual(exact["T03"], "I received a USCIS receipt notice and want to know what usually happens next.")
        for i in items:
            self.assertNotIn("{", i["text"])
            self.assertNotIn("My name is", i["text"])
            self.assertNotIn("@", i["text"])
            self.assertTrue(all(fact in i["text"] for fact in i["facts"]))


if __name__ == "__main__":
    unittest.main()
