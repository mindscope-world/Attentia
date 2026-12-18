// Cloudflare Pages Function: forwards /api/* to the Fly.io backend so the SPA keeps using same-origin
// relative URLs (no CORS). Set API_ORIGIN in Pages → Settings → Variables (e.g. https://rewardlyglobal.fly.dev).
interface Env { API_ORIGIN: string }

export const onRequest: PagesFunction<Env> = async ({ request, env }) => {
  const url = new URL(request.url);
  const target = new URL(url.pathname + url.search, env.API_ORIGIN);
  return fetch(new Request(target, request));
};
