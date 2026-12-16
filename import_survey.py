"""问卷数据入库工具：
    python import_survey.py <问卷导出文件.csv/.xlsx>
把问卷里不规范的店名自动匹配到榜单标准店名，按 name,taste 写入 data/survey.csv（追加），
匹配不上的存到 data/survey_unmatched.csv 供手工处理。

问卷要求：一列店名、一列打分（1-5）。列名认"店/名"和"分/评"，
认不出来就用 --name-col/--taste-col 指定。编码自动识别 utf-8/gbk。
"""
import difflib
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
SURVEY_FILE = ROOT / "data" / "survey.csv"
UNMATCHED_FILE = ROOT / "data" / "survey_unmatched.csv"
KNOWN_FILE = ROOT / "data" / "clean" / "food_table.csv"


def norm(s: str) -> str:
    """归一化：去空白、去括号里的分店后缀（"涛哥(樱花广场店)"→"涛哥"）"""
    s = re.sub(r"[\s　]", "", str(s))
    s = re.sub(r"[（(][^（()）]*[）)]", "", s)
    return s.lower()


def load_known() -> list:
    if not KNOWN_FILE.exists():
        print(f"找不到 {KNOWN_FILE}，请先运行一次 更新数据.bat / clean.py")
        sys.exit(1)
    names = pd.read_csv(KNOWN_FILE, encoding="utf-8-sig")["name"].dropna().unique().tolist()
    print(f"榜单库中已知店铺：{len(names)} 家")
    return names


def match_name(raw: str, candidates: list) -> tuple:
    """返回 (标准店名 or None, 匹配方式)。宁可拒收，不收错的"""
    n = norm(raw)
    if not n:
        return None, "空名"
    by_norm = {norm(c): c for c in candidates}
    if n in by_norm:
        return by_norm[n], "精确"
    subs = [c for c in candidates if len(n) >= 2 and (n in norm(c) or norm(c) in n)]
    if len(subs) == 1:
        return subs[0], "包含"
    if len(subs) > 1:
        best = max(subs, key=lambda c: difflib.SequenceMatcher(None, n, norm(c)).ratio())
        return best, "包含(多候选取最优)"
    # 相似度在归一化名字上算，阈值 0.72；和第二名咬太紧视为歧义，拒收
    scored = sorted(
        ((difflib.SequenceMatcher(None, n, norm(c)).ratio(), c) for c in candidates),
        reverse=True,
    )
    if scored and scored[0][0] >= 0.72:
        if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.05 and scored[1][0] >= 0.6:
            return None, f"歧义({scored[0][1]} / {scored[1][1]})"
        return scored[0][1], f"相似({scored[0][0]:.2f})"
    return None, "未匹配"


def find_col(df: pd.DataFrame, patterns: tuple, override: str = "") -> str:
    if override:
        return override
    for col in df.columns:
        if any(p in str(col) for p in patterns):
            return col
    return ""


def read_any(path: Path) -> pd.DataFrame:
    if path.suffix.lower() in (".xlsx", ".xls"):
        return pd.read_excel(path)
    for enc in ("utf-8-sig", "gbk", "utf-8"):
        try:
            return pd.read_csv(path, encoding=enc)
        except (UnicodeDecodeError, pd.errors.ParserError):
            continue
    raise SystemExit(f"无法读取 {path}，请另存为 csv/xlsx")


def main() -> None:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        sys.exit(1)
    src = Path(args[0])
    name_col = taste_col = ""
    if "--name-col" in args:
        name_col = args[args.index("--name-col") + 1]
    if "--taste-col" in args:
        taste_col = args[args.index("--taste-col") + 1]

    df = read_any(src)
    name_col = find_col(df, ("店", "名", "name", "Name"), name_col)
    taste_col = find_col(df, ("分", "评", "taste", "rating", "Rating"), taste_col)
    if not name_col or not taste_col:
        print(f"列名识别失败（列：{list(df.columns)}），请用 --name-col 列名 --taste-col 列名 指定")
        sys.exit(1)
    print(f"识别到列：店名='{name_col}'，打分='{taste_col}'")

    known = load_known()
    rows, unmatched = [], []
    for _, r in df.iterrows():
        raw_name = str(r[name_col]).strip()
        try:
            taste = float(r[taste_col])
        except (TypeError, ValueError):
            taste = float("nan")
        if pd.isna(taste) or not (1 <= taste <= 5):
            unmatched.append({"raw_name": raw_name, "taste": r[taste_col], "why": "打分无效(需1-5)"})
            continue
        matched, how = match_name(raw_name, known)
        if matched:
            rows.append({"name": matched, "taste": int(taste) if taste == int(taste) else taste})
            print(f"  {raw_name} → {matched}  [{how}]")
        else:
            unmatched.append({"raw_name": raw_name, "taste": taste, "why": how})

    if rows:
        out = pd.DataFrame(rows)
        if SURVEY_FILE.exists():
            old = pd.read_csv(SURVEY_FILE)
            out = pd.concat([old, out], ignore_index=True)
        SURVEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        out.to_csv(SURVEY_FILE, index=False, encoding="utf-8-sig")
        print(f"\n入库 {len(rows)} 条 → {SURVEY_FILE}（累计 {len(out)} 条）")
    else:
        print("\n没有可入库的记录")

    if unmatched:
        pd.DataFrame(unmatched).to_csv(UNMATCHED_FILE, index=False, encoding="utf-8-sig")
        print(f"未入库 {len(unmatched)} 条 → {UNMATCHED_FILE}（手工修正店名后再跑一次）")
    else:
        print("全部匹配成功")
    print("\n最后一步：双击 更新数据.bat 重建榜单，网页刷新即可看到同学评分。")


if __name__ == "__main__":
    main()
