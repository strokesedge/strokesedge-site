"""DP World Tour support for weekly_model_pipeline.py (tour code "euro" in Data Golf).

Why a separate factor set: Data Golf publishes no strokes gained categories for DP World Tour events.
Every round record carries only total strokes gained plus birdie/bogey counts (checked 2026-12-11: sg_total
on every round, sg_app / sg_ott / sg_arg / sg_putt on none), and only about 40% of a typical field has a
Data Golf skill rating. What Data Golf does publish for the whole field is the course-fit file
(preds/player-decompositions): a baseline rating plus course history, course experience and driving fit.

So the DP World Tour model is:
  sg_total_blend   60% baseline rating (decomposition baseline_pred, NOT final_pred) / 40% computed last-30-days
                   total strokes gained from DP World Tour rounds (same 60/40 rule as the PGA model)
  course_history_adjustment, course_experience_adjustment, driving_distance_adjustment,
  driving_accuracy_adjustment   from the decomposition file
  bob_pct, dba_pct              birdie-or-better and double-bogey-avoidance rates from the round records
Everything else in the PGA catalog is unavailable and is not offered to the weight proposal.
"""
from datetime import date

TOUR = "euro"
LABEL = "DP World Tour"
MIN_SAMPLE_ROUNDS = 30  # decomposition sample_size below this: too thin to score, goes to the Watch List
MAX_DAYS_AHEAD = 7      # only pick up an event this close to its first round
RATE_WINDOW_DAYS = 180  # birdie and double-bogey rates: the tour plays too rarely for a 30-day sample
RATE_MIN_ROUNDS = 8
SKIP_WORDS = ("qualifying", "q-school", "final stage", "pro-am", "challenge tour")

FACTORS = {
    "sg_total_blend": "Total Strokes Gained (Blended: DG baseline rating / computed L30 on DP World Tour rounds)",
    "course_history_adjustment": "Course History (Data Golf player-decompositions)",
    "course_experience_adjustment": "Course Experience (Data Golf player-decompositions)",
    "driving_distance_adjustment": "Driving Distance Fit (Data Golf player-decompositions)",
    "driving_accuracy_adjustment": "Driving Accuracy Fit (Data Golf player-decompositions)",
    "bob_pct": "Birdie or Better % (computed from historical-raw-data/rounds)",
    "dba_pct": "Double Bogey Avoidance % — share of holes NOT double-bogey-or-worse (computed from historical-raw-data/rounds)",
}
CORE_FACTORS = ("sg_total_blend",)

PROMPT_NOTE = """
DP WORLD TOUR DATA LIMITS (this is a DP World Tour event, not a PGA Tour event): Data Golf publishes no strokes gained
categories for this tour, only total strokes gained, so there is no approach, off-the-tee, around-the-green or putting
factor and the course-fit approach and short-game components are zero for everyone. The only factors are the ones listed
above. Rules for this week's proposal:
- sg_total_blend is the player's overall level and must carry the most weight, between 40 and 65 percent.
- Spend the rest on the course-specific factors that this course really rewards (distance, accuracy, history, experience,
  birdie rate, avoiding doubles). Do not weight a factor you cannot justify from the course facts given.
- Gates may only use these keys. A gate on sg_total_blend is the safest one (a plausible winner is not far below the
  field's typical level), and a distance or accuracy gate only if the course clearly demands it.
- Course history is thin for many players on this tour, so keep Course History plus Course Experience at 12 percent or less
  unless the course facts say otherwise.
- SCALE, important for gates: sg_total_blend is in strokes per round (negative means below the baseline level, the field
  usually sits below zero). bob_pct and dba_pct are in percent points, for example 17.5 means 17.5 percent of holes and
  96 means 96 percent, never fractions like 0.175. The driving adjustments are small numbers around zero (about -0.15 to 0.15).
- A gate must actually separate players. Set each threshold from the FIELD SCALE table when one is given: a good gate removes
  roughly 30 to 55 percent of the field. A gate that every player passes, or that almost nobody passes, is wrong.
"""


def label(event: dict) -> str:
    return LABEL if event.get("tour") == TOUR else "PGA Tour"


def tag(event: dict) -> str:
    """Subject-line prefix so a DP World Tour email is never mistaken for the PGA one."""
    return f"[{LABEL}] " if event.get("tour") == TOUR else ""


def detect_euro_events(pm, existing: list) -> list:
    """The DP World Tour event starting within MAX_DAYS_AHEAD days, unless the PGA pipeline already covers it
    (co-sanctioned weeks such as the Scottish Open appear on both schedules and stay under the PGA run)."""
    today = date.today()
    # The DP World Tour season runs November to November and is named for the year it ends, so from November on
    # the default feed is last season. Read this year's and next year's and merge them.
    schedule, seen = [], set()
    for season in (today.year, today.year + 1):
        try:
            rows = pm.dg_get("get-schedule", {"tour": TOUR, "season": season}).get("schedule", [])
        except Exception as e:
            pm.logger.info(f"DP World Tour schedule for season {season} unavailable: {e}")
            continue
        for t in rows:
            key = (t.get("event_name"), t.get("start_date"))
            if key not in seen:
                seen.add(key)
                schedule.append(t)
    have = {pm._norm_event(e["event_name"]) for e in existing}
    cands = []
    for t in schedule:
        name = t.get("event_name") or ""
        if str(t.get("status", "")).lower() != "upcoming" or not name:
            continue
        if any(w in name.lower() for w in SKIP_WORDS) or pm._norm_event(name) in have:
            continue
        if 0 <= (date.fromisoformat(t["start_date"]) - today).days <= MAX_DAYS_AHEAD:
            cands.append(t)
    if not cands:
        pm.logger.info("DP World Tour: no event starting in the next %d days" % MAX_DAYS_AHEAD)
        return []
    cands.sort(key=lambda t: t["start_date"])
    field = pm.dg_field_updates(TOUR)
    field_name = (field or {}).get("event_name")
    entry = next((t for t in cands if t["event_name"] == field_name), None)
    if entry is None:
        pm.logger.info(f"DP World Tour: field feed shows '{field_name}', not the next scheduled event "
                       f"'{cands[0]['event_name']}' — skipping until Data Golf switches over")
        return []
    event = pm._make_event(entry, tour=TOUR, is_main=True, event_type="dp_world_tour")
    pm.logger.info(f"Detected event: {event['event_name']} (tour={TOUR}, slug={event['slug']})")
    return [event]


def build_player_metrics(pm, event: dict, field: dict, decompositions: dict | None,
                         l30_by_id: dict, rate_by_id: dict) -> dict:
    """Same return shape as pm.build_player_metrics. sample_ok means the decomposition file has a baseline rating
    on at least MIN_SAMPLE_ROUNDS rounds; anyone else goes to the Watch List."""
    decomp_idx = pm._index_by_dg_id(decompositions.get("players", [])) if decompositions else {}
    metrics = {}
    for entry in field.get("field", []):
        dg_id = entry.get("dg_id")
        if dg_id is None:
            continue
        d = decomp_idx.get(dg_id, {})
        base = d.get("baseline_pred")
        l30 = l30_by_id.get(dg_id)
        l30_sg = l30.get("sg_total") if l30 else None
        if not isinstance(base, (int, float)):
            blended = None
        elif l30_sg is not None:
            blended = round(pm.SG_BLEND_SKILL_WEIGHT * base + pm.SG_BLEND_L30_WEIGHT * l30_sg, 4)
        else:
            blended = round(base, 4)  # no L30 rounds: baseline alone, flagged through l30_available
        rates = rate_by_id.get(dg_id) or {}
        metrics[dg_id] = {
            "player_name": entry.get("player_name", f"dg_id {dg_id}"),
            "sample_ok": blended is not None and (d.get("sample_size") or 0) >= MIN_SAMPLE_ROUNDS,
            "l30_available": l30_sg is not None,
            "l30_rounds": l30["rounds"] if l30 else 0,
            "owgr_rank": entry.get("owgr_rank"),
            "dg_rank": entry.get("dg_rank"),
            "factors": {
                "sg_total_blend": blended,
                "course_history_adjustment": d.get("course_history_adjustment"),
                "course_experience_adjustment": d.get("course_experience_adjustment"),
                "driving_distance_adjustment": d.get("driving_distance_adjustment"),
                "driving_accuracy_adjustment": d.get("driving_accuracy_adjustment"),
                "bob_pct": rates.get("bob_pct"),
                "dba_pct": rates.get("dba_pct"),
            },
        }
    return metrics


def source_lines(pm, l30_note: str) -> dict:
    """Workbook / feed wording that differs from the PGA model."""
    blend = f"{round(pm.SG_BLEND_SKILL_WEIGHT * 100)}/{round(pm.SG_BLEND_L30_WEIGHT * 100)}"
    return {
        "sg_source": (f"Data Golf baseline rating (player-decompositions baseline_pred) blended {blend} with computed "
                      f"L30 total strokes gained from DP World Tour rounds ({l30_note}). No strokes gained categories "
                      f"exist for this tour"),
        "endpoints": ("preds/player-decompositions, historical-raw-data/rounds, betting-tools/outrights, "
                      "betting-tools/matchups"),
        "supplement": "no PGA Tour CSV supplement (DP World Tour event)",
    }


def field_scale_note(pm, event: dict, field: dict) -> str:
    """Real percentiles of this week's field on the exact scale the gates use, so a proposed threshold can be sensible.
    Returns "" if the week's course-fit file is not published yet (the proposal then relies on the static scale notes)."""
    try:
        decomps = pm.dg_player_decompositions(TOUR)
        if not decomps or pm._norm_event(decomps.get("event_name", "")) != pm._norm_event(event["event_name"]):
            return ""
        l30, _ = pm.compute_l30_window_stats(TOUR, date.today(), include_prev_year=True)
        _, rates = pm.compute_l30_window_stats(TOUR, date.today(), window_days=RATE_WINDOW_DAYS,
                                               min_rounds=RATE_MIN_ROUNDS, include_prev_year=True)
        scored = [m for m in build_player_metrics(pm, event, field, decomps, l30, rates).values() if m["sample_ok"]]
        if len(scored) < 20:
            return ""
        lines = [f"FIELD SCALE THIS WEEK ({len(scored)} scored players; same scale the gates use):",
                 "factor | 10th pct | 25th | median | 75th | 90th"]
        for key in FACTORS:
            vals = sorted(m["factors"][key] for m in scored if m["factors"].get(key) is not None)
            if len(vals) < 20:
                continue
            q = [vals[min(len(vals) - 1, int(len(vals) * f))] for f in (0.10, 0.25, 0.50, 0.75, 0.90)]
            lines.append(f"{key} | " + " | ".join(f"{x:.3f}" for x in q))
        return "\n" + "\n".join(lines) + "\n"
    except Exception as e:
        pm.logger.info(f"DP World Tour field scale note unavailable: {e}")
        return ""
