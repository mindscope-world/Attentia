// Cloudflare Pages Function: forwards /api/* to the Render backend so the SPA keeps using
// same-origin relative URLs (no CORS).
const API_ORIGIN = "https://attentia-api.onrender.com";

export const onRequest: PagesFunction = async ({ request }) => {
  const url = new URL(request.url);
  const target = new URL(url.pathname + url.search, API_ORIGIN);
  return fetch(new Request(target, request));
};
