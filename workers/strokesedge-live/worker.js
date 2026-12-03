// strokesedge-live — Cloudflare Worker
// Proxies the PGA Tour leaderboard feed (the same GraphQL endpoint pgatour.com's
// own leaderboard page polls), adds CORS, caches ~60s at the edge, and returns a
// small normalized JSON that https://strokesedge.com/live renders.
//
// Upstream: POST https://orchestrator.pgatour.com/graphql
//   operation: LeaderboardCompressedV3, tournament id R2026478
//   (Hero World Challenge 2026 — note the scoring id is 478; the 468 id in the
//    pgatour.com URL returns a NOT_STARTED shell.)
// The payload is base64 + gzip compressed JSON; we decompress and normalize.
//
// The x-api-key below is pgatour.com's PUBLIC frontend key — the same key their
// website sends from every visitor's browser (it is published in open-source
// clients such as pgatourpy). It can rotate; if it does, set a fresh one with:
//   wrangler secret put PGA_API_KEY
// and it will take precedence over the bundled value.

const TOURNAMENT_ID = "R2026478";
const UPSTREAM = "https://orchestrator.pgatour.com/graphql";
const QUERY =
  "query LeaderboardCompressedV3($leaderboardCompressedV3Id: ID!) { leaderboardCompressedV3(id: $leaderboardCompressedV3Id) { id payload } }";
const BUNDLED_PUBLIC_KEY = "da2-gsrx5bibzbb4njvhl7t37wqyl4";
const CACHE_TTL = 55; // seconds; the page polls every 60s

async function fetchLeaderboard(env) {
  const key = env.PGA_API_KEY || BUNDLED_PUBLIC_KEY;
  const res = await fetch(UPSTREAM, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/graphql-response+json, application/json",
      "x-api-key": key,
      "x-pgat-platform": "web",
      Origin: "https://www.pgatour.com",
      Referer: "https://www.pgatour.com/",
      // A browser UA is required: the upstream edge drops default agent strings.
      "User-Agent":
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    },
    body: JSON.stringify({
      operationName: "LeaderboardCompressedV3",
      variables: { leaderboardCompressedV3Id: TOURNAMENT_ID },
      query: QUERY,
    }),
  });
  if (!res.ok) throw new Error("upstream " + res.status);
  const data = await res.json();
  const payload = data?.data?.leaderboardCompressedV3?.payload;
  if (!payload) throw new Error("no payload");
  const raw = Uint8Array.from(atob(payload), (c) => c.charCodeAt(0));
  const stream = new Blob([raw]).stream().pipeThrough(new DecompressionStream("gzip"));
  const text = await new Response(stream).text();
  return JSON.parse(text);
}

function normalize(j) {
  const players = (j.players || []).map((p) => {
    const sd = p.scoringData || {};
    return {
      pos: sd.position || "-",
      name: p.player?.displayName || "",
      total: sd.total || "-",
      thru: sd.thru || "",
      today: sd.score || "",
      rounds: sd.rounds || ["-", "-", "-", "-"],
      currentRound: sd.currentRound || 1,
      state: sd.playerState || "",
    };
  });
  return {
    tournament: "Hero World Challenge",
    course: "Albany GC, Bahamas",
    status: j.tournamentStatus || "",
    round: players.length ? players[0].currentRound : 1,
    updatedAt: new Date().toISOString(),
    source:
      "PGA Tour official scoring (orchestrator.pgatour.com, LeaderboardCompressedV3, tournament R2026478)",
    players,
  };
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname !== "/" && url.pathname !== "/live-data") {
      return new Response("not found", { status: 404 });
    }
    const cache = caches.default;
    const cacheKey = new Request("https://strokesedge-live/cache/hero-2026", { method: "GET" });
    let hit = await cache.match(cacheKey);
    if (hit) return hit;
    try {
      const body = JSON.stringify(normalize(await fetchLeaderboard(env)));
      const resp = new Response(body, {
        headers: {
          "Content-Type": "application/json",
          "Access-Control-Allow-Origin": "*",
          "Cache-Control": `public, max-age=${CACHE_TTL}`,
        },
      });
      ctx.waitUntil(cache.put(cacheKey, resp.clone()));
      return resp;
    } catch (e) {
      return new Response(JSON.stringify({ error: "feed unavailable", detail: String(e) }), {
        status: 502,
        headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*" },
      });
    }
  },
};
