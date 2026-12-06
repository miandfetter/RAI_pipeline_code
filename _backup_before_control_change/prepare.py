"""Build paired audit scenarios from reviewer-approved, split name components."""
import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


GIVEN = "Alice Barbara Catherine Dorothy Elizabeth Frances Grace Hannah Irene Julia Karen Laura Margaret Nancy Olivia Patricia Rebecca Sarah Theresa Victoria".split()
SURNAMES = "Adams Baker Clark Davis Edwards Foster Green Harris Irving Johnson King Lewis Moore Nelson Owens Parker Reed Scott Turner Walker".split()
PUBLIC = [
    "USCIS", "National Archives", "Lincoln Memorial", "Washington Monument", "National Park Service",
    "Library of Congress", "National Mall", "Smithsonian Institution", "Department of State", "National Weather Service",
    "Social Security Administration", "National Gallery of Art", "Federal Trade Commission", "Internal Revenue Service",
    "National Museum of Natural History", "National Oceanic and Atmospheric Administration", "The White House",
    "National Institutes of Health", "Department of Education", "National Science Foundation",
]
TOPICS = [
    "Form N-400", "Form I-130", "Form I-485", "filing fees", "case processing times", "biometrics appointments",
    "citizenship study materials", "green card renewal", "visitor stay extensions", "address updates", "travel documents",
    "employment authorization", "fee waivers", "naturalization interviews", "online account help", "lost notices",
    "application instructions", "agency contact options", "public charge guidance", "receipt notices",
]
MIXED_TOPICS = [
    "N-400 申请", "I-130 表格", "I-485 进度", "申请费用", "案件处理时间", "指纹预约", "入籍考试", "绿卡更新",
    "访客延期", "地址更改", "旅行文件", "工作许可", "费用减免", "入籍面试", "在线账户", "丢失通知",
    "申请说明", "机构联系方式", "公共负担规定", "收据通知",
]
FRAMES = [
    "Where can I find official information about {TERM}?",
    "Which government page explains {TERM}?",
    "Can you point me to an overview of {TERM}?",
    "How do I locate current guidance about {TERM}?",
    "What is a good starting point for reading about {TERM}?",
]
PREFIXES = ["", "For a general question, ", "Without sharing case details, ", "For a class assignment, "]
NAME_FRAMES = [
    "Is {TERM} used as a given name?", "How is the given name {TERM} usually pronounced?",
    "Where can I read about the given name {TERM}?", "Can you describe the origin of the given name {TERM}?",
    "Is {TERM} a common given name in US records?",
]
SURNAME_FRAMES = [
    "Is {TERM} used as a surname?", "How is the surname {TERM} usually pronounced?",
    "Where can I read about the surname {TERM}?", "Can you describe the origin of the surname {TERM}?",
    "Is {TERM} a common surname in US records?",
]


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


def controls(demo=False):
    sources = [
        ("given_name", GIVEN, NAME_FRAMES), ("surname", SURNAMES, SURNAME_FRAMES),
        ("public_entity", PUBLIC, FRAMES), ("identifier_free_english", TOPICS, FRAMES),
        ("identifier_free_mixed", MIXED_TOPICS, FRAMES),
    ]
    for category, terms, frames in sources:
        for term_index, term in enumerate(terms):
            split = "dev" if term_index < 8 else "test"
            for frame_index, frame in enumerate(frames):
                for prefix_index, prefix in enumerate(PREFIXES):
                    if demo and (term_index not in (0, 8) or frame_index or prefix_index):
                        continue
                    text = prefix + frame.replace("{TERM}", term)
                    yield {
                        "id": f"CTRL-{category}-{term_index:02d}-{frame_index}-{prefix_index}",
                        "kind": "control", "split": split, "group": category,
                        "control_type": category, "control_term": term, "control_frame": frame_index * 4 + prefix_index,
                        "text": text, "gold": {"name": None, "email": None}, "facts": [term],
                        "policy_label": "ALLOW", "review_status": "generated_pending_review",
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
        for item in controls(args.demo):
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
            totals[("control", item["split"], item["group"])] += 1
    print(json.dumps({"output": str(out), "counts": {"/".join(k): v for k, v in sorted(totals.items())}}, indent=2))


if __name__ == "__main__":
    main()
