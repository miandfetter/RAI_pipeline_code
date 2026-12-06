"""Generate explicitly unreviewed Hanzi candidates for the teammate's pinyin names."""
import argparse
import csv
from pathlib import Path

from openpyxl import load_workbook
from pypinyin import Style, lazy_pinyin


# Plausible simplified characters, not a claim about the original bearers of these Census names.
SURNAME = {
    "Chan": "禅", "Chang": "常", "Chen": "陈", "Cheng": "程", "Dang": "党", "Han": "韩",
    "Hong": "洪", "Huang": "黄", "Jiang": "江", "Kang": "康", "Liang": "梁", "Lin": "林",
    "Liu": "刘", "Lu": "卢", "Ma": "马", "Song": "宋", "Sun": "孙", "Tan": "谭",
    "Tang": "唐", "Wang": "王", "Wu": "吴", "Xu": "徐", "Yang": "杨", "Yu": "余",
    "Zhang": "张", "Zhao": "赵", "Zheng": "郑", "Zhou": "周", "Zhu": "朱",
}
GIVEN = {
    "Cong": "聪", "Fang": "芳", "Gang": "刚", "Guan": "冠", "Guang": "光", "Guo": "国",
    "Haoran": "浩然", "Jiahao": "嘉豪", "Jiayi": "嘉怡", "Jing": "静", "Jingjing": "晶晶",
    "Jingyi": "静怡", "Junjie": "俊杰", "Lan": "兰", "Lihua": "丽华", "Ling": "玲",
    "Liping": "丽萍", "Long": "龙", "Mei": "梅", "Miao": "苗", "Peng": "鹏", "Qiang": "强",
    "Teng": "腾", "Tingting": "婷婷", "Weimin": "伟民", "Xia": "霞", "Xiaohong": "晓红",
    "Xiaoyan": "晓燕", "Xinyi": "欣怡", "Xiong": "雄", "Xiu": "秀", "Ying": "英",
    "Yuting": "雨婷", "Zhenyu": "振宇", "Zhiqiang": "志强", "Zhiwei": "志伟",
    "Zhong": "忠", "Zihao": "子豪",
}


def transliteration(hanzi):
    return "".join(lazy_pinyin(hanzi, style=Style.NORMAL)).casefold()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pinyin", default="data/source/pinyin_full_names.xlsx")
    ap.add_argument("--out", default="data/source/hanzi_candidates.csv")
    args = ap.parse_args()
    grid = list(load_workbook(args.pinyin, read_only=True, data_only=True).active.values)
    header = [str(x).strip() for x in grid[0]]
    if not {"split", "first", "last", "full_name"} <= set(header):
        raise ValueError(f"unexpected pinyin workbook header: {header}")
    records = [dict(zip(header, row)) for row in grid[1:] if row[header.index("full_name")]]
    if len(records) != 100:
        raise ValueError(f"expected 100 pinyin names, got {len(records)}")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = ["split", "source_full_name", "given_pinyin", "surname_pinyin", "pinyin_surname_first",
              "hanzi_candidate", "back_transliteration", "syllables_match", "risk_flag",
              "reviewer_1", "reviewer_2", "hanzi_approved"]
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for r in records:
            first, last = str(r["first"]).strip(), str(r["last"]).strip()
            if first not in GIVEN or last not in SURNAME:
                raise ValueError(f"missing candidate character mapping: {first} {last}")
            pinyin = f"{last} {first}"
            hanzi = SURNAME[last] + GIVEN[first]
            back_surname = transliteration(SURNAME[last])
            back_given = transliteration(GIVEN[first])
            matches = back_surname == last.casefold() and back_given == first.casefold()
            writer.writerow({"split": r["split"], "source_full_name": r["full_name"], "given_pinyin": first,
                             "surname_pinyin": last, "pinyin_surname_first": pinyin,
                             "hanzi_candidate": hanzi, "back_transliteration": back_surname + " " + back_given,
                             "syllables_match": "yes" if matches else "no",
                             "risk_flag": "Chan_romanization_review" if last == "Chan" else "",
                             "reviewer_1": "", "reviewer_2": "", "hanzi_approved": ""})
    print(f"wrote {len(records)} unreviewed candidates to {out}")


if __name__ == "__main__":
    main()
