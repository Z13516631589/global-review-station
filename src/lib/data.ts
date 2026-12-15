/**
 * 数据加载层
 * ------------------------------------------------------------------
 * src/data/*.json 由 Python 脚本（scripts/fetch_*.py）生成，
 * 仓库内保留一份示例种子数据，保证任何情况下站点都能构建成功。
 */

import globalRaw from '../data/global_snapshot.json';
import ashareRaw from '../data/ashare.json';
import dragonsRaw from '../data/dragons.json';
import newsRaw from '../data/news.json';

export interface Quote {
  symbol: string;
  name: string;
  price: number;
  change: number;
  changePct: number;
  asOf?: string;
}

export interface QuoteGroup {
  market: string;
  currency?: string;
  items: Quote[];
}

export interface GlobalSnapshot {
  updatedAt: string;
  batch: string;
  source?: string;
  stale?: boolean;
  note?: string;
  groups: QuoteGroup[];
}

export interface IndexRow {
  code: string;
  name: string;
  close: number;
  change: number;
  changePct: number;
  amount?: number;
  amplitude?: number;
}

export interface SectorRow {
  name: string;
  changePct: number;
  direction: 'up' | 'down' | 'flat';
  driver?: string;
  leading?: string[];
}

export interface Ashare {
  updatedAt: string;
  batch: string;
  source?: string;
  stale?: boolean;
  note?: string;
  indices: IndexRow[];
  breadth: {
    up: number;
    down: number;
    flat: number;
    limitUp: number;
    limitDown: number;
    total?: number;
  };
  tradeDay?: string;
  volume: { amount: number; prevAmount: number; changePct: number };
  volumeHistory?: Record<string, number>;
  margin?: { balance: number; change: number; asOf?: string; stale?: boolean };
  sentiment: {
    score: number;
    label: string;
    desc?: string;
    drivers?: string[];
  };
  sectors: SectorRow[];
  fundFlow?: Record<string, { net: number; unit?: string; note?: string }>;
}

export interface DragonRow {
  code: string;
  name: string;
  close: number;
  changePct: number;
  netBuy: number;
  buyAmount?: number;
  sellAmount?: number;
  reason?: string;
}

export interface Dragons {
  tradeDay?: string;
  updatedAt: string;
  batch: string;
  source?: string;
  stale?: boolean;
  note?: string;
  items: DragonRow[];
  topInflow?: { code: string; name: string; changePct: number; mainNet: number }[];
  topOutflow?: { code: string; name: string; changePct: number; mainNet: number }[];
}

export type Sentiment = '利好' | '利空' | '中性';

export interface NewsItem {
  id: string;
  title: string;
  source: string;
  time: string;
  url?: string;
  sentiment: Sentiment;
  sector: string;
  analysis: string;
}

export interface News {
  updatedAt: string;
  batch: string;
  source?: string;
  analyzer?: string;
  stale?: boolean;
  note?: string;
  items: NewsItem[];
}

export const globalSnapshot = globalRaw as unknown as GlobalSnapshot;
export const ashare = ashareRaw as unknown as Ashare;
export const dragons = dragonsRaw as unknown as Dragons;
export const news = newsRaw as unknown as News;

/* ------------------------------------------------------------------ */
/* 历史归档与回填序列（中改版新增）                                     */
/* ------------------------------------------------------------------ */

import sentimentHistoryRaw from '../data/sentiment_history.json';
import indexHistoryRaw from '../data/index_history.json';

export interface DaySnapshot {
  date: string;
  archivedAt?: string;
  ashare?: Ashare & { tradeDay?: string };
  dragons?: Dragons;
  news?: News;
  global?: GlobalSnapshot;
}

// src/data/history/YYYY-MM-DD.json：由 scripts/archive_snapshot.py 按交易日归档。
// 复盘详情页按日期取当日快照；没有归档的旧复盘不渲染数据模块，
// 绝不拿当前快照冒充历史数据。
const historyModules = import.meta.glob<{ default: DaySnapshot }>('../data/history/*.json', {
  eager: true,
});
const historyByDate = new Map<string, DaySnapshot>();
for (const [path, mod] of Object.entries(historyModules)) {
  const m = path.match(/(\d{4}-\d{2}-\d{2})\.json$/);
  if (m) historyByDate.set(m[1], mod.default);
}

export function getDaySnapshot(dateStr: string): DaySnapshot | undefined {
  return historyByDate.get(dateStr);
}
export const archivedDates: string[] = [...historyByDate.keys()].sort();

export interface SentimentPoint {
  date: string;
  score: number;
  label: string;
  batch: string;
}
const sentRaw = sentimentHistoryRaw as unknown as {
  entries: Record<string, { score: number; label: string; batch: string }>;
};
export const sentimentHistory: SentimentPoint[] = Object.entries(sentRaw.entries || {})
  .map(([date, v]) => ({ date, score: v.score, label: v.label, batch: v.batch }))
  .sort((a, b) => a.date.localeCompare(b.date));

export interface IndexPoint {
  date: string;
  close: number;
  changePct: number;
}
const idxRaw = indexHistoryRaw as unknown as {
  reviewCount: number;
  indices: Record<string, { code: string; points: IndexPoint[] }>;
  coverage: Record<string, { parsed: number; total: number; missingDates: string[] }>;
};
export const indexHistory = idxRaw.indices || {};
export const indexCoverage = idxRaw.coverage || {};

/** 某日上证涨跌幅（回填序列），无数据返回 undefined */
export function shChangePct(dateStr: string): number | undefined {
  return indexHistory['上证指数']?.points.find((p) => p.date === dateStr)?.changePct;
}
