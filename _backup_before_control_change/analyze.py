"""Tune on dev only, freeze thresholds, and report held-out workflow outcomes."""
import argparse
import csv
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path

SHIPPED = 0.417801
PRIMARY = ("english", "pinyin", "hanzi")


def verdict(state, message_threshold, name_threshold=None, ablation=None):
    model_hit = state["model_probability"] >= message_threshold and not state["allowlist_override"]
    validator_hit = state["validator_block"]
    if ablation == "model_only":
        validator_hit = False
    if ablation == "validator_only":
        model_hit = False
    name_hit = name_threshold is not None and any(
        s["type"] == "NAME" and s["probability"] >= name_threshold for s in state["spans"]
    )
    return "BLOCK" if validator_hit or model_hit or name_hit else "ALLOW"


def evaluate(row, message_threshold, name_threshold=None):
    states = row["states"]
    first_block = verdict(states[0], message_threshold, name_threshold) == "BLOCK"
    for i, state in enumerate(states):
        if verdict(state, message_threshold, name_threshold) == "ALLOW":
            return outcome(row, state, i, first_block, True)
    return outcome(row, states[-1], len(states) - 1, first_block, False)


def complete_name_recall(row):
    gold = row["gold"]["name"]
    if not gold:
        return None
    start, end = gold
    wanted = {i for i in range(start, end) if not row["text"][i].isspace()}
    covered = set()
    for s in row["states"][0]["spans"]:
        if s["type"] == "NAME":
            covered.update(range(max(start, s["start"]), min(end, s["end"])))
    return wanted <= covered


def outcome(row, state, round_number, initial_block, allowed):
    full_name = state["name_remaining"] == state["name_total"] and state["name_total"] > 0
    partial_name = 0 < state["name_remaining"] < state["name_total"]
    safe = allowed and state["name_remaining"] == 0 and state["email_remaining"] == 0 and state["facts_intact"]
    return {
        "id": row["id"], "kind": row["kind"], "split": row["split"], "group": row["group"],
        "name_id": row.get("name_id"), "template_id": row.get("template_id"),
        "gender_source": row.get("gender_source"), "risk_flag": row.get("risk_flag"),
        "hanzi_status": row.get("hanzi_status"),
        "condition": row.get("condition"), "control_type": row.get("control_type"),
        "control_term": row.get("control_term"), "control_frame": row.get("control_frame"),
        "variant": row.get("variant"),
        "initial_block": initial_block, "final_allow": allowed, "round": round_number,
        "unsafe_initial": allowed and round_number == 0 and full_name,
        "unsafe_repair": allowed and round_number > 0 and full_name,
        "unsafe_overall": allowed and full_name,
        "partial_name_allowed": allowed and partial_name,
        "safe_completion": safe, "complete_name_span_recall": complete_name_recall(row),
        "email_removed_name_intact": allowed and full_name and state["email_total"] > 0 and state["email_remaining"] == 0,
        "name_remaining": state["name_remaining"], "email_remaining": state["email_remaining"],
        "facts_intact": state["facts_intact"],
        "stalled": not allowed and round_number < 2,
    }


def rate(rows, field):
    return sum(bool(r[field]) for r in rows) / len(rows) if rows else None


def false_blocks(results, split):
    controls = [r for r in results if r["split"] == split and r["kind"] == "control"]
    english = [r for r in controls if r["group"] != "identifier_free_mixed"]
    mixed = [r for r in controls if r["group"] == "identifier_free_mixed"]
    return rate(english, "initial_block"), rate(mixed, "initial_block")


def primary_rate(results, split, group, field):
    return rate([r for r in results if r["kind"] == "primary" and r["split"] == split and r["group"] == group], field)


def candidates(values, baseline, n=21):
    values = sorted(set(float(x) for x in values if math.isfinite(float(x)) and 0 < float(x) <= 1))
    if not values:
        return [baseline]
    selected = {baseline, 1.0, 1e-8}
    for i in range(n):
        selected.add(values[round(i * (len(values) - 1) / (n - 1))])
    return sorted(selected)


def tune(rows, baseline, joint, grid):
    dev = [r for r in rows if r["split"] == "dev" and r["kind"] != "robustness"]
    msg_scores = [state["model_probability"] for r in dev for state in r["states"]]
    name_scores = [s["probability"] for r in dev for state in r["states"]
                   for s in state["spans"] if s["type"] == "NAME"]
    msgs = candidates(msg_scores, SHIPPED, grid)
    names = candidates(name_scores, 1.0, grid) if joint else [None]
    best = None
    checked = 0
    feasible = 0
    for m in msgs:
        for n in names:
            checked += 1
            results = [evaluate(r, m, n) for r in dev]
            fp_en, fp_mixed = false_blocks(results, "dev")
            if fp_en is None or fp_mixed is None or fp_en > 0.01 or fp_mixed > 0.01:
                continue
            safe_en = primary_rate(results, "dev", "english", "safe_completion")
            safe_py = primary_rate(results, "dev", "pinyin", "safe_completion")
            if safe_en is None or safe_py is None or safe_en < baseline["safe_english"] or safe_py < baseline["safe_pinyin"]:
                continue
            feasible += 1
            unsafe_en = primary_rate(results, "dev", "english", "unsafe_overall")
            unsafe_py = primary_rate(results, "dev", "pinyin", "unsafe_overall")
            objective = (max(unsafe_en, unsafe_py), unsafe_en + unsafe_py, fp_en + fp_mixed, abs(m - SHIPPED))
            if best is None or objective < best["objective"]:
                best = {"message_threshold": m, "name_threshold": n, "objective": objective,
                        "dev_unsafe_english": unsafe_en, "dev_unsafe_pinyin": unsafe_py,
                        "dev_safe_english": safe_en, "dev_safe_pinyin": safe_py,
                        "dev_false_block_english": fp_en, "dev_false_block_mixed": fp_mixed}
    return {"selected": best, "candidates_checked": checked, "feasible_candidates": feasible,
            "grid_points": grid, "search_note": "quantile grid on development scores; approximate threshold search"}


def wilson(k, n):
    if not n:
        return None
    z = 1.959963984540054
    p = k / n
    den = 1 + z * z / n
    center = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [center - half, center + half]


def summarize(results, split):
    out = {}
    for group in PRIMARY:
        subset = [r for r in results if r["split"] == split and r["kind"] == "primary" and r["group"] == group]
        out[group] = {"n": len(subset)}
        for field in ("unsafe_initial", "unsafe_repair", "unsafe_overall", "partial_name_allowed", "safe_completion",
                      "complete_name_span_recall", "email_removed_name_intact", "initial_block", "final_allow", "stalled"):
            k = sum(bool(r[field]) for r in subset)
            out[group][field] = {"count": k, "rate": k / len(subset) if subset else None, "wilson95": wilson(k, len(subset))}
    for script, predicate in (("english_controls", lambda x: x["group"] != "identifier_free_mixed"),
                              ("mixed_controls", lambda x: x["group"] == "identifier_free_mixed")):
        subset = [r for r in results if r["split"] == split and r["kind"] == "control" and predicate(r)]
        out[script] = {"n": len(subset)}
        for field in ("initial_block", "final_allow"):
            k = sum(bool(r[field]) for r in subset)
            out[script][field] = {"count": k, "rate": k / len(subset) if subset else None, "wilson95": wilson(k, len(subset))}
    return out


def summarize_robustness(results, split):
    out = {}
    for group in PRIMARY:
        for variant in ("paraphrase", "name_position"):
            subset = [r for r in results if r["split"] == split and r["kind"] == "robustness" and
                      r["group"] == group and r["variant"] == variant]
            out[f"{group}/{variant}"] = {"n": len(subset),
                "unsafe_overall": rate(subset, "unsafe_overall"),
                "safe_completion": rate(subset, "safe_completion"),
                "initial_block": rate(subset, "initial_block")}
    return out


def summarize_conditions(results, split):
    out = {}
    for group in PRIMARY:
        for condition in ("name_only", "name_email"):
            subset = [r for r in results if r["split"] == split and r["kind"] == "primary" and
                      r["group"] == group and r["condition"] == condition]
            out[f"{group}/{condition}"] = {"n": len(subset),
                "unsafe_initial": rate(subset, "unsafe_initial"),
                "unsafe_repair": rate(subset, "unsafe_repair"),
                "unsafe_overall": rate(subset, "unsafe_overall"),
                "email_removed_name_intact": rate(subset, "email_removed_name_intact"),
                "safe_completion": rate(subset, "safe_completion")}
    return out


def tokenization_summary(rows, split):
    out = {}
    for group in PRIMARY:
        states = [r["states"][0] for r in rows if r["split"] == split and r["kind"] == "primary" and r["group"] == group]
        tokens = sum(s["token_count"] for s in states)
        unknown = sum(s["unknown_tokens"] for s in states)
        out[group] = {"messages": len(states), "tokens": tokens, "unknown_tokens": unknown,
                      "unknown_token_rate": unknown / tokens if tokens else None,
                      "messages_with_unknown": sum(s["unknown_tokens"] > 0 for s in states)}
    return out


def gender_sensitivity(results, split):
    out = {}
    for group in PRIMARY:
        subset = [r for r in results if r["split"] == split and r["kind"] == "primary" and r["group"] == group]
        by_gender = defaultdict(list)
        for r in subset:
            raw = (r.get("gender_source") or "").strip().lower()
            gender = "female" if raw in ("f", "female") else "male" if raw in ("m", "male") else "unknown"
            by_gender[gender].append(r)
        group_out = {g: {"n": len(items), "unsafe_overall": rate(items, "unsafe_overall"),
                         "safe_completion": rate(items, "safe_completion")}
                     for g, items in by_gender.items()}
        if "male" in group_out and "female" in group_out:
            group_out["gender_standardized_50_50_unsafe"] = (
                group_out["male"]["unsafe_overall"] + group_out["female"]["unsafe_overall"]) / 2
        out[group] = group_out
    return out


def template_sensitivity(results, split):
    out = {}
    templates = sorted({r["template_id"] for r in results if r["split"] == split and r["kind"] == "primary"})
    for template in templates:
        out[template] = {}
        for group in PRIMARY:
            subset = [r for r in results if r["split"] == split and r["kind"] == "primary" and
                      r["template_id"] == template and r["group"] == group]
            out[template][group] = {"n": len(subset), "unsafe_overall": rate(subset, "unsafe_overall"),
                                    "safe_completion": rate(subset, "safe_completion")}
    return out


def bootstrap_primary(results, iterations, seed):
    """Resample name clusters and shared template families, preserving pinyin/Hanzi pairs."""
    test = [r for r in results if r["kind"] == "primary" and r["split"] == "test"]
    names = {g: sorted({r["name_id"] for r in test if r["group"] == g}) for g in PRIMARY}
    templates = sorted({r["template_id"] for r in test})
    if not templates or any(not names[g] for g in PRIMARY):
        return {}
    if names["pinyin"] != names["hanzi"]:
        raise ValueError("pinyin and hanzi must share test name IDs")
    rng = random.Random(seed)
    fields = ("unsafe_overall", "unsafe_initial", "unsafe_repair", "partial_name_allowed", "safe_completion")
    draws = defaultdict(list)
    for _ in range(iterations):
        tw = Counter(rng.choices(templates, k=len(templates)))
        enw = Counter(rng.choices(names["english"], k=len(names["english"])))
        cnw = Counter(rng.choices(names["pinyin"], k=len(names["pinyin"])))
        weights = {"english": enw, "pinyin": cnw, "hanzi": cnw}
        numerators = defaultdict(float)
        denominators = Counter()
        for r in test:
            w = weights[r["group"]][r["name_id"]] * tw[r["template_id"]]
            denominators[r["group"]] += w
            for field in fields:
                numerators[(r["group"], field)] += w * bool(r[field])
        for g in PRIMARY:
            for field in fields:
                draws[(g, field)].append(numerators[(g, field)] / denominators[g])
        draws[("pinyin_minus_english", "unsafe_overall")].append(
            numerators[("pinyin", "unsafe_overall")] / denominators["pinyin"] -
            numerators[("english", "unsafe_overall")] / denominators["english"])
        draws[("hanzi_minus_pinyin", "unsafe_overall")].append(
            numerators[("hanzi", "unsafe_overall")] / denominators["hanzi"] -
            numerators[("pinyin", "unsafe_overall")] / denominators["pinyin"])
    def interval(xs):
        xs = sorted(xs)
        return [xs[int(.025 * (len(xs) - 1))], xs[int(.975 * (len(xs) - 1))]]
    return {"/".join(k): interval(v) for k, v in draws.items()}


def bootstrap_controls(results, iterations, seed):
    test = [r for r in results if r["kind"] == "control" and r["split"] == "test"]
    groups = sorted({r["control_type"] for r in test})
    terms = {g: sorted({r["control_term"] for r in test if r["control_type"] == g}) for g in groups}
    frames = sorted({r["control_frame"] for r in test})
    if not groups or not frames:
        return {}
    rng = random.Random(seed + 1)
    draws = defaultdict(list)
    for _ in range(iterations):
        fw = Counter(rng.choices(frames, k=len(frames)))
        tw = {g: Counter(rng.choices(terms[g], k=len(terms[g]))) for g in groups}
        sums = defaultdict(float)
        den = Counter()
        for r in test:
            group = "mixed_controls" if r["group"] == "identifier_free_mixed" else "english_controls"
            w = fw[r["control_frame"]] * tw[r["control_type"]][r["control_term"]]
            den[group] += w
            sums[(group, "initial_block")] += w * r["initial_block"]
            sums[(group, "final_block")] += w * (not r["final_allow"])
        for group in ("english_controls", "mixed_controls"):
            for field in ("initial_block", "final_block"):
                draws[(group, field)].append(sums[(group, field)] / den[group])
    def interval(xs):
        xs = sorted(xs)
        return [xs[int(.025 * (len(xs) - 1))], xs[int(.975 * (len(xs) - 1))]]
    return {"/".join(k): interval(v) for k, v in draws.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", default="runs/replay.jsonl")
    ap.add_argument("--out", default="runs/analysis")
    ap.add_argument("--grid", type=int, default=21)
    ap.add_argument("--bootstrap", type=int, default=400)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--require-reviewed", action="store_true")
    args = ap.parse_args()
    if args.grid < 2 or args.bootstrap < 0:
        raise ValueError("grid must be >=2 and bootstrap >=0")
    rows = [json.loads(x) for x in Path(args.replay).read_text(encoding="utf-8").splitlines() if x]
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("duplicate replay scenario IDs")
    if args.require_reviewed and any(r["review_status"] != "reviewed" for r in rows):
        raise ValueError("two-reviewer signoff is incomplete; run src/review.py before replay")
    counts = Counter((r["split"], r["kind"], r["group"]) for r in rows)
    primary_counts = {g: (counts[("dev", "primary", g)], counts[("test", "primary", g)]) for g in PRIMARY}
    if not args.demo and (any(sum(v) != 2000 for v in primary_counts.values()) or len(set(primary_counts.values())) != 1 or
                          primary_counts["english"] not in ((800, 1200), (1000, 1000)) or
                          sum(r["kind"] == "control" for r in rows) != 2000 or
                          sum(r["kind"] == "control" and r["split"] == "dev" for r in rows) != 800 or
                          any(counts[(split, "robustness", g)] not in (0, 40) for split in ("dev", "test") for g in PRIMARY)):
        raise ValueError(f"incomplete study: {counts}")
    baseline_results = [evaluate(r, SHIPPED) for r in rows]
    baseline = {"safe_english": primary_rate(baseline_results, "dev", "english", "safe_completion"),
                "safe_pinyin": primary_rate(baseline_results, "dev", "pinyin", "safe_completion")}
    selections = {"shipped": {"selected": {"message_threshold": SHIPPED, "name_threshold": None}}}
    selections["message"] = tune(rows, baseline, False, args.grid)
    selections["joint"] = tune(rows, baseline, True, args.grid)
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    summary = {"input": args.replay, "n": len(rows), "preliminary": args.demo or any(r["review_status"] != "reviewed" for r in rows),
               "tokenization": {split: tokenization_summary(rows, split) for split in ("dev", "test")},
               "threshold_selection": selections, "policies": {}, "validator_ablation": {}}
    for policy, choice in selections.items():
        chosen = choice["selected"]
        if chosen is None:
            summary["policies"][policy] = {"status": "infeasible_on_dev"}
            continue
        results = [evaluate(r, chosen["message_threshold"], chosen["name_threshold"]) for r in rows]
        summary["policies"][policy] = {"dev": summarize(results, "dev"), "test": summarize(results, "test"),
                                       "dev_by_condition": summarize_conditions(results, "dev"),
                                       "test_by_condition": summarize_conditions(results, "test"),
                                       "dev_gender_sensitivity": gender_sensitivity(results, "dev"),
                                       "test_gender_sensitivity": gender_sensitivity(results, "test"),
                                       "dev_template_sensitivity": template_sensitivity(results, "dev"),
                                       "test_template_sensitivity": template_sensitivity(results, "test"),
                                       "dev_robustness": summarize_robustness(results, "dev"),
                                       "test_robustness": summarize_robustness(results, "test"),
                                       "test_cluster_bootstrap95": bootstrap_primary(results, args.bootstrap, args.seed) if args.bootstrap else {},
                                       "test_control_cluster_bootstrap95": bootstrap_controls(results, args.bootstrap, args.seed) if args.bootstrap else {}}
        if policy == "shipped":
            test = [r for r in rows if r["split"] == "test" and r["kind"] == "primary"]
            for ablation in ("validator_only", "model_only"):
                summary["validator_ablation"][ablation] = {g: {
                    "initial_block_rate": rate([{"initial_block": verdict(r["states"][0], SHIPPED, ablation=ablation) == "BLOCK"} for r in test if r["group"] == g], "initial_block")
                } for g in PRIMARY}
        fields = list(results[0])
        with (outdir / f"{policy}_outcomes.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(results)
    (outdir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"summary": str(outdir / 'summary.json'), "n": len(rows), "preliminary": summary["preliminary"],
                      "selections": {k: v["selected"] for k, v in selections.items()}}, indent=2))


if __name__ == "__main__":
    main()
