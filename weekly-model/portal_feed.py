"""Writes portal-data.json, the member portal's direct feed (format: DIRECT-FEED-SPEC.md).

Built from the same ctx dict build_workbook() uses, so the numbers match the workbook. Individual
(stroke play) events only: the pipeline does not run team events.
`pm` is the weekly_model_pipeline module, passed in to avoid a circular import.
"""
import json
import re
from datetime import date, timedelta
from pathlib import Path

FEED_NAME = "portal-data.json"
DASHBOARD_NOTE = "Visual summary of model output. Full detail lives in Model Rankings and Value Screen."
VALUE_NOTE = ("L2 PASS players sorted first; L2 FAIL rows below MDL RK 15 shown as near-pass, "
              "finish markets only. WIN EDGE = model probability minus market probability.")
WATCH_NOTE = "Insufficient Data Golf strokes-gained sample — outside L1/L2 regression"
LABELS = {
    "sg_app_blend": "SG: Approach", "sg_ott_blend": "SG: Off the Tee", "sg_putt_blend": "SG: Putting",
    "sg_arg_blend": "SG: Around the Green", "cf_approach_comp": "Course-Fit Approach",
    "cf_short_comp": "Course-Fit Short Game", "course_history_adjustment": "Course History",
    "course_experience_adjustment": "Course Experience", "driving_distance_adjustment": "Driving Distance Fit",
    "driving_accuracy_adjustment": "Driving Accuracy Fit", "prox_150_200_fw": "Proximity 150-200 (Fairway)",
    "scrambling_pct": "Scrambling", "prox_100_150_fw": "Proximity 100-150 (Fairway)",
    "rough_recovery_over150": "Rough Recovery 150+", "major_adjustment": "Major Championship Factor",
    "bob_pct": "Birdie or Better %", "dba_pct": "Double Bogey Avoidance %", "gir_pct": "Greens in Regulation %",
}


def _odds(row, pm):
    s = pm._fmt_odds(row)
    return s if re.fullmatch(r"[+-]\d+", s) else None


def _dates_label(start, end):
    if start.month == end.month:
        return f"{start:%b} {start.day}-{end.day}, {end.year}"
    return f"{start:%b} {start.day}-{end:%b} {end.day}, {end.year}"


def build_feed(event: dict, ctx: dict, workbook_path: Path, pm) -> dict:
    metrics, l1, l2, l3 = ctx["metrics"], ctx["l1_results"], ctx["l2_results"], ctx["l3"]
    tiers, market, weights, gates = ctx["tiers"], ctx["market_data"], ctx["weights"], ctx["gates"]
    facts = ctx.get("course_facts") or {}
    dfs = ctx.get("dfs_index") or {}
    start = date.fromisoformat(event["start_date"])
    end = start + timedelta(days=3)  # 72-hole stroke play; the schedule feed gives round 1 only
    year, name_up = start.year, event["event_name"].upper()
    slug = re.fullmatch(r"StrokesEdge_(.+)_MODEL\.xlsx", workbook_path.name).group(1)

    keys = [w["key"] for w in weights]
    registry = [{"key": k, "label": LABELS.get(k, pm.FACTOR_CATALOG.get(k, k).split(" (")[0])} for k in keys]
    idx = {n: pm._odds_index(market, f"outrights_top_{n}") for n in (5, 10, 20)}
    win_idx = pm._odds_index(market, "outrights_win")

    def name(d):
        return pm._player_first_last(metrics[d]["player_name"])

    def comps(d):
        factors = metrics[d]["factors"]
        return {k: round(factors[k], 4) for k in keys if isinstance(factors.get(k), (int, float))}

    def gate(d):
        return "PASS" if l2.get(d, {}).get("pass") else "FAIL"

    # Same two orderings as the workbook: "model rank" on picks is the rank among L2 passers,
    # the rankings table is the full scored field.
    passers = sorted((d for d in l3 if l2.get(d, {}).get("pass")), key=lambda d: l3[d]["l1_score"], reverse=True)
    rank_of = {d: i for i, d in enumerate(passers, 1)}
    field = sorted((d for d in l1 if d in l3), key=lambda d: l1[d]["l1_score"], reverse=True)

    rankings = []
    for i, d in enumerate(field, 1):
        salary = dfs.get(d, {}).get("salary")
        row = {"rank": i, "player": name(d), "dkSalary": f"${salary:,}" if salary else "N/A",
               "components": comps(d), "l1Score": l1[d]["l1_score"], "l2": gate(d),
               "winProb": l3[d]["mdl_prob_pct"], "marketProb": l3[d]["mkt_prob_pct"],
               "edge": l3[d]["win_edge_pct"], "winOdds": _odds(win_idx.get(d), pm)}
        for n in (5, 10, 20):
            row[f"top{n}Prob"] = None  # the model does not produce finish probabilities
            row[f"top{n}Odds"] = _odds(idx[n].get(d), pm)
        rankings.append(row)

    still = f"FADE OUTRIGHT ONLY — {pm.finish_label('/')} still viable"

    def pick(tier_key, d):
        fade = tier_key == "fade"
        rationale = pm.player_rationale(d, metrics, l1, l2, l3)
        return {"tier": pm.TIER_LABELS[tier_key], "player": name(d),
                "betType": {"ew_winner": "Outright / E-W", "longshot_value": "Outright",
                            "top10_top20": f"{pm.finish_label('/')} Finish", "fade": "Outright Only"}[tier_key],
                "odds": _odds(win_idx.get(d), pm), "stake": "—", "modelRank": rank_of.get(d),
                "edge": l3[d]["win_edge_pct"], "verdict": "FADE" if fade else "PLAY",
                "rationale": f"{still}. {rationale}" if fade else rationale, "l2": gate(d),
                "qualifier": still if fade else None}

    ew = [pick("ew_winner", d) for d in tiers["ew_winner"]]
    value = [pick("longshot_value", d) for d in tiers["longshot_value"]]
    finish = [pick("top10_top20", d) for d in tiers["top10_top20"]]
    fades = [pick("fade", d) for d in tiers["fade"]]
    matchups = []
    for m in tiers["matchup"]:
        fav, opp = m["favor"], m["against"]
        failed = [name(d) for d in (fav, opp) if not l2.get(d, {}).get("pass")]
        why = f"Model favors {name(fav)} over {name(opp)} against the market's own pricing of this matchup."
        watch = None
        if failed:
            watch = (f"WATCH ONLY — {' and '.join(failed)} fail{'s' if len(failed) == 1 else ''} "
                     f"this course's Winner DNA gate(s).")
            why += " " + watch
        matchups.append({"tier": "MATCHUP", "player": f"{name(fav)} vs {name(opp)}", "betType": "Tournament Matchup",
                         "odds": None, "stake": "—", "modelRank": None, "edge": None,
                         "verdict": "WATCH ONLY" if failed else "PLAY", "rationale": why,
                         "l2": "FAIL" if failed else "PASS", "qualifier": watch})

    ranked_ew = [r for r in ew if r["modelRank"] is not None]
    best = min(ranked_ew, key=lambda r: r["modelRank"]) if ranked_ew else None
    picks = {"bestBet": best, "eachWay": [r for r in ew + value if r is not best],
             "finishTiers": finish, "fades": fades, "rows": ew + value + finish + matchups + fades}

    watch_list = [{"player": name(d), "winOdds": _odds(win_idx.get(d), pm), "top10Odds": _odds(idx[10].get(d), pm),
                   "totalSg": "N/A", "note": WATCH_NOTE}
                  for d, m in metrics.items() if not m["sample_ok"]]

    # ---- start page (the workbook's Cover) -------------------------------
    glance = []
    for tier_key in ("ew_winner", "longshot_value", "top10_top20", "fade"):
        for d in tiers[tier_key]:
            reason = pm.player_rationale(d, metrics, l1, l2, l3, n=2)
            glance.append({"tier": "FADE (outright)" if tier_key == "fade" else pm.TIER_LABELS[tier_key],
                           "player": name(d), "odds": _odds(win_idx.get(d), pm),
                           "modelRank": f"#{rank_of.get(d, '—')}", "edge": l3[d]["win_edge_pct"],
                           "keyReason": f"{still}. {reason}" if tier_key == "fade" else reason})
    notes = []
    if not tiers["fade"]:
        notes.append("No short favorites (odds <= +2000, negative edge) identified this week.")
    if not tiers["matchup"]:
        notes.append("No matchups where the model disagreed with the market this week."
                     if market.get("matchups_ready") else
                     "Matchup odds were never posted this week — no matchup markets to evaluate.")
    meta_bits = [event.get("course_name") or "TBD", event.get("location") or "TBD", event["start_date"]]
    if facts.get("par"):
        meta_bits.append(f"Par {facts['par']}")
    if facts.get("yardage"):
        meta_bits.append(f"{facts['yardage']:,} Yds")
    start_page = {
        "title": f"{name_up} {year}  ·  MODEL OUTPUT",
        "eventLine": "  ·  ".join(str(b) for b in meta_bits),
        "atAGlance": glance,
        "matchups": [{"pairing": r["player"], "odds": [], "note": r["rationale"]} for r in matchups],
        "notes": notes,
        "dashboardNote": DASHBOARD_NOTE,
        "l1Leaders": [{"player": name(d), "l1Score": l1[d]["l1_score"]} for d in passers[:15]],
    }

    # ---- value screen ----------------------------------------------------
    near = [d for d, r in l2.items() if not r["pass"] and d in l3 and rank_of.get(d, 999) <= 15]
    screen = sorted(passers + near,
                    key=lambda d: (l3[d]["win_edge_pct"] is None, -(l3[d]["win_edge_pct"] or 0)))
    gate_text = " · ".join(f"{g['key']} {g['operator']} {g['value']:g}" for g in gates)
    value_screen = {
        "title": f"STROKESEDGE — {name_up} {year} | L3 VALUE SCREEN",
        "subtitle": f"L2 PASS players sorted by WIN EDGE descending  ·  Gates: {gate_text}",
        "notes": [VALUE_NOTE],
        "components": registry,
        "rows": [{"screenRank": i, "modelRank": rank_of.get(d), "player": name(d), "l1Score": l1[d]["l1_score"],
                  "winProb": l3[d]["mdl_prob_pct"], "marketProb": l3[d]["mkt_prob_pct"],
                  "edge": l3[d]["win_edge_pct"], "components": comps(d), "winOdds": _odds(win_idx.get(d), pm),
                  "top5Odds": _odds(idx[5].get(d), pm), "top10Odds": _odds(idx[10].get(d), pm),
                  "top20Odds": _odds(idx[20].get(d), pm)} for i, d in enumerate(screen, 1)],
    }

    # ---- model weights and glossary --------------------------------------
    l30 = ctx.get("l30_window_note", "")
    tl = ctx.get("tour_lines") or {}
    supplement = tl.get("supplement") or ("PGA Tour CSV supplement used this week" if ctx.get("pga_supplement_used")
                                          else "no PGA Tour CSV supplement this week — Data Golf only")
    endpoints = tl.get("endpoints") or ("preds/skill-ratings, preds/approach-skill, preds/player-decompositions, "
                                        "historical-raw-data/rounds, betting-tools/outrights, betting-tools/matchups")
    sg_source = tl.get("sg_source") or f"Data Golf skill-ratings baseline blended 60/40 with computed L30 ({l30})"
    dfs_note = "preds/fantasy-projection-defaults" + ("" if dfs else " (not released yet this week)")
    course_up = (event.get("course_name") or event["event_name"]).upper()
    by_key = {g["key"]: g for g in gates}
    model_weights = {
        "title": f"STROKESEDGE — {course_up} {year} | MODEL WEIGHTS, STAT SOURCES & L2 GATE REFERENCE",
        "note": f"Data Golf endpoints: {endpoints}, {dfs_note}. L30 window: {l30}. {supplement}.",
        "entries": [{"category": pm.FACTOR_CATALOG.get(w["key"], w["key"]), "weight": f"{w['weight_pct']:g}%",
                     "weightPct": w["weight_pct"], "source": "Data Golf", "rationale": w["rationale"],
                     "gateKey": w["key"] if w["key"] in by_key else None,
                     "gateValue": (f"{by_key[w['key']]['operator']} {by_key[w['key']]['value']:g}"
                                   if w["key"] in by_key else "Contextual"),
                     "priority": f"#{i}"} for i, w in enumerate(weights, 1)],
        "gates": [{"item": g["key"], "value": f"{g['operator']} {g['value']:g}", "note": g["rationale"]}
                  for g in gates],
    }
    glossary = [{"term": w["key"], "definition": pm.FACTOR_CATALOG.get(w["key"], w["key"]),
                 "weight": f"Weight {w['weight_pct']:g}%"} for w in weights]
    glossary += [{"term": t, "definition": d, "weight": None} for t, d in (
        ("L1 SCORE", "Composite course-fit score, percentile-weighted blend of this week's factors (0-100)"),
        ("L2 GATE", "Winner DNA filter — PASS = clears every gate threshold for this course"),
        ("MDL PROB%", "Model-implied win probability (softmax over L1 scores)"),
        ("MKT PROB%", "Market-implied win probability (100/(odds+100) for + odds)"),
        ("WIN EDGE", "MDL PROB% minus MKT PROB% — positive means the model sees the player underpriced"))]

    weight_str = " / ".join(f"{w['key']} {w['weight_pct']:g}%" for w in weights)
    return {
        "slug": slug,
        "format": "individual",
        "fieldUnit": "players",
        "event": {"name": f"{event['event_name']} {year}", "course": event.get("course_name"),
                  "location": event.get("location"), "startDate": start.isoformat(), "endDate": end.isoformat(),
                  "datesLabel": _dates_label(start, end), "par": facts.get("par"), "yardage": facts.get("yardage")},
        "fieldSize": len(rankings),
        "components": registry,
        "weightsLine": f"Weights: {weight_str}  |  SG Source: {sg_source}  |  L2 PASS = clears all {len(gates)} Winner DNA gates",
        "rankings": rankings,
        "picks": picks,
        "watchList": watch_list,
        "sourceWorkbook": workbook_path.name,
        "start": start_page,
        "valueScreen": value_screen,
        "modelWeights": model_weights,
        "glossary": glossary,
    }


def validate(feed: dict, workbook_name: str) -> list:
    """The deployer's checks (spec section 16). Returns every problem found."""
    errors = []

    def check(ok, message):
        if not ok:
            errors.append(message)

    def number(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    m = re.fullmatch(r"StrokesEdge_(.+)_MODEL\.xlsx", workbook_name)
    check(m and feed.get("slug") == m.group(1), "slug does not match the workbook filename")
    mode = feed.get("format")
    check(mode in ("individual", "team"), "format must be individual or team")
    check(feed.get("fieldUnit") == {"individual": "players", "team": "teams"}.get(mode), "fieldUnit does not match format")
    check((feed.get("event") or {}).get("name"), "event.name is empty")
    rows = feed.get("teams" if mode == "team" else "rankings") or []
    check(rows, "no rankings/teams rows")
    check(not feed.get("rankings" if mode == "team" else "teams"), "the other mode's rows must be empty")
    check(feed.get("fieldSize") == len(rows), "fieldSize does not equal the number of rows")
    for i, r in enumerate(rows, 1):
        check(number(r.get("rank")) and r.get("player") and number(r.get("winProb")),
              f"row {i} needs rank, player and a numeric winProb")
        if mode == "team":
            check(len(r.get("players") or []) == 2 and all(r["players"]), f"row {i} needs two player names")
    total = sum(r["winProb"] for r in rows if number(r.get("winProb")))
    check(98 <= total <= 102, f"win probabilities sum to {total:.2f}, expected 98 to 102")
    check(isinstance(feed.get("components"), list), "components must be an array")
    picks = feed.get("picks") or {}
    check(all(isinstance(picks.get(k), list) for k in ("eachWay", "finishTiers", "fades", "rows")) and "bestBet" in picks,
          "picks is missing a key")
    check(isinstance(feed.get("watchList"), list), "watchList must be an array")
    check(feed.get("sourceWorkbook"), "sourceWorkbook is empty")
    for key, kind in (("start", dict), ("valueScreen", dict), ("modelWeights", dict),
                      ("glossary", list), ("playerStats", list)):
        check(key not in feed or isinstance(feed[key], kind), f"{key} has the wrong type")

    def outright(r):
        return re.search(r"outright|win", str(r.get("betType") or r.get("market") or ""), re.I)

    best = picks.get("bestBet")
    chosen = best if best and best.get("player") and (outright(best) or not (best.get("betType") or best.get("market"))) else None
    if not chosen:
        chosen = next((r for r in picks.get("rows") or []
                       if (r.get("verdict") or r.get("call")) in ("PLAY", "BET") and outright(r)), None)
    if not chosen and rows:
        chosen = next((r for r in rows if r.get("rank") == 1), rows[0])
    prob = (chosen or {}).get("modelProb")
    if prob is None:
        prob = next((r.get("winProb") for r in rows if r.get("player") == (chosen or {}).get("player")), None)
    check(number(prob), "the free pick does not resolve to a win probability")
    return errors


def write_feed(event: dict, ctx: dict, workbook_path: Path, pm) -> Path:
    """Writes portal-data.json next to the workbook. Raises ValueError, leaving no file, if invalid."""
    out = workbook_path.parent / FEED_NAME
    out.unlink(missing_ok=True)  # never leave an earlier build's feed behind
    feed = build_feed(event, ctx, workbook_path, pm)
    errors = validate(feed, workbook_path.name)
    if errors:
        raise ValueError("; ".join(errors))
    out.write_text(json.dumps(feed, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    return out
