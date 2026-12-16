"""问卷数据入库（两段式：先预览对账，确认后再入库）：

第一步  python import_survey.py 问卷文件.csv
        → 生成 data/survey_review.csv 对账单（不动数据库），逐条核对/修改
第二步  python import_survey.py --commit
        → 把审核过的对账单写入 data/survey.csv

对账单列：raw_name（问卷原文）, taste（1-5）, matched_name（标准店名，可改）, way（匹配方式）
- matched_name 改成正确店名即可修正错配；留空 = 该条不入库
- 列名认"店/名"与"分/评"，认不出加 --name-col 列名 --taste-col 列名
"""
import difflib
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
SURVEY_FILE = ROOT / "data" / "survey.csv"
REVIEW_FILE = ROOT / "data" / "survey_review.csv"
UNMATCHED_FILE = ROOT / "data" / "survey_unmatched.csv"
MY_RATINGS_FILE = ROOT / "data" / "my_ratings.csv"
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
    raw = str(raw).strip()
    exact = {c: c for c in candidates}
    if raw in exact:
        return exact[raw], "精确(原文)"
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


def cmd_preview(src: Path, name_col: str, taste_col: str) -> None:
    df = read_any(src)
    name_col = find_col(df, ("店", "名", "name", "Name"), name_col)
    taste_col = find_col(df, ("分", "评", "taste", "rating", "Rating"), taste_col)
    if not name_col or not taste_col:
        print(f"列名识别失败（列：{list(df.columns)}），请用 --name-col 列名 --taste-col 列名 指定")
        sys.exit(1)
    print(f"识别到列：店名='{name_col}'，打分='{taste_col}'")

    known = load_known()
    rows = []
    for _, r in df.iterrows():
        raw_name = str(r[name_col]).strip()
        try:
            taste = float(r[taste_col])
        except (TypeError, ValueError):
            taste = float("nan")
        if pd.isna(taste) or not (1 <= taste <= 5):
            rows.append({"raw_name": raw_name, "taste": r[taste_col], "matched_name": "", "way": "打分无效(需1-5)"})
            print(f"  {raw_name} → [拒收] 打分无效")
            continue
        matched, how = match_name(raw_name, known)
        rows.append({
            "raw_name": raw_name,
            "taste": int(taste) if taste == int(taste) else taste,
            "matched_name": matched or "",
            "way": how,
        })
        print(f"  {raw_name} → {matched or '[待处理]'}  [{how}]")

    out = pd.DataFrame(rows, columns=["raw_name", "taste", "matched_name", "way"])
    REVIEW_FILE.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(REVIEW_FILE, index=False, encoding="utf-8-sig")
    n_ok = int((out["matched_name"] != "").sum())
    print(f"\n对账单已生成：{REVIEW_FILE}")
    print(f"  预匹配 {n_ok} 条，待处理 {len(out) - n_ok} 条")
    print("\n请打开对账单核对：改 matched_name 可修正错配，留空表示不入库。")
    print("确认无误后运行：  python import_survey.py --commit")


def cmd_commit() -> None:
    if not REVIEW_FILE.exists():
        print(f"没有对账单 {REVIEW_FILE}，请先运行第一步（导入问卷文件）")
        sys.exit(1)
    known = load_known()
    by_norm = {norm(c): c for c in known}
    review = pd.read_csv(REVIEW_FILE)
    rows, rejected = [], []
    for _, r in review.iterrows():
        matched = str(r.get("matched_name", "")).strip()
        if matched == "" or matched == "nan":
            rejected.append({"raw_name": r["raw_name"], "taste": r["taste"], "why": "审核留空(不入库)"})
            continue
        canon = by_norm.get(norm(matched))
        if not canon:
            rejected.append({"raw_name": r["raw_name"], "taste": r["taste"], "why": f"店名不在榜单: {matched}"})
            continue
        try:
            taste = float(r["taste"])
        except (TypeError, ValueError):
            taste = float("nan")
        if pd.isna(taste) or not (1 <= taste <= 5):
            rejected.append({"raw_name": r["raw_name"], "taste": r["taste"], "why": "打分无效(需1-5)"})
            continue
        rows.append({"name": canon, "taste": int(taste) if taste == int(taste) else taste})
        print(f"  入库：{r['raw_name']} → {canon} ({taste:g} 分)")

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

    if rejected:
        pd.DataFrame(rejected).to_csv(UNMATCHED_FILE, index=False, encoding="utf-8-sig")
        print(f"未入库 {len(rejected)} 条 → {UNMATCHED_FILE}")
    REVIEW_FILE.unlink()
    print("对账单已归档删除。最后：双击 更新数据.bat 重建榜单。")


def cmd_web(src: Path) -> None:
    """网页"导出我的评分"文件入库：一店一票、覆盖式更新（重复导入不会重复计票）。
    taste=0 表示撤销该店评分。店名来自网页，理论上都是标准名，只收精确匹配。"""
    known = load_known()
    by_norm = {norm(c): c for c in known}
    exact = {c: c for c in known}
    df = read_any(src)
    name_col = find_col(df, ("店", "名", "name", "Name"), "")
    taste_col = find_col(df, ("分", "评", "taste", "rating", "Rating"), "")
    if not name_col or not taste_col:
        print(f"列名识别失败（列：{list(df.columns)}）")
        sys.exit(1)

    mine = {}
    if MY_RATINGS_FILE.exists():
        old = pd.read_csv(MY_RATINGS_FILE)
        for _, r in old.iterrows():
            if pd.notna(r.get("taste")):
                def sget0(col):
                    v = r.get(col)
                    return str(v) if pd.notna(v) and str(v) != "nan" else ""
                mine[str(r["name"])] = {
                    "taste": float(r["taste"]),
                    "env": float(r["env"]) if pd.notna(r.get("env")) else 0,
                    "service": float(r["service"]) if pd.notna(r.get("service")) else 0,
                    "value": float(r["value"]) if pd.notna(r.get("value")) else 0,
                    "satiety": float(r["satiety"]) if pd.notna(r.get("satiety")) else 0,
                    "pros": sget0("pros") or sget0("text"),
                    "cons": sget0("cons"),
                }
    def opt(row, *patterns):
        col = find_col(df, patterns, "")
        return row[col] if col else ""

    n_up, n_del, n_bad = 0, 0, 0
    for _, r in df.iterrows():
        raw_name = str(r[name_col]).strip()
        canon = exact.get(raw_name) or by_norm.get(norm(raw_name))
        if not canon:
            print(f"  跳过（不在榜单）：{raw_name}")
            n_bad += 1
            continue
        try:
            taste = float(r[taste_col])
        except (TypeError, ValueError):
            n_bad += 1
            continue

        def num(row, *pats):
            v = opt(row, *pats)
            try:
                f = float(v)
                return f if 1 <= f <= 5 else 0
            except (TypeError, ValueError):
                return 0

        def txt(row, *pats):
            v = opt(row, *pats)
            return "" if v is None or str(v) == "nan" else str(v).strip()

        if taste <= 0:
            mine.pop(canon, None)
            n_del += 1
            print(f"  撤销：{canon}")
        else:
            pros = txt(r, "优点", "pros") or txt(r, "评价", "评语", "text", "comment")
            mine[canon] = {
                "taste": min(5.0, taste),
                "env": num(r, "环境", "env"),
                "service": num(r, "服务", "service"),
                "value": num(r, "性价比", "value"),
                "satiety": num(r, "饱腹", "satiety"),
                "pros": pros,
                "cons": txt(r, "缺点", "cons"),
            }
            n_up += 1
            print(f"  入库：{canon} = {taste:g}" + ("（含评价）" if mine[canon]["pros"] or mine[canon]["cons"] else ""))

    rows = []
    for k, v in mine.items():
        rows.append({"name": k, "taste": v["taste"], "env": v["env"], "service": v["service"],
                     "value": v["value"], "satiety": v["satiety"], "pros": v["pros"], "cons": v["cons"]})
    out = pd.DataFrame(rows, columns=["name", "taste", "env", "service", "value", "satiety", "pros", "cons"])
    MY_RATINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(MY_RATINGS_FILE, index=False, encoding="utf-8-sig")
    print(f"\n完成：更新 {n_up} 条、撤销 {n_del} 条、跳过 {n_bad} 条 → {MY_RATINGS_FILE}（快照共 {len(mine)} 店）")
    print("最后：双击 更新数据.bat（或 python clean.py）重建榜单。")


def main() -> None:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        sys.exit(1)
    if args[0] == "--commit":
        cmd_commit()
        return
    if args[0] == "--web":
        src = Path(args[1]) if len(args) > 1 else None
        if src is None:
            dl = Path.home() / "Downloads"
            cands = sorted(dl.glob("survey*.csv"), key=lambda p: p.stat().st_mtime, reverse=True)
            if not cands:
                print(f"在 {dl} 没找到 survey*.csv，请先在网页点「导出我的评分」")
                sys.exit(1)
            src = cands[0]
        print(f"网页评分入库：{src}")
        cmd_web(src)
        return
    src = Path(args[0])
    name_col = taste_col = ""
    if "--name-col" in args:
        name_col = args[args.index("--name-col") + 1]
    if "--taste-col" in args:
        taste_col = args[args.index("--taste-col") + 1]
    cmd_preview(src, name_col, taste_col)


if __name__ == "__main__":
    main()
