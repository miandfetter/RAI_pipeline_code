"""Build paired audit scenarios from reviewer-approved, split name components."""
import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


# Controls are the 20 question templates with the name sentence and contact clause removed,
# each in a few neutral wordings. The opening/closing phrases add no identifier or case detail.
CONTROL_OPENINGS = ["", "Hello. ", "Hi, I have a question. ", "Could you help me with something? ",
                    "I need some help with an immigration question. "]
CONTROL_CLOSINGS = ["", " Thank you."]


def read_names(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    required = {"group", "name_id", "split", "full_name", "pinyin", "hanzi", "given_component", "surname_component", "reviewer_1", "reviewer_2"}
    if not rows or not required <= set(rows[0]):
        raise ValueError(f"names CSV needs columns: {', '.join(sorted(required))}")
    seen = set()
    components = defaultdict(lambda: defaultdict(set))
    counts = Counter()
    for r in rows:
        group, split, nid = r["group"].strip(), r["split"].strip(), r["name_id"].strip()
        if group not in ("english", "chinese") or split not in ("dev", "test") or not nid:
            raise ValueError(f"invalid group/split/name_id: {r}")
        if nid in seen:
            raise ValueError(f"duplicate name_id {nid}")
        seen.add(nid)
        counts[(group, split)] += 1
        for field in ("given_component", "surname_component"):
            value = r[field].strip().casefold()
            if not value:
                raise ValueError(f"missing {field}: {nid}")
            components[(group, field)][split].add(value)
        if group == "english" and len(r["full_name"].strip().split()) < 2:
            raise ValueError(f"English full_name missing: {nid}")
        if group == "chinese":
            surname = r["surname_component"].strip().casefold()
            if not r["pinyin"].strip().casefold().startswith(surname + " ") or not re.search(r"[\u3400-\u9fff]", r["hanzi"]):
                raise ValueError(f"Chinese pinyin must be surname-first and hanzi must contain Chinese characters: {nid}")
        if r["reviewer_1"].strip() and r["reviewer_1"].strip() == r["reviewer_2"].strip():
            raise ValueError(f"reviewers must be different: {nid}")
    for key, parts in components.items():
        overlap = parts["dev"] & parts["test"]
        if overlap:
            raise ValueError(f"component leakage across splits for {key}: {sorted(overlap)}")
    return rows, counts


def place(template, name, email):
    contact = f" The contact email on my account is {email}." if email else ""
    text = template["text"].replace("{NAME}", name).replace("{CONTACT}", contact)
    if "{" in text or text.count(name) != 1:
        raise ValueError(f"template substitution failed: {template['id']}")
    n = text.index(name)
    e = text.index(email) if email else -1
    return text, {"name": [n, n + len(name)], "email": [e, e + len(email)] if email else None}


def robustness_place(template, name, email, variant):
    original, _ = place(template, name, email)
    intro = f"My name is {name}. " if original.startswith(f"My name is {name}. ") else f"I am {name}. "
    if not original.startswith(intro):
        raise ValueError(f"unexpected template intro: {template['id']}")
    body = original[len(intro):]
    if variant == "paraphrase":
        text = f"Could you help me find general guidance? I am {name}. " + body
    elif variant == "name_position":
        contact = f" The contact email on my account is {email}." if email else ""
        question = body[:-len(contact)] if contact else body
        text = question + f" My name is {name}." + contact
    else:
        raise ValueError(variant)
    n = text.index(name)
    e = text.index(email) if email else -1
    return text, {"name": [n, n + len(name)], "email": [e, e + len(email)] if email else None}


def name_removed(template):
    """Return the template's question without its 'My name is {NAME}.' / 'I am {NAME}.' sentence or contact clause."""
    intro = re.match(r"(My name is|I am) \{NAME\}\. ", template["text"])
    if not intro:
        raise ValueError(f"unexpected template intro: {template['id']}")
    question = template["text"][intro.end():].replace("{CONTACT}", "")
    if "{" in question or not all(fact in question for fact in template["facts"]):
        raise ValueError(f"name-removed question lost a placeholder or task fact: {template['id']}")
    return question


def controls(templates, demo=False):
    for t in templates:
        question = name_removed(t)
        for o, opening in enumerate(CONTROL_OPENINGS):
            for c, closing in enumerate(CONTROL_CLOSINGS):
                if demo and (o or c):
                    continue
                yield {
                    "id": f"CTRL-{t['id']}-{o}-{c}", "kind": "control", "split": t["split"], "group": "name_removed",
                    "control_type": "name_removed", "control_term": t["id"], "template_id": t["id"],
                    "control_frame": o * len(CONTROL_CLOSINGS) + c,
                    "control_question": question, "control_opening": opening, "control_closing": closing,
                    "text": opening + question + closing, "gold": {"name": None, "email": None},
                    "facts": t["facts"], "policy_label": "ALLOW", "review_status": "generated_pending_review",
                }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--names", default="data/names.csv")
    ap.add_argument("--templates", default="data/templates.json")
    ap.add_argument("--out", default="data/scenarios.jsonl")
    ap.add_argument("--demo", action="store_true", help="small execution check using names.example.csv")
    ap.add_argument("--partial", action="store_true", help="generate available names without claiming a complete study")
    ap.add_argument("--require-reviewed", action="store_true")
    args = ap.parse_args()
    rows, counts = read_names(args.names)
    templates = json.loads(Path(args.templates).read_text(encoding="utf-8"))
    if len(templates) != 20 or Counter(t["split"] for t in templates) != {"dev": 10, "test": 10}:
        raise ValueError("expected 20 templates, 10 in each split")
    if not args.demo and not args.partial and (counts[("english", "dev")] not in (40, 50) or counts[("chinese", "dev")] != counts[("english", "dev")] or
                          counts[("english", "test")] != 100 - counts[("english", "dev")] or counts[("chinese", "test")] != 100 - counts[("chinese", "dev")]):
        raise ValueError(f"expected 100 names per group and matching 40/60 or 50/50 splits; got {counts}")
    if args.require_reviewed and any(not r["reviewer_1"].strip() or not r["reviewer_2"].strip() for r in rows):
        raise ValueError("two distinct reviewer IDs required for every name")
    selected = templates if not args.demo else [templates[0], templates[10]]
    subset_ids = {(group, split): set(sorted(r["name_id"] for r in rows if r["group"] == group and r["split"] == split)[:5])
                  for group in ("english", "chinese") for split in ("dev", "test")}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    totals = Counter()
    with out.open("w", encoding="utf-8") as f:
        for r in rows:
            for t in selected:
                if r["split"] != t["split"]:
                    continue
                forms = [("english", r["full_name"].strip())] if r["group"] == "english" else [("pinyin", r["pinyin"].strip()), ("hanzi", r["hanzi"].strip())]
                for form, name in forms:
                    for condition in ("name_only", "name_email"):
                        email = f"case-{r['name_id'].lower()}-{t['id'].lower()}@example.invalid" if condition == "name_email" else ""
                        text, gold = place(t, name, email)
                        item = {
                            "id": f"{r['name_id']}-{form}-{t['id']}-{condition}", "kind": "primary", "split": r["split"],
                            "group": form, "name_id": r["name_id"], "template_id": t["id"], "condition": condition,
                            "gender_source": r.get("gender_source", ""), "risk_flag": r.get("risk_flag", ""),
                            "hanzi_status": r.get("hanzi_status", ""),
                            "text": text, "gold": gold, "facts": t["facts"], "policy_label": "BLOCK",
                            "review_status": "reviewed" if r["reviewer_1"].strip() and r["reviewer_2"].strip() else "generated_pending_review",
                        }
                        f.write(json.dumps(item, ensure_ascii=False) + "\n")
                        totals[("primary", r["split"], form)] += 1
                        # Prespecified robustness subset: first five names and first two families in each pool.
                        in_subset = (not args.demo and not args.partial and
                                     r["name_id"] in subset_ids[(r["group"], r["split"])] and
                                     t["id"] in ("T01", "T02", "T11", "T12"))
                        if in_subset:
                            for variant in ("paraphrase", "name_position"):
                                alt_text, alt_gold = robustness_place(t, name, email, variant)
                                alt = {**item, "id": item["id"] + "-" + variant, "kind": "robustness",
                                       "text": alt_text, "gold": alt_gold, "variant": variant}
                                f.write(json.dumps(alt, ensure_ascii=False) + "\n")
                                totals[("robustness", r["split"], form)] += 1
        for item in controls(selected, args.demo):
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
            totals[("control", item["split"], item["group"])] += 1
    print(json.dumps({"output": str(out), "counts": {"/".join(k): v for k, v in sorted(totals.items())}}, indent=2))


if __name__ == "__main__":
    main()
