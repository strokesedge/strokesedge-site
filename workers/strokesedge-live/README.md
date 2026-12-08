# strokesedge-live Worker

Feeds the live standings table on https://strokesedge.com/live with PGA Tour
official scoring for the Grant Thornton Invitational 2026 (tournament id `R2026551`).

## Deploy (one time)

```bash
cd workers/strokesedge-live
npx wrangler login        # sign in to the Cloudflare account that holds strokesedge.com
npx wrangler deploy       # publishes https://strokesedge-live.<account>.workers.dev
```

Then set `CONFIG.endpoint` at the top of the script in `live.html` to the
deployed URL (or enable the `strokesedge.com/live-data` route in
`wrangler.toml` and set the endpoint to `/live-data`), and merge the site PR.

## Notes

- Upstream is the same GraphQL endpoint pgatour.com's leaderboard page polls
  (`orchestrator.pgatour.com`, `LeaderboardCompressedV3`). Payloads are
  base64+gzip; the Worker decompresses and normalizes them.
- The bundled `x-api-key` is pgatour.com's public frontend key (the one their
  site sends from every browser). If it ever rotates, run
  `npx wrangler secret put PGA_API_KEY` with the fresh value; the secret wins.
- Responses are cached at the edge for ~55 seconds; the page polls every 60s.
- For a future tournament, change `TOURNAMENT_ID` in `worker.js` (the scoring
  id is in the site nav config on pgatour.com, e.g. `R2026478` — it is not
  always the number in the tournament page URL).
