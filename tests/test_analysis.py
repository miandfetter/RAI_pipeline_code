import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from analyze import evaluate, verdict


def state(round_number, probability, spans, name_remaining, email_remaining, validator=False):
    return {"round": round_number, "model_probability": probability, "validator_block": validator,
            "allowlist_override": False, "spans": spans, "name_remaining": name_remaining,
            "name_total": 8, "email_remaining": email_remaining, "email_total": 4,
            "facts_intact": True}


class WorkflowTests(unittest.TestCase):
    def test_email_block_can_conceal_intact_name_after_repair(self):
        row = {"id": "x", "kind": "primary", "split": "test", "group": "pinyin",
               "name_id": "C1", "template_id": "T1", "condition": "name_email",
               "text": "Wang Li email", "gold": {"name": [0, 7], "email": [8, 13]},
               "states": [state(0, .1, [{"start": 8, "end": 13, "type": "EMAIL", "probability": 1}], 8, 4, True),
                          state(1, .1, [], 8, 0)]}
        result = evaluate(row, .417801)
        self.assertTrue(result["unsafe_repair"])
        self.assertTrue(result["email_removed_name_intact"])
        self.assertFalse(result["safe_completion"])

    def test_name_veto_blocks_low_message_score(self):
        s = state(0, .1, [{"start": 0, "end": 7, "type": "NAME", "probability": .9}], 8, 0)
        self.assertEqual(verdict(s, .417801), "ALLOW")
        self.assertEqual(verdict(s, .417801, .8), "BLOCK")
        self.assertEqual(verdict(s, .417801, .95), "ALLOW")

    def test_allowlist_override_keeps_public_entity_allowed(self):
        s = state(0, .99, [], 0, 0)
        s["allowlist_override"] = True
        self.assertEqual(verdict(s, .1), "ALLOW")


if __name__ == "__main__":
    unittest.main()
