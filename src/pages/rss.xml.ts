import { getCollection } from 'astro:content';

// RSS 2.0 静态 endpoint（手写 XML，无新增依赖）
// 链接用站点绝对 URL（GitHub Pages 项目站）
const SITE = 'https://z13516631589.github.io/global-review-station';

const esc = (s: string) =>
  s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');

export async function GET() {
  const reviews = (await getCollection('reviews')).sort(
    (a, b) => b.data.date.valueOf() - a.data.date.valueOf(),
  );
  const items = reviews
    .slice(0, 30)
    .map((r) => {
      const link = `${SITE}/reviews/${r.id}/`;
      const cats = r.data.tags.map((t) => `      <category>${esc(t)}</category>`).join('\n');
      return `    <item>
      <title>${esc(r.data.title)}</title>
      <link>${link}</link>
      <guid isPermaLink="true">${link}</guid>
      <pubDate>${r.data.date.toUTCString()}</pubDate>
      <description>${esc(r.data.summary)}</description>
${cats}
    </item>`;
    })
    .join('\n');

  const xml = `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>环球复盘站 · 客观股市复盘</title>
    <link>${SITE}/</link>
    <description>客观记录全球市场表现、主线板块、资金面与消息面影响分析。数据为延迟数据，不构成投资建议。</description>
    <language>zh-CN</language>
    <lastBuildDate>${new Date().toUTCString()}</lastBuildDate>
${items}
  </channel>
</rss>
`;
  return new Response(xml, {
    headers: { 'Content-Type': 'application/rss+xml; charset=utf-8' },
  });
}
