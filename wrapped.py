"""On-demand Wrapped: analyzes your listening and builds an HTML report with charts.

  python wrapped.py                -> wrapped_YYYY-MM-DD.html (+ recommendations added on Spotify)
  python wrapped.py --no-claude    -> stats only, no AI analysis (free)
  python wrapped.py --no-playlist  -> don't add the recommendations to Spotify

Every run appends your latest plays to history.json (Spotify only returns the last 50),
so the listening clock gets more accurate over time.
"""
import argparse
import json
import os
import webbrowser
from collections import Counter
from datetime import datetime, timezone
from statistics import median
from zoneinfo import ZoneInfo

from common import (add_unique, ask_claude_json, find_track, fmt_track, get_claude,
                    get_or_create_playlist, get_spotify, paths, today_local, top_items)
import feedback
from i18n import claude_language, t
from report import render

TZ = ZoneInfo(os.getenv("TZ_LOCAL", "America/Argentina/Buenos_Aires"))
DISCOVERIES_NAME = "Descubrimientos de Claude"  # playlist name shown in Spotify (Spanish users)
DISCOVERIES_NAME_EN = "Claude's Discoveries"
PERIODS = {"short_term": "Last month", "medium_term": "Last 6 months", "long_term": "Last year"}
# Shown as-is in the report, so they stay in Spanish
DIMENSIONS = ["Energía", "Melancolía", "Bailable", "Nostalgia", "Romántico", "Explorador"]


def _pick(props: dict, required: list | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or list(props)}


SCHEMA = _pick({
    "title": {"type": "string", "description": "A short, witty title that sums up the profile"},
    "summary": {"type": "string", "description": "2-3 sentences about the musical profile"},
    "signature_track": {**_pick({"artist": {"type": "string"}, "track": {"type": "string"},
                                 "why": {"type": "string"}}),
                        "description": "The track from their tops that best represents them"},
    "profile": {"type": "array",
                "items": _pick({"dimension": {"type": "string", "enum": DIMENSIONS},
                                "score": {"type": "integer"}}),
                "description": "A 0-100 score for every dimension, estimated from the tracks"},
    "genres": {"type": "array",
               "items": _pick({"genre": {"type": "string"}, "percent": {"type": "integer"}}),
               "description": "5-6 main genres with approximate % (adding up to 100). Short names."},
    "languages": {"type": "array",
                  "items": _pick({"language": {"type": "string"}, "percent": {"type": "integer"}}),
                  "description": "Languages the tracks are sung in, with approximate % (adding up to 100)"},
    "observations": {"type": "array", "items": {"type": "string"},
                     "description": "4 concrete, short observations (max 2 sentences each)"},
    "recommendations": {"type": "array",
                        "items": _pick({"artist": {"type": "string"}, "track": {"type": "string"},
                                        "why": {"type": "string"}}),
                        "description": "10 real discoveries that are NOT in their tops nor already recommended "
                                       "before; lean towards what they liked and away from what they disliked; "
                                       "'why' in one sentence"},
})

def system_prompt() -> str:
    return ("You are a music analyst with a sharp eye and some humor. Write every text value in "
            f"{claude_language()}, short and concrete. Base everything on the data only; "
            "recommendations must be real tracks. The profile 'dimension' values must be exactly the given "
            "enum values, whatever the language.")


# ---------- Data ----------

def collect(sp) -> dict:
    me = sp.current_user()
    data = {"user": me.get("display_name") or me["id"], "artists": {}, "tracks": {}}
    for p in PERIODS:
        data["artists"][p] = top_items(sp, "artists", p, 50)
        data["tracks"][p] = top_items(sp, "tracks", p, 50)
    data["recent"] = sp.current_user_recently_played(limit=50)["items"]
    data["history"] = update_history(data["recent"])
    return data


def _local(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TZ)


def _load_history() -> list:
    try:
        hist = json.loads(paths().history.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    # Older entries used the Spanish key "tema"
    return [{"played_at": h["played_at"], "track": h.get("track") or h.get("tema", "")} for h in hist]


def update_history(recent: list) -> list:
    """Merges new plays with the saved ones (no duplicates) and returns everything."""
    hist = _load_history()
    seen = {h["played_at"] for h in hist}
    for it in recent:
        if it["played_at"] not in seen:
            hist.append({"played_at": it["played_at"], "track": fmt_track(it["track"])})
    hist.sort(key=lambda h: h["played_at"])
    paths().history.write_text(json.dumps(hist, ensure_ascii=False, indent=1), encoding="utf-8")
    return hist


def _year(t: dict):
    y = (t.get("album", {}).get("release_date") or "")[:4]
    return int(y) if y.isdigit() else None


def _rank(items: list) -> dict:
    return {a["name"]: i + 1 for i, a in enumerate(items)}


def months() -> list:
    return t("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
             "January February March April May June July August September October November December").split()
MIN_MONTH_PLAYS = 30    # a month needs at least this many saved plays to get its own column


def ranking_evolution(hist: list, A: dict, max_months: int = 6, n: int = 8) -> dict:
    """Month-by-month artist ranking from the saved listening history. This month's top 8 artists and
    their position in each previous month. Until there are 2+ months of history, falls back to
    Spotify's own periods (a year ago / 6 months / this month)."""
    plays, counts = Counter(), {}
    for h in hist:
        d = _local(h["played_at"])
        key = (d.year, d.month)
        plays[key] += 1
        c = counts.setdefault(key, Counter())
        for a in h["track"].split(" - ", 1)[0].split(", "):
            c[a.strip()] += 1
    keys = [k for k in sorted(counts) if plays[k] >= MIN_MONTH_PLAYS][-max_months:]
    if len(keys) >= 2:
        order = {k: sorted(counts[k].items(), key=lambda x: (-x[1], x[0])) for k in keys}
        ranks = {k: {a: i + 1 for i, (a, _) in enumerate(order[k])} for k in keys}
        multi_year = len({y for y, _ in keys}) > 1
        today = today_local()
        cols, names = [], months()
        for y, m in keys:
            label = names[m - 1][:3].capitalize() + (f" {y % 100:02d}" if multi_year else "")
            full = names[m - 1] + (t(" (hasta hoy)", " (so far)") if (y, m) == (today.year, today.month) else "")
            cols.append({"label": label, "full": t("en ", "in ") + full})
        rows = [{"artist": a, "ranks": [ranks[k].get(a) for k in keys], "plays": [counts[k].get(a, 0) for k in keys]}
                for a, _ in order[keys[-1]][:n]]
        return {"monthly": True, "cols": cols, "rows": rows}
    r_month, r_6m, r_year = _rank(A["short_term"]), _rank(A["medium_term"]), _rank(A["long_term"])
    return {"monthly": False,
            "cols": [{"label": t("Hace un año", "A year ago"), "full": t("hace un año", "a year ago")},
                     {"label": t("Hace 6 meses", "6 months ago"), "full": t("hace 6 meses", "6 months ago")},
                     {"label": t("Este mes", "This month"), "full": t("este mes", "this month")}],
            "rows": [{"artist": a["name"], "ranks": [r_year.get(a["name"]), r_6m.get(a["name"]), r_month.get(a["name"])],
                      "plays": None} for a in A["short_term"][:n]]}


def by_year(history: list) -> list:
    """Hours per year from archive.json (a summary of a Spotify data export placed by hand in the
    user's folder), plus later years from the saved history. No archive.json -> nothing to show."""
    try:
        arch = json.loads((paths().root / "archive.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return []
    years = dict(arch.get("years", {}))
    this_year = today_local().year
    for y in range(int(arch["last"][:4]) + 1, this_year + 1):
        plays = [h for h in history if _local(h["played_at"]).year == y]
        if plays:
            artists = Counter(h["track"].split(" - ", 1)[0].split(", ")[0] for h in plays)
            tracks = Counter(h["track"] for h in plays)
            years[str(y)] = {"plays": len(plays), "minutes": None,
                             "artists": [{"name": artists.most_common(1)[0][0]}],
                             "tracks": [{"name": tracks.most_common(1)[0][0]}]}
    rows = []
    for y, g in sorted(years.items()):
        if g["plays"] and g["artists"]:
            rows.append({"year": int(y), "plays": g["plays"], "estimated": g["minutes"] is None,
                         "minutes": g["minutes"] if g["minutes"] is not None else round(g["plays"] * 3.5),
                         "artist": g["artists"][0]["name"], "track": g["tracks"][0]["name"] if g["tracks"] else "",
                         "partial": int(y) == this_year})
    return rows


def stats(data: dict) -> dict:
    A, T = data["artists"], data["tracks"]
    top6 = T["medium_term"]
    this_year = today_local().year

    # Age of the music (years since release)
    dated = [(t, _year(t)) for t in top6 if _year(t)]
    ages = [this_year - y for _, y in dated]
    oldest = min(dated, key=lambda x: x[1]) if dated else None

    # Concentration and collaborations
    top5 = {a["name"] for a in A["medium_term"][:5]}
    main_artists = [t["artists"][0]["name"] for t in top6 if t["artists"]]
    concentration = round(100 * sum(n in top5 for n in main_artists) / len(main_artists)) if main_artists else 0
    feats = round(100 * sum(len(t["artists"]) > 1 for t in top6) / len(top6)) if top6 else 0

    # Rankings per period (for the bump chart and movers)
    r_month, r_6m, r_year = _rank(A["short_term"]), _rank(A["medium_term"]), _rank(A["long_term"])
    rising = sorted(
        [{"artist": n, "before": r_year.get(n), "now": r}
         for n, r in r_month.items() if r <= 20 and (r_year.get(n) or 99) - r >= 5],
        key=lambda x: (x["before"] or 99) - x["now"], reverse=True)[:5]
    falling = sorted(
        [{"artist": n, "before": r, "now": r_month.get(n)}
         for n, r in r_year.items() if r <= 15 and (r_month.get(n) or 99) - r >= 5],
        key=lambda x: (x["now"] or 99) - x["before"], reverse=True)[:5]

    a_short, a_med, a_long = list(r_month), list(r_6m), list(r_year)

    # Listening clock (accumulated history)
    hist = data["history"]
    local_times = [_local(h["played_at"]) for h in hist]
    hours = Counter(d.hour for d in local_times)
    weekdays = Counter(d.weekday() for d in local_times)
    top_repeat = Counter(h["track"] for h in hist).most_common(1)

    return {
        "median_age": round(median(ages)) if ages else None,
        "oldest": {"track": fmt_track(oldest[0]), "year": oldest[1]} if oldest else None,
        "years": [{"year": y, "track": fmt_track(t)} for t, y in dated],
        "variety": len(set(main_artists)),
        "top_count": len(top6),
        "concentration": concentration,
        "feats": feats,
        "bump": ranking_evolution(data["history"], A),
        "rising": rising,
        "falling": falling,
        "loyal": [a for a in a_short if a in a_long and a in a_med][:10],
        "newcomers": [a for a in a_short if a not in a_long and a not in a_med][:10],
        "forgotten": [a for a in a_long[:20] if a not in a_short][:10],
        "spotify_genres": Counter(g for a in A["medium_term"] for g in (a.get("genres") or [])).most_common(6),
        "hours": [hours.get(h, 0) for h in range(24)],
        "weekdays": [weekdays.get(d, 0) for d in range(7)],
        "plays": len(hist),
        "range": (local_times[0].strftime("%d/%m/%Y"), local_times[-1].strftime("%d/%m/%Y")) if local_times else None,
        "by_year": by_year(data["history"]),
        "most_repeated": {"track": top_repeat[0][0], "times": top_repeat[0][1]}
        if top_repeat and top_repeat[0][1] > 1 else None,
    }


def summary_for_claude(data: dict, s: dict) -> str:
    out = []
    for p, label in PERIODS.items():
        out.append(f"## {label}\nArtists: " + ", ".join(a["name"] for a in data["artists"][p][:20]))
        out.append("Tracks: " + "; ".join(fmt_track(t) for t in data["tracks"][p][:25]))
    out.append("\nRecently played: " + "; ".join(fmt_track(i["track"]) for i in data["recent"][:20]))
    keys = ("median_age", "oldest", "variety", "concentration", "feats",
            "rising", "falling", "loyal", "newcomers", "forgotten")
    out.append("\nComputed stats:\n" + json.dumps({k: s[k] for k in keys}, ensure_ascii=False))
    if s["plays"] < 300:
        out.append(f"\nListening times come from only {s['plays']} plays: don't draw conclusions "
                   "about what time of day they listen.")
    return "\n".join(out)


# ---------- Spotify ----------

def discoveries_playlist(sp) -> dict:
    return get_or_create_playlist(sp, "discoveries_playlist", t(DISCOVERIES_NAME, DISCOVERIES_NAME_EN),
                                  t("Todas las recomendaciones de mis Wrapped · Hecha con Claude",
                                    "All the recommendations from my Wrapped · Made with Claude"))


def save_recommendations(sp, recs: list, pl: dict) -> list:
    """Adds the recommendations to the discoveries playlist (which keeps growing run after run),
    skipping anything recommended before, and logs them for feedback. Returns the recs kept."""
    already = {r["uri"] for r in feedback.load()}
    kept, tracks, missing, repeated = [], [], [], 0
    for r in recs:
        track = find_track(sp, r["artist"], r["track"])
        if not track:
            missing.append(f"{r['artist']} - {r['track']}")
        elif track["uri"] in already or any(x["uri"] == track["uri"] for x in tracks):
            repeated += 1
        else:
            kept.append(r)
            tracks.append(track)
    added = set(add_unique(sp, pl["id"], [x["uri"] for x in tracks]))
    feedback.record([x for x in tracks if x["uri"] in added], pl["id"])
    print(f"«{pl.get('name') or DISCOVERIES_NAME}»: " + t(f"{len(added)} temas nuevos agregados", f"{len(added)} new tracks added")
          + (t(f" (descartados por repetidos: {repeated})", f" (skipped as repeats: {repeated})") if repeated else ""))
    if missing:
        print(t("No encontrados en Spotify: ", "Not found on Spotify: ") + "; ".join(missing))
    return kept


def save_history(sp=None) -> int:
    """Only stores the latest plays in the history (no Claude, free). Returns how many were new."""
    sp = sp or get_spotify()
    before = len(_load_history())
    hist = update_history(sp.current_user_recently_played(limit=50)["items"])
    new = len(hist) - before
    print(t(f"Historial: {new} reproducciones nuevas ({len(hist)} en total)",
            f"History: {new} new plays ({len(hist)} in total)"))
    return new


def generate(use_claude: bool = True, playlist: bool = True, sp=None) -> dict:
    """Builds the Wrapped and returns the HTML path plus a summary (used by the email)."""
    sp = sp or get_spotify()
    print(t("Bajando tus datos de Spotify...", "Downloading your Spotify data..."))
    data = collect(sp)
    s = stats(data)

    ai, playlist_url, playlist_name = None, None, t(DISCOVERIES_NAME, DISCOVERIES_NAME_EN)
    if use_claude:
        pl = discoveries_playlist(sp) if playlist else None
        if pl:
            feedback.seed_from_playlist(sp, pl["id"])
        fb = feedback.classify(sp, pl["id"] if pl else None, data["history"])
        fav = feedback.history_favorites(data["history"])
        print(t(f"Aprendiendo de vos: {len(fb['liked'])} recomendaciones te gustaron, "
                f"{len(fb['disliked'])} sacaste, {fav['plays']} reproducciones en tu historial",
                f"Learning from you: {len(fb['liked'])} recommendations liked, "
                f"{len(fb['disliked'])} removed, {fav['plays']} plays in your history"))
        print(t("Claude está analizando tu música...", "Claude is analyzing your music..."))
        ai = ask_claude_json(get_claude(), system_prompt(), summary_for_claude(data, s) + feedback.prompt_section(fb, fav),
                             SCHEMA, label="wrapped")
        ai["learning"] = {"liked": len(fb["liked"]), "disliked": len(fb["disliked"]), "plays": fav["plays"]}
        if pl:
            ai["recommendations"] = save_recommendations(sp, ai["recommendations"], pl)
            # this week's batch starts as "no reaction yet"
            fb["items"] += [{"added": datetime.now(timezone.utc).isoformat(), "status": "pending"}
                            for _ in ai["recommendations"]]
            playlist_url, playlist_name = pl["external_urls"]["spotify"], pl.get("name") or playlist_name
        ai["learning"]["weeks"] = feedback.weekly_hit_rate(fb)

    out = paths().root / f"wrapped_{today_local():%Y-%m-%d}.html"
    out.write_text(render(data, s, ai, playlist_url, playlist_name), encoding="utf-8")
    print(t(f"Listo: {out}", f"Done: {out}"))
    star = (data["artists"]["short_term"] or data["artists"]["medium_term"] or [{}])[0]
    song = (data["tracks"]["short_term"] or data["tracks"]["medium_term"] or [None])[0]
    return {"path": out, "user": data["user"], "ai": ai, "playlist_url": playlist_url,
            "artist": star.get("name"), "track": fmt_track(song) if song else None, "stats": s}


def main(use_claude: bool = True, open_file: bool = True, playlist: bool = True):
    out = generate(use_claude, playlist)["path"]
    if open_file:
        webbrowser.open(out.as_uri())
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="On-demand Wrapped with Spotify + Claude")
    p.add_argument("--no-claude", "--sin-claude", dest="no_claude", action="store_true",
                   help="Stats only, without calling the Claude API")
    p.add_argument("--no-playlist", "--sin-playlist", dest="no_playlist", action="store_true",
                   help=f"Don't add the recommendations to «{DISCOVERIES_NAME}»")
    p.add_argument("--no-open", "--no-abrir", dest="no_open", action="store_true",
                   help="Don't open the browser")
    a = p.parse_args()
    main(use_claude=not a.no_claude, open_file=not a.no_open, playlist=not a.no_playlist)
