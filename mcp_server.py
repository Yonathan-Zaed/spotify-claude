"""Personal MCP server: gives Claude (Desktop or Claude Code) tools over your Spotify account.

Run `python common.py` once to log in before using it. Setup instructions are in the README.
"""
from functools import lru_cache

from mcp.server.mcpserver import MCPServer

from common import create_playlist as _create_playlist
from common import get_spotify

mcp = MCPServer(
    "spotify-personal",
    instructions=(
        "Tools over the user's Spotify account. To build a playlist: look up each track with "
        "search_tracks, collect the URIs and then call create_playlist once."
    ),
)


@lru_cache(maxsize=1)
def sp():
    return get_spotify()


def _track(t: dict) -> dict:
    return {
        "uri": t["uri"],
        "title": t["name"],
        "artists": [a["name"] for a in t["artists"]],
        "album": t.get("album", {}).get("name"),
        "year": (t.get("album", {}).get("release_date") or "")[:4],
    }


@mcp.tool()
def now_playing() -> dict:
    """What is playing on Spotify right now."""
    cur = sp().current_user_playing_track()
    if not cur or not cur.get("item"):
        return {"playing": False}
    return {"playing": cur["is_playing"], **_track(cur["item"]),
            "progress_sec": cur["progress_ms"] // 1000}


@mcp.tool()
def top(kind: str = "tracks", period: str = "medium_term", limit: int = 20) -> list:
    """Your most played artists or tracks.
    kind: 'tracks' or 'artists'. period: 'short_term' (~1 month), 'medium_term' (~6 months), 'long_term' (~1 year)."""
    limit = max(1, min(limit, 50))
    if kind == "artists":
        items = sp().current_user_top_artists(limit=limit, time_range=period)["items"]
        return [{"name": a["name"], "genres": a.get("genres", []), "uri": a["uri"]} for a in items]
    items = sp().current_user_top_tracks(limit=limit, time_range=period)["items"]
    return [_track(t) for t in items]


@mcp.tool()
def recently_played(limit: int = 20) -> list:
    """Your most recently played tracks (max 50), with date and time in UTC."""
    items = sp().current_user_recently_played(limit=max(1, min(limit, 50)))["items"]
    return [{**_track(i["track"]), "played_at": i["played_at"]} for i in items]


@mcp.tool()
def search_tracks(query: str, limit: int = 5) -> list:
    """Searches tracks on Spotify. For a specific track use: track:"Title" artist:"Artist". Max 10 results."""
    items = sp().search(q=query, type="track", limit=max(1, min(limit, 10)))["tracks"]["items"]
    return [_track(t) for t in items]


@mcp.tool()
def my_playlists(limit: int = 20) -> list:
    """Your playlists."""
    items = sp().current_user_playlists(limit=max(1, min(limit, 50)))["items"]
    return [{"id": p["id"], "name": p["name"], "url": p["external_urls"]["spotify"]} for p in items]


@mcp.tool()
def create_playlist(name: str, description: str, track_uris: list[str], public: bool = False) -> dict:
    """Creates a playlist in your account with the given tracks (URIs like spotify:track:...)."""
    pl = _create_playlist(sp(), name, description, track_uris, public=public)
    return {"id": pl["id"], "url": pl["external_urls"]["spotify"], "tracks": len(track_uris)}


@mcp.tool()
def add_to_playlist(playlist_id: str, track_uris: list[str]) -> dict:
    """Adds tracks to one of your playlists."""
    for i in range(0, len(track_uris), 100):
        sp().playlist_add_items(playlist_id, track_uris[i:i + 100])
    return {"added": len(track_uris)}


@mcp.tool()
def playback(action: str, track_uri: str | None = None) -> dict:
    """Controls playback (requires Premium and an active device).
    action: 'play', 'pause', 'next', 'previous' or 'queue' (with track_uri)."""
    s = sp()
    if action == "play":
        s.start_playback(uris=[track_uri] if track_uri else None)
    elif action == "pause":
        s.pause_playback()
    elif action == "next":
        s.next_track()
    elif action == "previous":
        s.previous_track()
    elif action == "queue" and track_uri:
        s.add_to_queue(track_uri)
    else:
        return {"ok": False, "error": "Invalid action"}
    return {"ok": True}


if __name__ == "__main__":
    mcp.run()  # stdio
