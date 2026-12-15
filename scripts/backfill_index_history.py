"""
从复盘正文表格回填主要指数收盘价序列 → src/data/index_history.json。

只读 src/content/reviews/*.mdx，不修改任何复盘正文。解析规则：
正文「盘面概览」表格行形如
    | 上证指数 | 3,632.59 | +0.10% | 0.71 | 7,144 |
取每篇里每个指数第一次出现的合格行（第二列为数值、第三列为涨跌幅%），
解析不到的日期直接跳过并在覆盖率报告里列出，绝不编造或插值。

用法：
    python scripts/backfill_index_history.py
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import DATA_DIR, now_iso, setup_logging  # noqa: E402

log = setup_logging("backfill_index_history")
ROOT = Path(__file__).resolve().parent.parent
REVIEWS = ROOT / "src" / "content" / "reviews"

INDICES = {
    "上证指数": "000001",
    "深证成指": "399001",
    "创业板指": "399006",
    "沪深300": "000300",
    "科创50": "000688",
}
NUM = re.compile(r"^-?[\d,]+(?:\.\d+)?$")
PCT = re.compile(r"^([+-]?[\d.]+)%$")


def parse_review(path: Path) -> dict[str, dict]:
    """返回 {指数名: {close, changePct}}，只取每指数第一次合格出现。"""
    found: dict[str, dict] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 3 or cells[0] not in INDICES or cells[0] in found:
            continue
        if not NUM.match(cells[1].replace(" ", "")):
            continue
        m = PCT.match(cells[2].replace(" ", ""))
        if not m:
            continue
        try:
            close = float(cells[1].replace(",", ""))
            pct = float(m.group(1))
        except ValueError:
            continue
        if close <= 0:
            continue
        found[cells[0]] = {"close": close, "changePct": pct}
    return found


def main() -> int:
    files = sorted(REVIEWS.glob("*.mdx"))
    series: dict[str, list[dict]] = {name: [] for name in INDICES}
    missing: dict[str, list[str]] = {name: [] for name in INDICES}
    for f in files:
        day = f.stem  # YYYY-MM-DD
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", day):
            continue
        found = parse_review(f)
        for name in INDICES:
            if name in found:
                series[name].append({"date": day, **found[name]})
            else:
                missing[name].append(day)

    payload = {
        "generatedAt": now_iso(),
        "source": "由 scripts/backfill_index_history.py 从复盘正文「盘面概览」表格解析回填；解析不到的日期跳过，不插值、不编造。",
        "reviewCount": len(files),
        "indices": {
            name: {"code": INDICES[name], "points": pts} for name, pts in series.items()
        },
        "coverage": {
            name: {
                "parsed": len(series[name]),
                "total": len(files),
                "missingDates": missing[name],
            }
            for name in INDICES
        },
    }

    out = DATA_DIR / "index_history.json"
    fd, tmp = tempfile.mkstemp(dir=str(DATA_DIR), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2, allow_nan=False)
        fh.write("\n")
    os.replace(tmp, out)

    for name in INDICES:
        c = payload["coverage"][name]
        log.info(
            "%s：%d/%d 篇解析成功（%.0f%%），缺失 %s",
            name,
            c["parsed"],
            c["total"],
            c["parsed"] / max(c["total"], 1) * 100,
            ", ".join(c["missingDates"]) or "无",
        )
    log.info("已写入 %s", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
