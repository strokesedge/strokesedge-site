"""TGL (simulator golf league) match model. Separate from the weekly pipeline on purpose:
TGL has no Data Golf feed and no public player-stat feed, so the schedule, lineups and odds are typed into
tgl/match_inputs.json before each match night, and this script does the rest.

Usage:  python tgl_model.py            (reads tgl/match_inputs.json, writes tgl/<date>_<teams>_MODEL.md, prints it)
        python tgl_model.py --email    (also emails the report using the pipeline's send_email)
        python tgl_model.py --example  (writes tgl/match_inputs.example.json and exits)

Model: each player's strength is Data Golf's sg_total skill rating (strokes per round vs. tour average).
A team's lineup strength is the mean of its three players' ratings. The model win probability is a normal
CDF of the strength gap, scaled by SPREAD (how much one rating point swings a short simulator match), and
shrunk toward 50/50 because TGL is a short format with large variance. SPREAD and SHRINK are guesses until
enough matches are logged in tgl/results.csv; tune them with --calibrate once there are 20+ results.
"""
import json, math, sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
INPUTS = HERE / "tgl" / "match_inputs.json"
SPREAD = 0.55      # win-prob sensitivity per strokes-gained point of lineup gap (uncalibrated)
SHRINK = 0.70      # fraction of the model's deviation from 50% that is kept
MIN_EDGE = 0.03    # only flag a play when model prob exceeds no-vig market prob by 3 points

EXAMPLE = {
    "match_date": "2027-01-05", "home": "Example Home", "away": "Example Away",
    "home_players": ["Rory McIlroy", "Tommy Fleetwood", "Justin Rose"],
    "away_players": ["Scottie Scheffler", "Xander Schauffele", "Max Homa"],
    "odds": {"home": -110, "away": -110},
    "notes": "Odds are American moneyline from the book you will bet at. Names must match Data Golf spelling.",
}


def am_to_prob(o: float) -> float:
    return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def prob_to_am(p: float) -> str:
    p = min(max(p, 0.01), 0.99)
    return f"{round(-100 * p / (1 - p)):+d}" if p >= 0.5 else f"{round(100 * (1 - p) / p):+d}"


def norm_name(n: str) -> str:
    if "," in n:
        last, first = [x.strip() for x in n.split(",", 1)]
        n = f"{first} {last}"
    return " ".join(n.lower().replace(".", "").split())


def ratings() -> dict:
    sys.path.insert(0, str(HERE))
    import weekly_model_pipeline as pm
    data = pm.dg_skill_ratings()
    return {norm_name(p["player_name"]): p["sg_total"] for p in data["players"]}, pm


def team_strength(names, table):
    vals, missing = [], []
    for n in names:
        v = table.get(norm_name(n))
        (vals.append(v) if v is not None else missing.append(n))
    return (sum(vals) / len(vals) if vals else None), missing


def run(inp: dict, table: dict) -> str:
    h, hm = team_strength(inp["home_players"], table)
    a, am = team_strength(inp["away_players"], table)
    if hm or am or h is None or a is None:
        raise SystemExit(f"No Data Golf rating for: {hm + am}. Fix the spelling in {INPUTS.name}; nothing was guessed.")
    gap = h - a
    raw = 0.5 * (1 + math.erf(gap * SPREAD / math.sqrt(2) * 2))
    p_home = 0.5 + SHRINK * (raw - 0.5)
    ph, pa = am_to_prob(inp["odds"]["home"]), am_to_prob(inp["odds"]["away"])
    vig = ph + pa
    mh, ma = ph / vig, pa / vig
    lines = [f"# TGL model: {inp['home']} vs {inp['away']} ({inp['match_date']})", "",
             "| Team | Lineup | Avg SG total | Model win % | Market (no-vig) % | Odds | Edge |", "|---|---|---|---|---|---|---|"]
    best = None
    for name, players, s, p, m, o in ((inp["home"], inp["home_players"], h, p_home, mh, inp["odds"]["home"]),
                                       (inp["away"], inp["away_players"], a, 1 - p_home, ma, inp["odds"]["away"])):
        edge = p - m
        lines.append(f"| {name} | {', '.join(players)} | {s:+.2f} | {p*100:.1f} | {m*100:.1f} | {o:+d} | {edge*100:+.1f} |")
        if edge >= MIN_EDGE and (best is None or edge > best[1]):
            best = (name, edge, o, p)
    lines += ["", f"Book margin in these prices: {(vig-1)*100:.1f}%. Fair price for the model's side: "
                  f"{prob_to_am(max(p_home, 1-p_home))}.", ""]
    lines.append(f"**PLAY: {best[0]} {best[2]:+d}, model {best[3]*100:.1f}% vs market, edge {best[1]*100:+.1f} points.**" if best
                 else f"**NO PLAY.** No side clears the {MIN_EDGE*100:.0f}-point edge bar.")
    lines += ["", "Uncalibrated model: SPREAD and SHRINK are starting guesses, so size small until 20+ matches are logged.",
              "Not financial advice. Gamble responsibly."]
    return "\n".join(lines)


if __name__ == "__main__":
    (HERE / "tgl").mkdir(exist_ok=True)
    if "--example" in sys.argv:
        (HERE / "tgl" / "match_inputs.example.json").write_text(json.dumps(EXAMPLE, indent=2), encoding="utf-8")
        print("wrote tgl/match_inputs.example.json"); sys.exit()
    src = Path(sys.argv[sys.argv.index("--inputs") + 1]) if "--inputs" in sys.argv else INPUTS
    if not src.exists():
        raise SystemExit(f"No {src}. Copy tgl/match_inputs.example.json to match_inputs.json and fill in the match.")
    inp = json.loads(src.read_text(encoding="utf-8"))
    table, pm = ratings()
    report = run(inp, table)
    out = HERE / "tgl" / f"{inp['match_date']}_{inp['home']}_vs_{inp['away']}_MODEL.md".replace(" ", "")
    out.write_text(report, encoding="utf-8")
    print(report)
    if "--email" in sys.argv:
        pm.send_email(f"[TGL] StrokesEdge: {inp['home']} vs {inp['away']} model", report)
