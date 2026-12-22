"""Learning from each user over time, for the Wrapped recommendations.

Every recommendation added to the discoveries playlist is logged in recommendations.json.
On the next runs we look at what happened to each one:

- liked:     saved to "Liked Songs", or played 2+ times since it was recommended
- disliked:  removed from the discoveries playlist
- pending:   still in the playlist, not played much yet

Claude then gets: everything already recommended (never repeat), what was liked and disliked,
and the user's most played tracks/artists from their own accumulated history.
"""
import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from common import fmt_track, paths, playlist_tracks

HISTORY_DAYS = 90       # window for "most played in your own history"
LIKED_PLAYS = 2         # plays after being recommended that count as "liked"


def load() -> list:
    try:
        return json.loads(paths().recommendations.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save(recs: list):
    paths().recommendations.write_text(json.dumps(recs, ensure_ascii=False, indent=1), encoding="utf-8")


def record(new_tracks: list, playlist_id: str):
    """Logs the tracks just added to the discoveries playlist."""
    recs = load()
    now = datetime.now(timezone.utc).isoformat()
    known = {r["uri"] for r in recs}
    recs += [{"uri": t["uri"], "track": fmt_track(t), "playlist_id": playlist_id, "added": now}
             for t in new_tracks if t["uri"] not in known]
    save(recs)


def seed_from_playlist(sp, playlist_id: str):
    """First run with feedback: whatever is already in the playlist counts as already recommended."""
    if load():
        return
    tracks = playlist_tracks(sp, playlist_id)
    save([{"uri": t["uri"], "track": fmt_track(t), "playlist_id": playlist_id, "added": None} for t in tracks])


def _saved(sp, uris: list) -> set:
    saved = set()
    for i in range(0, len(uris), 20):
        chunk = uris[i:i + 20]
        try:
            flags = sp.current_user_saved_items(chunk)
        except Exception:
            return saved  # without this signal we still have plays and removals
        saved |= {u for u, f in zip(chunk, flags) if f}
    return saved


def classify(sp, playlist_id: str | None, history: list) -> dict:
    """Splits past recommendations into liked / disliked / pending."""
    recs = load()
    out = {"all": [r["track"] for r in recs], "liked": [], "disliked": [], "pending": [], "items": []}
    if not recs:
        return out
    in_playlist = {t["uri"] for t in playlist_tracks(sp, playlist_id)} if playlist_id else set()
    saved = _saved(sp, [r["uri"] for r in recs])
    for r in recs:
        since = r.get("added") or "0000"
        plays = sum(1 for h in history if h["track"] == r["track"] and h["played_at"] >= since)
        removed = playlist_id and r.get("playlist_id") == playlist_id and r["uri"] not in in_playlist
        if r["uri"] in saved or (plays >= LIKED_PLAYS and not removed):
            status = "liked"
        elif removed:
            status = "disliked"
        else:
            status = "pending"
        out[status].append(r["track"])
        out["items"].append({"added": r.get("added"), "status": status})
    return out


def weekly_hit_rate(fb: dict, weeks: int = 8) -> list:
    """Per week of recommendation (Monday's date): how many were liked, removed or got no reaction yet.
    Recommendations from before feedback existed have no date and are left out."""
    by_week = {}
    for it in fb.get("items", []):
        if not it["added"]:
            continue
        d = date.fromisoformat(it["added"][:10])
        monday = d - timedelta(days=d.weekday())
        w = by_week.setdefault(monday, {"liked": 0, "pending": 0, "disliked": 0})
        w[it["status"]] += 1
    return [{"week": f"{m:%d/%m}", **by_week[m]} for m in sorted(by_week)[-weeks:]]


def history_favorites(history: list, days: int = HISTORY_DAYS) -> dict:
    """Most played tracks and artists in the user's own accumulated history."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    recent = [h["track"] for h in history if h["played_at"] >= since]
    tracks = Counter(recent)
    artists = Counter(a.strip() for t in recent for a in t.split(" - ", 1)[0].split(","))
    return {"plays": len(recent), "tracks": tracks.most_common(20), "artists": artists.most_common(15)}


def prompt_section(fb: dict, fav: dict) -> str:
    """Text added to Claude's prompt."""
    out = []
    if fav["plays"] >= 30:
        out.append(f"\nMost played in their own history (last {HISTORY_DAYS} days, {fav['plays']} plays): "
                   + "; ".join(f"{t} ({n})" for t, n in fav["tracks"])
                   + "\nTop artists there: " + ", ".join(f"{a} ({n})" for a, n in fav["artists"]))
    if fb["liked"]:
        out.append("\nPast recommendations they LIKED (saved or replayed) — find more in this direction: "
                   + "; ".join(fb["liked"][-40:]))
    if fb["disliked"]:
        out.append("\nPast recommendations they DISLIKED (removed from the playlist) — avoid similar picks: "
                   + "; ".join(fb["disliked"][-40:]))
    if fb["all"]:
        out.append("\nAlready recommended before — NEVER recommend these again: " + "; ".join(fb["all"][-200:]))
    return "\n".join(out)
