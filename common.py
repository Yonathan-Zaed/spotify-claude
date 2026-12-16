"""Piezas compartidas: conexión a Spotify, conexión a Claude y helpers.

Correr `python common.py` una vez para loguearte en Spotify (abre el navegador
y guarda el token en .spotify_cache).

    python common.py --archivo token_azure.json   -> token aparte para subir a Azure
"""
import json
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path

import anthropic
import spotipy
from dotenv import load_dotenv
from spotipy.oauth2 import SpotifyOauthError, SpotifyOAuth

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
# Dónde se guardan los datos (token, historial, estado, consumo). En Azure apunta a una carpeta temporal.
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR))
DATA_DIR.mkdir(parents=True, exist_ok=True)

CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
USAGE_FILE = DATA_DIR / "uso.csv"
# US$ por millón de tokens (entrada, salida). El razonamiento del modelo se cobra como salida.
PRECIOS = {"claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50), "claude-opus-5-5": (4.0, 20.0)}

SCOPES = " ".join([
    "user-top-read",
    "user-read-recently-played",
    "user-read-currently-playing",
    "user-read-playback-state",
    "user-modify-playback-state",
    "playlist-read-private",
    "playlist-modify-private",
    "playlist-modify-public",
    "user-library-read",
    "user-library-modify",
])


# ---------- Conexiones ----------

class SpotifyAuthNeeded(Exception):
    """El token de Spotify no existe o venció (Spotify los hace vencer a los 6 meses)."""


def get_spotify(headless: bool = False, cache_file: str = ".spotify_cache") -> spotipy.Spotify:
    auth = SpotifyOAuth(
        client_id=os.environ["SPOTIFY_CLIENT_ID"],
        client_secret=os.environ["SPOTIFY_CLIENT_SECRET"],
        # Spotify ya no acepta "localhost": tiene que ser 127.0.0.1
        redirect_uri=os.getenv("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8888/callback"),
        scope=SCOPES,
        cache_path=str(DATA_DIR / cache_file),
        open_browser=not headless,
    )
    if headless:
        # En la nube no hay navegador: si el token no sirve, avisamos en vez de quedarnos esperando
        try:
            token = auth.validate_token(auth.cache_handler.get_cached_token())
        except SpotifyOauthError as ex:
            raise SpotifyAuthNeeded(f"Spotify rechazó el token ({ex}).") from ex
        if not token:
            raise SpotifyAuthNeeded("No hay token de Spotify guardado.")
    return spotipy.Spotify(auth_manager=auth, requests_timeout=15)


def get_claude() -> anthropic.Anthropic:
    return anthropic.Anthropic()  # lee ANTHROPIC_API_KEY del entorno


def ask_claude_json(claude, system: str, prompt: str, schema: dict,
                    tool_name: str = "responder", max_tokens: int = 16000) -> dict:
    """Le pide a Claude una respuesta en JSON que cumple el schema (structured outputs).

    max_tokens es alto porque el modelo puede "pensar" antes de responder y ese
    razonamiento también cuenta: si se queda corto, el JSON sale cortado.
    """
    for intento in range(2):
        msg = claude.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"format": {"type": "json_schema", "schema": _strict(schema)}},
        )
        log_usage(tool_name, msg.usage)
        text = "".join(b.text for b in msg.content if b.type == "text")
        if msg.stop_reason != "max_tokens" and text:
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                pass
        print(f"  (respuesta incompleta de Claude, motivo: {msg.stop_reason}; reintentando...)")
        max_tokens *= 2
    raise RuntimeError("Claude no devolvió una respuesta completa después de 2 intentos")


def log_usage(label: str, usage) -> float:
    """Muestra y guarda en uso.csv cuántos tokens usó cada llamada y cuánto costó (estimado)."""
    pin, pout = PRECIOS.get(CLAUDE_MODEL, PRECIOS["claude-sonnet-5-5"])
    tin, tout = usage.input_tokens, usage.output_tokens
    usd = (tin * pin + tout * pout) / 1_000_000
    print(f"  Claude: {tin:,} tokens de entrada + {tout:,} de salida ≈ US$ {usd:.3f}".replace(",", "."))
    nuevo = not USAGE_FILE.exists()
    with USAGE_FILE.open("a", encoding="utf-8") as f:
        if nuevo:
            f.write("fecha,uso,modelo,tokens_entrada,tokens_salida,usd\n")
        f.write(f"{datetime.now():%Y-%m-%d %H:%M},{label},{CLAUDE_MODEL},{tin},{tout},{usd:.5f}\n")
    return usd


def total_spent() -> float:
    try:
        lines = USAGE_FILE.read_text(encoding="utf-8").splitlines()[1:]
        return sum(float(l.rsplit(",", 1)[1]) for l in lines if l)
    except FileNotFoundError:
        return 0.0


def _strict(schema):
    """Structured outputs pide additionalProperties: false en cada objeto."""
    if isinstance(schema, dict):
        schema = {k: _strict(v) for k, v in schema.items()}
        if schema.get("type") == "object":
            schema["additionalProperties"] = False
    elif isinstance(schema, list):
        schema = [_strict(v) for v in schema]
    return schema


# ---------- Spotify: lectura ----------

def fmt_track(t: dict) -> str:
    return f"{', '.join(a['name'] for a in t['artists'])} - {t['name']}"


def top_items(sp, kind: str, period: str = "medium_term", limit: int = 50) -> list:
    """kind: 'artists' o 'tracks'. period: short_term (~4 sem), medium_term (~6 meses), long_term (~1 año)."""
    fn = sp.current_user_top_artists if kind == "artists" else sp.current_user_top_tracks
    return fn(limit=limit, time_range=period)["items"]


def taste_profile(sp, period: str = "medium_term") -> str:
    """Resumen corto de tu gusto para pasarle a Claude como contexto."""
    artists = top_items(sp, "artists", period, 20)
    tracks = top_items(sp, "tracks", period, 20)
    lines = ["Artistas más escuchados:"]
    for a in artists:
        genres = ", ".join(a.get("genres") or []) or "sin género"
        lines.append(f"- {a['name']} ({genres})")
    lines.append("\nTemas más escuchados:")
    lines += [f"- {fmt_track(t)}" for t in tracks]
    return "\n".join(lines)


# ---------- Spotify: búsqueda y playlists ----------

def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]", "", s).strip()


def find_track(sp, artist: str, title: str):
    """Busca un tema concreto. Devuelve el objeto track o None.
    Ojo: desde 2026 la búsqueda trae como máximo 10 resultados."""
    queries = [f'track:"{title}" artist:"{artist}"', f"{artist} {title}"]
    for q in queries:
        items = sp.search(q=q, type="track", limit=10)["tracks"]["items"]
        for t in items:
            artist_names = [_norm(a["name"]) for a in t["artists"]]
            if any(_norm(artist) in n or n in _norm(artist) for n in artist_names):
                return t
    return None


def create_playlist(sp, name: str, description: str, uris: list, public: bool = False) -> dict:
    """Crea la playlist en tu cuenta (POST /me/playlists) y le agrega los temas."""
    pl = sp.current_user_playlist_create(name, public=public, description=description[:300])
    for i in range(0, len(uris), 100):
        sp.playlist_add_items(pl["id"], uris[i:i + 100])
    return pl


STATE_FILE = DATA_DIR / ".estado.json"


def _load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_state(state: dict):
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _my_playlists(sp):
    res = sp.current_user_playlists(limit=50)
    while res:
        yield from res["items"]
        res = sp.next(res) if res.get("next") else None


def get_or_create_playlist(sp, key: str, name: str, description: str) -> dict:
    """Devuelve una playlist fija (la misma en cada corrida). Si la borraste en Spotify, la vuelve a crear."""
    state = _load_state()
    saved_id = state.get(key)
    for pl in _my_playlists(sp):
        if pl["id"] == saved_id or (not saved_id and pl["name"] == name):
            state[key] = pl["id"]
            _save_state(state)
            return pl
    pl = sp.current_user_playlist_create(name, public=False, description=description[:300])
    state[key] = pl["id"]
    _save_state(state)
    return pl


def add_unique(sp, playlist_id: str, uris: list) -> list:
    """Agrega solo los temas que todavía no están en la playlist. Devuelve los agregados."""
    existing = set()
    res = sp.playlist_items(playlist_id, limit=100)
    while res:
        for e in res["items"]:
            item = e.get("item") or e.get("track") or {}  # Spotify renombró "track" a "item" en 2026
            if item.get("uri"):
                existing.add(item["uri"])
        res = sp.next(res) if res.get("next") else None
    new = list(dict.fromkeys(u for u in uris if u not in existing))
    for i in range(0, len(new), 100):
        sp.playlist_add_items(playlist_id, new[i:i + 100])
    return new


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Login en Spotify")
    p.add_argument("--archivo", default=".spotify_cache",
                   help="Dónde guardar el token (usá otro nombre para el de Azure, ej. token_azure.json)")
    a = p.parse_args()
    sp = get_spotify(cache_file=a.archivo)
    me = sp.current_user()
    print(f"Conectado a Spotify como: {me.get('display_name') or me['id']}")
    print(f"Token guardado en: {DATA_DIR / a.archivo}")
