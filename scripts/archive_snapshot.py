"""
把当前数据快照按交易日归档到 src/data/history/YYYY-MM-DD.json，
并把情绪分追加到 src/data/sentiment_history.json。

为什么需要归档：
  src/data/*.json 只有「当前快照」，每天被新数据覆盖。复盘详情页如果直接读
  当前快照，历史复盘页就会显示今天的盘面（旧 bug）。归档后详情页按复盘日期
  读取当日快照，没有归档的旧复盘就不渲染数据模块，绝不拿今日数据冒充。

防覆盖规则：
  同一交易日会被多个批次抓取（盘中刷新 / A股收盘 / 盘后）。收盘后的归档
  更完整，次日盘中刷新（tradeDay 仍是上一交易日、成交额只是盘中累计）
  不得覆盖已有的收盘归档。规则：已有归档且其 ashare 批次不含「盘中」、
  而本次批次含「盘中」时，保留已有 ashare/dragons，只更新 news/global
  中更新的那些；情绪历史同理不被盘中值覆盖收盘值。
另有串位防线：批次延迟到下一交易日开盘后运行时，实时数值已是新一天的、
tradeDay 却仍标注上一交易日，此时整批跳过归档（见 is_mislabeled_live）。
已发布锁定：当日复盘 MDX 已存在且已有收盘归档时，后续批次（同日晚间延迟的
「复盘生成」等）不得再覆盖 ashare/dragons——详情页数据卡读归档、正文数字写死
在 MDX 里，覆盖会让同一页出现两个口径（2026-12-29 23:55 批次实测发生：
正文上涨 3311/跌停 25，归档被刷成 3312/30）。

用法：
    python scripts/archive_snapshot.py            # 归档当前快照
    python scripts/archive_snapshot.py --dry-run  # 只打印将要做什么
由 scripts/fetch_all.py 在抓取结束后自动调用，也可手动运行。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import DATA_DIR, now_iso, read_json, setup_logging  # noqa: E402

log = setup_logging("archive_snapshot")
HISTORY_DIR = DATA_DIR / "history"
SECTIONS = {
    "ashare": "ashare.json",
    "dragons": "dragons.json",
    "news": "news.json",
    "global": "global_snapshot.json",
}


def parse_trade_day(*candidates) -> str | None:
    """把 20261214 / 2026-12-14 / ISO 时间统一成 YYYY-MM-DD。"""
    for c in candidates:
        if not c:
            continue
        s = str(c).strip()
        for fmt in ("%Y%m%d", "%Y-%m-%d"):
            try:
                return datetime.strptime(s[:10] if fmt == "%Y-%m-%d" else s[:8], fmt).strftime(
                    "%Y-%m-%d"
                )
            except ValueError:
                continue
    return None


def is_intraday(section: dict) -> bool:
    # 「盘前消息 / 美股收盘」批次在开盘后延迟运行时，抓到的同样是当日实时盘面，
    # 与盘中刷新一样不得覆盖已有的收盘归档。
    batch = str(section.get("batch") or "")
    return any(k in batch for k in ("盘中", "盘前", "美股"))


def is_mislabeled_live(ashare: dict, day: str) -> bool:
    """快照数值其实是「下一交易日实时盘面」、却标注着上一交易日时返回 True。

    tradeDay 由龙虎榜最新上榜日推导，次日龙虎榜未更新前会滞后一天；而指数 /
    涨跌家数抓的是实时行情。GitHub Actions 批次延迟到次日开盘后运行时
    （2026-12-15 / 12-16 / 12-17 均实测发生），就会把次日盘面写进上一交易日
    的归档与情绪历史，覆盖正确的收盘值。判据：抓取日期（工作日）晚于标注
    交易日，且抓取时间已过 09:15（集合竞价后实时行情已是新一天的）。
    次日凌晨开盘前抓到的仍是上一交易日收盘值，不在此列。
    """
    updated = str(ashare.get("updatedAt") or "")
    try:
        dt = datetime.fromisoformat(updated)
    except ValueError:
        return False
    if dt.weekday() >= 5:
        return False
    return dt.strftime("%Y-%m-%d") > day and (dt.hour, dt.minute) >= (9, 15)


def atomic_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
    os.replace(tmp, path)


def load_existing(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def main() -> int:
    ap = argparse.ArgumentParser(description="按交易日归档当前数据快照")
    ap.add_argument("--dry-run", action="store_true", help="只打印，不写文件")
    args = ap.parse_args()

    sections = {k: read_json(v) for k, v in SECTIONS.items()}
    ashare = sections["ashare"]
    day = parse_trade_day(
        ashare.get("tradeDay"),
        sections["dragons"].get("tradeDay"),
        ashare.get("updatedAt"),
    )
    if not day:
        log.warning("无法确定交易日（ashare.tradeDay 缺失），跳过归档")
        return 1
    if not ashare.get("indices") and not ashare.get("breadth"):
        log.warning("ashare.json 无指数/涨跌家数，疑似空快照，跳过归档")
        return 1
    if is_mislabeled_live(ashare, day):
        # 数值是下一交易日的实时盘面、标注却是上一交易日：整批跳过归档，
        # 保留已有的收盘归档与情绪历史，宁可缺失也不串位。
        log.warning(
            "快照抓取于 %s、标注交易日 %s，疑为下一交易日实时盘面串位，跳过归档",
            ashare.get("updatedAt"),
            day,
        )
        return 0

    target = HISTORY_DIR / f"{day}.json"
    existing = load_existing(target)
    # 已发布锁定：复盘已出且已有收盘归档 → ashare/dragons 以已发布归档为准
    review_published = (DATA_DIR.parent / "content" / "reviews" / f"{day}.mdx").exists()
    published_lock = bool(
        review_published
        and existing.get("ashare")
        and not is_intraday(existing["ashare"])
    )
    merged: dict = {"date": day, "archivedAt": now_iso()}
    # archivedAt 在下方合并后决定：内容与已有归档完全一致时保留原值，
    # 延迟批次不得只把归档时间刷成次日（2026-12-29 05:32 批次实测发生）。
    for key, payload in sections.items():
        old = existing.get(key) or {}
        if old and payload and str(payload.get("updatedAt") or "")[:10] > day:
            # 批次延迟到次日凌晨运行时，news/global 已是次日内容，
            # 不得刷进上一交易日的归档（2026-12-22 04:14 批次实测发生）。
            merged[key] = old
            log.info("%s：本次抓取日期晚于归档日 %s，保留已有归档", key, day)
        elif published_lock and key in ("ashare", "dragons") and old:
            merged[key] = old
            log.info("%s：当日复盘已发布，保留已发布归档，不被后续批次覆盖", key)
        elif old and payload and is_intraday(payload) and not is_intraday(old):
            # 盘中快照不覆盖已有收盘归档（成交额只是盘中累计，口径不同）
            merged[key] = old
            log.info("%s：本次为盘中批次，保留已有收盘归档", key)
        elif payload:
            merged[key] = payload
        elif old:
            merged[key] = old

    if existing and all(merged.get(k) == existing.get(k) for k in SECTIONS):
        merged["archivedAt"] = existing.get("archivedAt") or merged["archivedAt"]

    # 情绪分历史：日期 → {score, label, batch}
    sent = (merged.get("ashare") or {}).get("sentiment") or {}
    sent_path = DATA_DIR / "sentiment_history.json"
    sent_hist = load_existing(sent_path)
    entries = sent_hist.get("entries") or {}
    if isinstance(sent.get("score"), (int, float)) and sent.get("label") not in (None, "无数据"):
        old_entry = entries.get(day) or {}
        if old_entry and is_intraday({"batch": merged["ashare"].get("batch")}) and not is_intraday(
            {"batch": old_entry.get("batch")}
        ):
            log.info("情绪历史 %s 已有收盘值 %s，盘中值不覆盖", day, old_entry.get("score"))
        else:
            entries[day] = {
                "score": sent["score"],
                "label": sent.get("label") or "",
                "batch": merged["ashare"].get("batch") or "",
            }
    sent_payload = {
        "updatedAt": now_iso(),
        "note": "情绪分按交易日归档（0 冰点 · 100 过热），由 scripts/archive_snapshot.py 维护；batch 标注数据批次，盘中值与收盘值口径不同。",
        "entries": dict(sorted(entries.items())),
    }

    if args.dry_run:
        log.info("[dry-run] 将写入 %s（批次 %s）", target, merged["ashare"].get("batch"))
        log.info("[dry-run] 情绪历史共 %d 天", len(sent_payload["entries"]))
        return 0

    atomic_write(target, merged)
    atomic_write(sent_path, sent_payload)
    log.info(
        "已归档 %s → %s（ashare 批次 %s，情绪历史共 %d 天）",
        day,
        target.name,
        merged["ashare"].get("batch"),
        len(sent_payload["entries"]),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
