"""Mood playlists: describe what you want to listen to and Claude builds the playlist.

Examples:
  python mood_playlist.py "tarde de lluvia, tranquilo pero no triste"
  python mood_playlist.py "para escalar, energía alta" -n 30
  python mood_playlist.py "rock nacional de los 80" --no-taste --dry-run
  python mood_playlist.py "más temas así https://open.spotify.com/playlist/..."   (adds to that playlist)
"""
import argparse
import re

from common import (add_unique, ask_claude_json, create_playlist, find_track, fmt_duration, fmt_track,
                    get_claude, get_spotify, playlist_tracks, taste_profile)
from i18n import claude_language, t

SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "description": "Short, creative playlist name"},
        "description": {"type": "string", "description": "One or two sentences"},
        "tracks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "artist": {"type": "string"},
                    "title": {"type": "string"},
                },
                "required": ["artist", "title"],
            },
        },
    },
    "required": ["name", "description", "tracks"],
}

SYSTEM = (
    "You are a music curator. You build playlists with tracks that really exist "
    "(exact artist and title, as they appear on Spotify). The request can be a mood, "
    "an activity, an era, a genre, a person, a movie or any topic: interpret it with what you know. "
    "Take care of the order: give the playlist an arc and don't put the same artist back to back. "
    "Write the playlist name and description in {language}."
)


# open.spotify.com/playlist/<id>, open.spotify.com/intl-es/playlist/<id> or spotify:playlist:<id>
PLAYLIST_LINK = re.compile(r"(?:https?://)?open\.spotify\.com/(?:intl-[\w-]+/)?playlist/([A-Za-z0-9]{22})\S*"
                           r"|spotify:playlist:([A-Za-z0-9]{22})")


def split_playlist_link(request: str) -> tuple[str | None, str]:
    """If the request has a playlist link, returns (playlist_id, request without the link)."""
    m = PLAYLIST_LINK.search(request)
    if not m:
        return None, request
    return m.group(1) or m.group(2), " ".join(PLAYLIST_LINK.sub(" ", request).split())


def _target(sp, playlist_id: str) -> dict:
    """The playlist to add to; only the user's own or collaborative playlists can be changed."""
    try:
        pl = sp.playlist(playlist_id, fields="id,name,owner(id),collaborative,external_urls")
    except Exception:
        raise RuntimeError(t("No pude abrir esa playlist. Revisá el link.", "I couldn't open that playlist. Check the link."))
    if pl["owner"]["id"] != sp.me()["id"] and not pl.get("collaborative"):
        raise RuntimeError(t("Solo puedo sumar temas a playlists tuyas o colaborativas.",
                             "I can only add tracks to your own or collaborative playlists."))
    return pl


def build(request: str, n: int = 25, use_taste: bool = True, dry_run: bool = False, sp=None):
    """Returns (claude_answer, track_uris, playlist_url or None).
    If the request has a link to one of the user's playlists, the tracks are added there."""
    sp, claude = sp or get_spotify(), get_claude()
    target_id, request = split_playlist_link(request)
    target, current = None, []
    if target_id:
        target = _target(sp, target_id)
        current = playlist_tracks(sp, target_id)
        request = request or t("más temas que encajen con esta playlist", "more tracks that fit this playlist")

    context = ""
    if use_taste:
        context = ("This is the user's taste. Use it as a starting point, but mix familiar "
                   "tracks with discoveries (~60/40). If the request is about a specific topic, "
                   "the request wins over their taste:\n\n" + taste_profile(sp) + "\n\n")

    if target:
        listed = "\n".join(f"{x['artists'][0]['name']} - {x.get('name', '')}"
                           for x in current[-150:] if x.get("artists"))
        context += (f"The tracks will be added to the user's existing playlist «{target['name']}». "
                    f"Match its style and do NOT repeat any of the tracks it already has:\n{listed}\n\n")

    # Ask for extra tracks because some won't be found on Spotify (or are already in the playlist)
    asked = n + 10 + (10 if target else 0)
    # (the extra candidates are an internal detail: the user only cares about the n they asked for)
    print(t(f"Armando una playlist de {n} temas para: «{request}»...",
            f"Building a {n}-track playlist for: «{request}»..."))
    res = ask_claude_json(
        claude, SYSTEM.format(language=claude_language()),
        f"{context}Build a playlist of {asked} tracks for this request: {request}",
        SCHEMA, label="playlist",
    )

    uris, missing, total_ms = [], [], 0
    seen = {x["uri"] for x in current}           # never add a track the playlist already has
    for item in res["tracks"]:
        if len(uris) >= n:
            break
        track = find_track(sp, item["artist"], item["title"])
        if not track:
            missing.append(f"{item['artist']} - {item['title']}")
            continue
        if track["uri"] in seen:
            continue
        seen.add(track["uri"])
        uris.append(track["uri"])
        total_ms += track.get("duration_ms") or 0
        print(f"  ✓ {fmt_track(track)}")

    if missing:
        print(t(f"\nNo encontrados ({len(missing)}): ", f"\nNot found ({len(missing)}): ") + "; ".join(missing))

    length = f" · {fmt_duration(total_ms / 60000)}" if total_ms else ""
    print(f"\n{res['name']} — {len(uris)} {t('temas', 'tracks')}{length}\n{res['description']}")
    if dry_run or not uris:
        print(t("(dry run: no se creó la playlist)", "(dry run: no playlist created)") if dry_run
              else t("No hay temas para crear la playlist.", "No tracks to build the playlist."))
        return res, uris, None

    if target:
        added = add_unique(sp, target["id"], uris)
        url = target["external_urls"]["spotify"]
        print(t(f"\nAgregué {len(added)} temas a «{target['name']}»: {url}",
                f"\nAdded {len(added)} tracks to «{target['name']}»: {url}"))
        return res, added, url

    pl = create_playlist(sp, res["name"], f"{res['description']} · {t('Hecha con Claude', 'Made with Claude')}", uris)
    url = pl["external_urls"]["spotify"]
    print(t(f"\nPlaylist creada: {url}", f"\nPlaylist created: {url}"))
    return res, uris, url


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Mood playlist with Claude + Spotify")
    p.add_argument("request", help="What you want to listen to, in your own words (add a playlist link to add the tracks there)")
    p.add_argument("-n", type=int, default=25, help="Number of tracks (default 25)")
    p.add_argument("--no-taste", "--sin-gusto", dest="no_taste", action="store_true",
                   help="Don't use your listening history as a reference")
    p.add_argument("--dry-run", action="store_true", help="Show the tracks without creating the playlist")
    a = p.parse_args()
    build(a.request, a.n, use_taste=not a.no_taste, dry_run=a.dry_run)
