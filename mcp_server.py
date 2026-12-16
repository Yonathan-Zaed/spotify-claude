"""Servidor MCP propio: le da a Claude (Desktop o Claude Code) herramientas sobre tu Spotify.

Antes de usarlo corré `python common.py` una vez para loguearte.
Configuración en el README.
"""
from functools import lru_cache

from mcp.server.mcpserver import MCPServer

from common import create_playlist as _create_playlist
from common import get_spotify

mcp = MCPServer(
    "spotify-personal",
    instructions=(
        "Herramientas sobre la cuenta de Spotify del usuario. Para armar playlists: "
        "buscá cada tema con search_tracks, juntá los URIs y después llamá create_playlist una sola vez."
    ),
)


@lru_cache(maxsize=1)
def sp():
    return get_spotify()


def _track(t: dict) -> dict:
    return {
        "uri": t["uri"],
        "titulo": t["name"],
        "artistas": [a["name"] for a in t["artists"]],
        "album": t.get("album", {}).get("name"),
        "año": (t.get("album", {}).get("release_date") or "")[:4],
    }


@mcp.tool()
def now_playing() -> dict:
    """Qué está sonando ahora en Spotify."""
    cur = sp().current_user_playing_track()
    if not cur or not cur.get("item"):
        return {"sonando": False}
    return {"sonando": cur["is_playing"], **_track(cur["item"]),
            "progreso_seg": cur["progress_ms"] // 1000}


@mcp.tool()
def top(kind: str = "tracks", period: str = "medium_term", limit: int = 20) -> list:
    """Tus artistas o temas más escuchados.
    kind: 'tracks' o 'artists'. period: 'short_term' (~1 mes), 'medium_term' (~6 meses), 'long_term' (~1 año)."""
    limit = max(1, min(limit, 50))
    if kind == "artists":
        items = sp().current_user_top_artists(limit=limit, time_range=period)["items"]
        return [{"nombre": a["name"], "generos": a.get("genres", []), "uri": a["uri"]} for a in items]
    items = sp().current_user_top_tracks(limit=limit, time_range=period)["items"]
    return [_track(t) for t in items]


@mcp.tool()
def recently_played(limit: int = 20) -> list:
    """Los últimos temas que escuchaste (máx. 50), con fecha y hora en UTC."""
    items = sp().current_user_recently_played(limit=max(1, min(limit, 50)))["items"]
    return [{**_track(i["track"]), "escuchado": i["played_at"]} for i in items]


@mcp.tool()
def search_tracks(query: str, limit: int = 5) -> list:
    """Busca temas en Spotify. Para un tema concreto usá: track:"Título" artist:"Artista". Máximo 10 resultados."""
    items = sp().search(q=query, type="track", limit=max(1, min(limit, 10)))["tracks"]["items"]
    return [_track(t) for t in items]


@mcp.tool()
def my_playlists(limit: int = 20) -> list:
    """Tus playlists."""
    items = sp().current_user_playlists(limit=max(1, min(limit, 50)))["items"]
    return [{"id": p["id"], "nombre": p["name"], "url": p["external_urls"]["spotify"]} for p in items]


@mcp.tool()
def create_playlist(name: str, description: str, track_uris: list[str], public: bool = False) -> dict:
    """Crea una playlist en tu cuenta con los temas indicados (URIs del tipo spotify:track:...)."""
    pl = _create_playlist(sp(), name, description, track_uris, public=public)
    return {"id": pl["id"], "url": pl["external_urls"]["spotify"], "temas": len(track_uris)}


@mcp.tool()
def add_to_playlist(playlist_id: str, track_uris: list[str]) -> dict:
    """Agrega temas a una playlist tuya."""
    for i in range(0, len(track_uris), 100):
        sp().playlist_add_items(playlist_id, track_uris[i:i + 100])
    return {"agregados": len(track_uris)}


@mcp.tool()
def playback(action: str, track_uri: str | None = None) -> dict:
    """Controla la reproducción (requiere Premium y un dispositivo abierto).
    action: 'play', 'pause', 'next', 'previous' o 'queue' (con track_uri)."""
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
        return {"ok": False, "error": "Acción inválida"}
    return {"ok": True}


if __name__ == "__main__":
    mcp.run()  # stdio
