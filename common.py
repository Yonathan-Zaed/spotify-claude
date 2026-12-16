"""Shared building blocks: Spotify and Claude clients, playlists and local state.

Run `python common.py` once to log in to Spotify (opens the browser and saves the
token to .spotify_cache).

    python common.py --file token_azure.json   -> separate token to upload to Azure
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
# Where data lives (token, history, state, usage). In Azure it points to a temp folder.
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR))
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Data files were renamed from Spanish to English; old copies are migrated on first use.
LEGACY_FILES = {"uso.csv": "usage.csv", ".estado.json": ".state.json", "historial.json": "history.json"}


def migrate_legacy_files():
    for old, new in LEGACY_FILES.items():
        if (DATA_DIR / old).exists() and not (DATA_DIR / new).exists():
            (DATA_DIR / old).rename(DATA_DIR / new)


migrate_legacy_files()

CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
USAGE_FILE = DATA_DIR / "usage.csv"
STATE_FILE = DATA_DIR / ".state.json"
# USD per million tokens (input, output). The model's reasoning is billed as output.
PRICES = {"claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50), "claude-opus-5-5": (4.0, 20.0)}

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


# ---------- Clients ----------

class SpotifyAuthNeeded(Exception):
    """The Spotify token is missing or expired (Spotify expires them after 6 months)."""


def get_spotify(headless: bool = False, cache_file: str = ".spotify_cache") -> spotipy.Spotify:
    auth = SpotifyOAuth(
        client_id=os.environ["SPOTIFY_CLIENT_ID"],
        client_secret=os.environ["SPOTIFY_CLIENT_SECRET"],
        # Spotify no longer accepts "localhost": it has to be 127.0.0.1
        redirect_uri=os.getenv("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8888/callback"),
        scope=SCOPES,
        cache_path=str(DATA_DIR / cache_file),
        open_browser=not headless,
    )
    if headless:
        # No browser in the cloud: fail with a clear error instead of waiting for a login
        try:
            token = auth.validate_token(auth.cache_handler.get_cached_token())
        except SpotifyOauthError as ex:
            raise SpotifyAuthNeeded(f"Spotify rechazó el token ({ex}).") from ex
        if not token:
            raise SpotifyAuthNeeded("No hay token de Spotify guardado.")
    return spotipy.Spotify(auth_manager=auth, requests_timeout=15)


def get_claude() -> anthropic.Anthropic:
    return anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment


def ask_claude_json(claude, system: str, prompt: str, schema: dict,
                    label: str = "claude", max_tokens: int = 16000) -> dict:
    """Asks Claude for a JSON answer that matches `schema` (structured outputs).

    max_tokens is high because the model may reason before answering and that
    counts too: if it runs out, the JSON comes back truncated (then we retry).
    """
    for _ in range(2):
        msg = claude.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"format": {"type": "json_schema", "schema": _strict(schema)}},
        )
        log_usage(label, msg.usage)
        text = "".join(b.text for b in msg.content if b.type == "text")
        if msg.stop_reason != "max_tokens" and text:
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                pass
        print(f"  (respuesta incompleta de Claude, motivo: {msg.stop_reason}; reintentando...)")
        max_tokens *= 2
    raise RuntimeError("Claude did not return a complete answer after 2 attempts")


def log_usage(label: str, usage) -> float:
    """Prints and appends to usage.csv the tokens and estimated cost of each call."""
    pin, pout = PRICES.get(CLAUDE_MODEL, PRICES["claude-sonnet-5-5"])
    tin, tout = usage.input_tokens, usage.output_tokens
    usd = (tin * pin + tout * pout) / 1_000_000
    print(f"  Claude: {tin:,} tokens de entrada + {tout:,} de salida ≈ US$ {usd:.3f}".replace(",", "."))
    new_file = not USAGE_FILE.exists()
    with USAGE_FILE.open("a", encoding="utf-8") as f:
        if new_file:
            f.write("date,task,model,input_tokens,output_tokens,usd\n")
        f.write(f"{datetime.now():%Y-%m-%d %H:%M},{label},{CLAUDE_MODEL},{tin},{tout},{usd:.5f}\n")
    return usd


def total_spent() -> float:
    try:
        lines = USAGE_FILE.read_text(encoding="utf-8").splitlines()[1:]
        return sum(float(line.rsplit(",", 1)[1]) for line in lines if line)
    except FileNotFoundError:
        return 0.0


def _strict(schema):
    """Structured outputs require additionalProperties: false on every object."""
    if isinstance(schema, dict):
        schema = {k: _strict(v) for k, v in schema.items()}
        if schema.get("type") == "object":
            schema["additionalProperties"] = False
    elif isinstance(schema, list):
        schema = [_strict(v) for v in schema]
    return schema


# ---------- Spotify: reading ----------

def fmt_track(t: dict) -> str:
    return f"{', '.join(a['name'] for a in t['artists'])} - {t['name']}"


def top_items(sp, kind: str, period: str = "medium_term", limit: int = 50) -> list:
    """kind: 'artists' or 'tracks'. period: short_term (~4 weeks), medium_term (~6 months), long_term (~1 year)."""
    fn = sp.current_user_top_artists if kind == "artists" else sp.current_user_top_tracks
    return fn(limit=limit, time_range=period)["items"]


def taste_profile(sp, period: str = "medium_term") -> str:
    """Short summary of the user's taste, passed to Claude as context."""
    artists = top_items(sp, "artists", period, 20)
    tracks = top_items(sp, "tracks", period, 20)
    lines = ["Top artists:"]
    for a in artists:
        genres = ", ".join(a.get("genres") or []) or "no genre"
        lines.append(f"- {a['name']} ({genres})")
    lines.append("\nTop tracks:")
    lines += [f"- {fmt_track(t)}" for t in tracks]
    return "\n".join(lines)


# ---------- Spotify: search and playlists ----------

def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]", "", s).strip()


def find_track(sp, artist: str, title: str):
    """Finds a specific track. Returns the track object or None.
    Note: since 2026, search returns at most 10 results."""
    queries = [f'track:"{title}" artist:"{artist}"', f"{artist} {title}"]
    for q in queries:
        items = sp.search(q=q, type="track", limit=10)["tracks"]["items"]
        for t in items:
            artist_names = [_norm(a["name"]) for a in t["artists"]]
            if any(_norm(artist) in n or n in _norm(artist) for n in artist_names):
                return t
    return None


def create_playlist(sp, name: str, description: str, uris: list, public: bool = False) -> dict:
    """Creates the playlist in the user's account (POST /me/playlists) and adds the tracks."""
    pl = sp.current_user_playlist_create(name, public=public, description=description[:300])
    for i in range(0, len(uris), 100):
        sp.playlist_add_items(pl["id"], uris[i:i + 100])
    return pl


def _load_state() -> dict:
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    if "playlist_descubrimientos" in state:  # key used by older versions
        state.setdefault("discoveries_playlist", state.pop("playlist_descubrimientos"))
    return state


def _save_state(state: dict):
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _my_playlists(sp):
    res = sp.current_user_playlists(limit=50)
    while res:
        yield from res["items"]
        res = sp.next(res) if res.get("next") else None


def _in_library(sp, playlist_id: str) -> bool:
    """True if the playlist is still in the user's library (deleting it in Spotify removes it)."""
    try:
        return bool(sp.current_user_saved_items([f"spotify:playlist:{playlist_id}"])[0])
    except Exception:
        # Fallback: scan the user's playlists
        return any(pl["id"] == playlist_id for pl in _my_playlists(sp))


def get_or_create_playlist(sp, key: str, name: str, description: str) -> dict:
    """Returns a fixed playlist (the same one on every run), tracked by ID so renaming it is fine.

    The ID can be pinned with an env var (e.g. DISCOVERIES_PLAYLIST_ID) so the local app and
    the cloud jobs always write to the same playlist. If it was deleted in Spotify, a new one is created.
    """
    state = _load_state()
    candidates = [c for c in (os.getenv(f"{key.upper()}_ID"), state.get(key)) if c]
    for pid in dict.fromkeys(candidates):
        if _in_library(sp, pid):
            pl = sp.playlist(pid, fields="id,name,external_urls")
            state[key] = pid
            _save_state(state)
            return pl
    if not candidates:
        # First run: reuse an existing playlist with the same name instead of creating a duplicate
        for pl in _my_playlists(sp):
            if pl["name"] == name:
                state[key] = pl["id"]
                _save_state(state)
                return pl
    pl = sp.current_user_playlist_create(name, public=False, description=description[:300])
    state[key] = pl["id"]
    _save_state(state)
    return pl


def add_unique(sp, playlist_id: str, uris: list) -> list:
    """Adds only the tracks that are not in the playlist yet. Returns the added URIs."""
    existing = set()
    res = sp.playlist_items(playlist_id, limit=100)
    while res:
        for e in res["items"]:
            item = e.get("item") or e.get("track") or {}  # Spotify renamed "track" to "item" in 2026
            if item.get("uri"):
                existing.add(item["uri"])
        res = sp.next(res) if res.get("next") else None
    new = list(dict.fromkeys(u for u in uris if u not in existing))
    for i in range(0, len(new), 100):
        sp.playlist_add_items(playlist_id, new[i:i + 100])
    return new


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Log in to Spotify")
    p.add_argument("--file", "--archivo", dest="file", default=".spotify_cache",
                   help="Where to save the token (use another name for Azure, e.g. token_azure.json)")
    a = p.parse_args()
    sp = get_spotify(cache_file=a.file)
    me = sp.current_user()
    print(f"Conectado a Spotify como: {me.get('display_name') or me['id']}")
    print(f"Token guardado en: {DATA_DIR / a.file}")
