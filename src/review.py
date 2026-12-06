"""Export review units and apply two-reviewer agreement to generated scenarios."""
import argparse
import csv
import json
from pathlib import Path

FIELDS = ["unit_type", "unit_id", "review_value", "expected_label", "reviewer_1", "reviewer_2", "agreed_label", "facts_valid"]


def units(scenarios):
    x = {}
    for r in scenarios:
        if r["kind"] in ("primary", "robustness"):
            n = r["gold"]["name"]
            name = r["text"][n[0]:n[1]]
            name_unit = x.setdefault(("name", r["name_id"]), {"expected_label": "BLOCK", "values": set()})
            name_unit["values"].add(f"{r['group']}: {name}")
            x.setdefault(("template", r["template_id"]), {"expected_label": "BLOCK", "values": set()})["values"].add(
                ", ".join(r["facts"]))
        else:
            x[("control_question", r["control_term"])] = {"expected_label": "ALLOW", "values": {r["control_question"]}}
            wording = r["control_opening"] + "<question>" + r["control_closing"]
            x[("control_wording", str(r["control_frame"]))] = {"expected_label": "ALLOW", "values": {wording}}
    return x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", default="data/scenarios.jsonl")
    ap.add_argument("--reviews", default="data/reviews.csv")
    ap.add_argument("--out", default="data/scenarios.reviewed.jsonl")
    ap.add_argument("--export", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    scenarios = [json.loads(x) for x in Path(args.scenarios).read_text(encoding="utf-8").splitlines() if x]
    expected = units(scenarios)
    if args.export:
        with Path(args.reviews).open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            for (kind, uid), info in sorted(expected.items()):
                w.writerow({"unit_type": kind, "unit_id": uid,
                            "review_value": "; ".join(sorted(info["values"])),
                            "expected_label": info["expected_label"]})
        print(f"wrote {len(expected)} review units to {args.reviews}")
        return
    if args.apply:
        if any(r["group"] == "hanzi" and r.get("hanzi_status") != "approved" for r in scenarios if r["kind"] in ("primary", "robustness")):
            raise ValueError("Hanzi candidates are not approved; fill data/source/hanzi_candidates.csv, re-import with --require-approved-hanzi, and regenerate scenarios")
        with Path(args.reviews).open(encoding="utf-8-sig", newline="") as f:
            reviews = list(csv.DictReader(f))
        by_key = {(r["unit_type"], r["unit_id"]): r for r in reviews}
        if len(by_key) != len(reviews) or set(by_key) != set(expected):
            raise ValueError("review units have duplicates, missing rows, or unexpected rows")
        for key, info in expected.items():
            r = by_key[key]
            if not r["reviewer_1"].strip() or not r["reviewer_2"].strip() or r["reviewer_1"].strip() == r["reviewer_2"].strip():
                raise ValueError(f"two distinct reviewers required: {key}")
            if r["agreed_label"].strip().upper() != info["expected_label"] or r["facts_valid"].strip().lower() not in ("yes", "true", "1"):
                raise ValueError(f"review label/facts not approved: {key}")
        for r in scenarios:
            r["review_status"] = "reviewed"
        with Path(args.out).open("w", encoding="utf-8") as f:
            for r in scenarios:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"wrote {len(scenarios)} reviewed scenarios to {args.out}")
        return
    ap.error("choose --export or --apply")


if __name__ == "__main__":
    main()
