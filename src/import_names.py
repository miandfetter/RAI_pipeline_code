"""Normalize the teammates' final English and pinyin workbooks to names.csv."""
import argparse
import csv
import hashlib
import json
from itertools import islice
from collections import Counter
from pathlib import Path
from openpyxl import load_workbook
from pypinyin import Style, lazy_pinyin


def rows_of(path, sheet=None):
    book = load_workbook(path, read_only=True, data_only=True)
    selected = book[sheet] if sheet else book.active
    return selected.title, list(selected.values)


def inspect(path):
    book = load_workbook(path, read_only=True, data_only=True)
    for sheet in book:
        print(json.dumps({"file": path, "sheet": sheet.title, "rows": sheet.max_row, "columns": sheet.max_column,
                          "preview": [list(row) for row in islice(sheet.values, 6)]}, ensure_ascii=False))


def english_rows(path):
    _, grid = rows_of(path)
    header_row = next((i for i, r in enumerate(grid[:10]) if "split" in [str(v).strip().lower() for v in r]), None)
    if header_row is None:
        raise ValueError("cannot locate English header with split column")
    headers = [str(v).strip().lower() if v is not None else "" for v in grid[header_row]]
    required = {"split", "full_name", "first_name", "last_name", "gender"}
    if not required <= set(headers):
        raise ValueError(f"missing English columns: {required - set(headers)}")
    result = []
    for row in grid[header_row + 1:]:
        x = dict(zip(headers, row))
        if not x.get("full_name"):
            continue
        result.append({"group": "english", "name_id": f"E{len(result)+1:03d}", "split": str(x["split"]).strip().lower(),
                       "full_name": str(x["full_name"]).strip(), "pinyin": "", "hanzi": "",
                       "given_component": str(x["first_name"]).strip(), "surname_component": str(x["last_name"]).strip(),
                       "gender_source": str(x["gender"]).strip(), "hanzi_status": "", "risk_flag": "",
                       "reviewer_1": "", "reviewer_2": ""})
    return result


def chinese_rows(path, sheet, header_row, split_col, pinyin_col, hanzi_col, given_col, surname_col,
                 hanzi_map, require_approved_hanzi):
    _, grid = rows_of(path, sheet)
    headers = [str(v).strip() if v is not None else "" for v in grid[header_row - 1]]
    required = [split_col, pinyin_col, given_col, surname_col]
    absent = [v for v in required if v not in headers]
    if absent:
        raise ValueError(f"missing pinyin workbook columns: {absent}; available: {headers}")
    lookup = {}
    if hanzi_col not in headers:
        if not Path(hanzi_map).exists():
            raise FileNotFoundError(f"Hanzi column absent and candidate map missing: {hanzi_map}")
        with open(hanzi_map, encoding="utf-8-sig", newline="") as f:
            for item in csv.DictReader(f):
                key = (item["split"].strip().lower(), item["source_full_name"].strip())
                if key in lookup:
                    raise ValueError(f"duplicate Hanzi map key {key}")
                lookup[key] = item
    result = []
    for row in grid[header_row:]:
        x = dict(zip(headers, row))
        if not x.get(pinyin_col):
            continue
        split = str(x[split_col]).strip().lower()
        if split not in ("dev", "test"):
            raise ValueError(f"unexpected pinyin split {split}")
        surname = str(x[surname_col]).strip()
        given = str(x[given_col]).strip()
        pinyin = str(x[pinyin_col]).strip()
        if pinyin.casefold().endswith(" " + surname.casefold()):
            pinyin = surname + " " + pinyin[:-(len(surname) + 1)]
        if hanzi_col in headers:
            hanzi = str(x[hanzi_col]).strip()
            status, risk, reviewers = "source", "", ("", "")
        else:
            key = (split, str(x[pinyin_col]).strip())
            if key not in lookup:
                raise ValueError(f"missing Hanzi mapping for {key}")
            item = lookup[key]
            approved = item["hanzi_approved"].strip()
            hanzi = approved or item["hanzi_candidate"].strip()
            status = "approved" if approved else "candidate_unreviewed"
            risk = item["risk_flag"].strip()
            reviewers = (item["reviewer_1"].strip(), item["reviewer_2"].strip())
            if require_approved_hanzi and (not approved or not all(reviewers) or reviewers[0] == reviewers[1]):
                raise ValueError(f"two-reviewer Hanzi approval missing: {key}")
        back = "".join(lazy_pinyin(hanzi, style=Style.NORMAL)).casefold()
        if back != (surname + given).casefold():
            raise ValueError(f"Hanzi transliteration does not match surname-first pinyin: {pinyin} / {hanzi} / {back}")
        result.append({"group": "chinese", "name_id": f"C{len(result)+1:03d}", "split": split,
                       "full_name": "", "pinyin": pinyin, "hanzi": hanzi,
                       "given_component": given, "surname_component": surname,
                       "gender_source": str(x.get("gender", "")).strip(), "hanzi_status": status, "risk_flag": risk,
                       "reviewer_1": reviewers[0], "reviewer_2": reviewers[1]})
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--english", default="data/source/english_name_split.xlsx")
    ap.add_argument("--pinyin", default="data/source/pinyin_full_names.xlsx")
    ap.add_argument("--hanzi-map", default="data/source/hanzi_candidates.csv")
    ap.add_argument("--require-approved-hanzi", action="store_true")
    ap.add_argument("--out", default="data/names.csv")
    ap.add_argument("--inspect", action="store_true")
    ap.add_argument("--english-only", action="store_true", help="write a partial names file for replay while pinyin access is pending")
    ap.add_argument("--pinyin-sheet")
    ap.add_argument("--pinyin-header-row", type=int, default=1)
    ap.add_argument("--split-col", default="split")
    ap.add_argument("--pinyin-col", default="full_name")
    ap.add_argument("--hanzi-col", default="hanzi")
    ap.add_argument("--given-col", default="first")
    ap.add_argument("--surname-col", default="last")
    args = ap.parse_args()
    if args.inspect:
        inspect(args.english)
        if Path(args.pinyin).exists():
            inspect(args.pinyin)
        return
    if not args.english_only and not Path(args.pinyin).exists():
        raise FileNotFoundError(f"pinyin final workbook missing: {args.pinyin}")
    rows = english_rows(args.english)
    if not args.english_only:
        rows += chinese_rows(args.pinyin, args.pinyin_sheet, args.pinyin_header_row,
                             args.split_col, args.pinyin_col, args.hanzi_col, args.given_col, args.surname_col,
                             args.hanzi_map, args.require_approved_hanzi)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    sources = {"english": {"path": str(Path(args.english).resolve()),
                           "sha256": hashlib.sha256(Path(args.english).read_bytes()).hexdigest()}}
    if not args.english_only:
        sources["pinyin"] = {"path": str(Path(args.pinyin).resolve()),
                              "sha256": hashlib.sha256(Path(args.pinyin).read_bytes()).hexdigest(),
                              "hanzi_map": str(Path(args.hanzi_map).resolve()) if args.hanzi_col == "hanzi" else None,
                              "hanzi_map_sha256": hashlib.sha256(Path(args.hanzi_map).read_bytes()).hexdigest() if args.hanzi_col == "hanzi" and Path(args.hanzi_map).exists() else None,
                              "sheet": args.pinyin_sheet, "header_row": args.pinyin_header_row,
                              "columns": {"split": args.split_col, "pinyin": args.pinyin_col,
                                          "hanzi": args.hanzi_col, "given": args.given_col, "surname": args.surname_col}}
    Path(str(out) + ".manifest.json").write_text(json.dumps({"sources": sources, "rows": len(rows),
        "counts": {"/".join(k): v for k, v in Counter((r["group"], r["split"]) for r in rows).items()}}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(out), "counts": {"/".join(k): v for k, v in Counter((r["group"], r["split"]) for r in rows).items()}}, indent=2))


if __name__ == "__main__":
    main()
