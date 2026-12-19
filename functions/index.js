// Cloudflare Pages Function：对根路径 `/` 做内容协商。
// 浏览器访问返回 index.html；CLI（curl / wget）或请求 Markdown 的 AI Agent 直接返回 /llms.txt。
export async function onRequestGet(context) {
  const { request, env, next } = context;
  const accept = (request.headers.get('accept') || '').toLowerCase();
  const ua = (request.headers.get('user-agent') || '').toLowerCase();

  const wantsMarkdown =
    (accept.includes('text/markdown') || accept.includes('text/plain')) &&
    !accept.includes('text/html');
  const isCliClient =
    ua.startsWith('curl/') || ua.startsWith('wget/') || ua.startsWith('httpie/');

  if (wantsMarkdown || isCliClient) {
    const targetUrl = new URL('/llms.txt', request.url);
    const res = await env.ASSETS.fetch(targetUrl);
    const headers = new Headers(res.headers);
    headers.set('Content-Type', 'text/markdown; charset=utf-8');
    headers.set('Vary', 'Accept, User-Agent');
    return new Response(res.body, { status: res.status, headers });
  }

  return next();
}
