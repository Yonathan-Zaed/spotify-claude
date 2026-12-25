"""Shared building blocks: Spotify and Claude clients, playlists and per-user state.

Run `python common.py` once to log in to Spotify (opens the browser and saves the
token to .spotify_cache).

    python common.py --file token_azure.json   -> separate token to upload to Azure

Every data file (token, state, history, usage) lives in a per-user folder given by
`paths()`. Single-user tools use DATA_DIR; the web app and cloud jobs switch folders
per user with `use_paths()` (a context variable, so threads don't step on each other).
"""
import contextlib
import contextvars
import json
import os
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import anthropic
import spotipy
from dotenv import load_dotenv
from spotipy.oauth2 import SpotifyOauthError, SpotifyOAuth

from i18n import lang, t

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
# Where data lives (token, history, state, usage). In Azure it points to a temp folder.
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR))
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Data files were renamed from Spanish to English; old copies are migrated on first use.
LEGACY_FILES = {"uso.csv": "usage.csv", ".estado.json": ".state.json", "historial.json": "history.json"}


def migrate_legacy_files(root: Path | None = None):
    root = root or DATA_DIR
    for old, new in LEGACY_FILES.items():
        if (root / old).exists() and not (root / new).exists():
            (root / old).rename(root / new)


migrate_legacy_files()


class UserPaths:
    """Where one user's files live."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.token = self.root / ".spotify_cache"
        self.state = self.root / ".state.json"
        self.history = self.root / "history.json"
        self.usage = self.root / "usage.csv"
        self.profile = self.root / "profile.json"
        self.recommendations = self.root / "recommendations.json"


_CURRENT = contextvars.ContextVar("user_paths", default=None)


def paths() -> UserPaths:
    return _CURRENT.get() or UserPaths(DATA_DIR)


def use_paths(root: Path) -> UserPaths:
    """Points every data file of the current thread/context to `root`."""
    p = UserPaths(root)
    _CURRENT.set(p)
    return p


@contextlib.contextmanager
def paths_at(root: Path):
    """Like use_paths, but restores the previous folder when the block ends."""
    token = _CURRENT.set(UserPaths(root))
    try:
        yield _CURRENT.get()
    finally:
        _CURRENT.reset(token)


MULTIUSER = os.getenv("MULTIUSER") == "1"
# The servers run in UTC: dates, the daily AI limit and the weekly suggestions follow local time instead
LOCAL_TZ = ZoneInfo(os.getenv("TZ_LOCAL", "America/Argentina/Buenos_Aires"))


def now_local() -> datetime:
    return datetime.now(LOCAL_TZ)


def today_local() -> date:
    return now_local().date()
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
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


def spotify_oauth(cache_path: Path | None = None, headless: bool = False, cache_handler=None) -> SpotifyOAuth:
    return SpotifyOAuth(
        client_id=os.environ["SPOTIFY_CLIENT_ID"],
        client_secret=os.environ["SPOTIFY_CLIENT_SECRET"],
        # Spotify no longer accepts "localhost": it has to be 127.0.0.1 (or https in the cloud)
        redirect_uri=os.getenv("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8888/callback"),
        scope=SCOPES,
        cache_path=str(cache_path) if cache_path and not cache_handler else None,
        cache_handler=cache_handler,
        open_browser=not headless,
    )


def get_spotify(headless: bool = False, cache_file: str | None = None) -> spotipy.Spotify:
    auth = spotify_oauth(paths().root / cache_file if cache_file else paths().token, headless)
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
        print(t(f"  (respuesta incompleta de Claude, motivo: {msg.stop_reason}; reintentando...)",
                f"  (incomplete answer from Claude, reason: {msg.stop_reason}; retrying...)"))
        max_tokens *= 2
    raise RuntimeError("Claude did not return a complete answer after 2 attempts")


def log_usage(label: str, usage) -> float:
    """Prints and appends to usage.csv the tokens and estimated cost of each call."""
    pin, pout = PRICES.get(CLAUDE_MODEL, PRICES["claude-sonnet-5-5"])
    tin, tout = usage.input_tokens, usage.output_tokens
    usd = (tin * pin + tout * pout) / 1_000_000
    line = t(f"  Claude: {tin:,} tokens de entrada + {tout:,} de salida ≈ US$ {usd:.3f}",
             f"  Claude: {tin:,} input tokens + {tout:,} output tokens ≈ US$ {usd:.3f}")
    print(line.replace(",", ".") if lang() == "es" else line)
    usage_file = paths().usage
    new_file = not usage_file.exists()
    with usage_file.open("a", encoding="utf-8") as f:
        if new_file:
            f.write("date,task,model,input_tokens,output_tokens,usd\n")
        f.write(f"{now_local():%Y-%m-%d %H:%M},{label},{CLAUDE_MODEL},{tin},{tout},{usd:.5f}\n")
    return usd


def _usage_rows(usage_csv: str) -> list:
    return [line.split(",") for line in usage_csv.splitlines()[1:] if line]


def total_spent(usage_csv: str | None = None) -> float:
    """Total estimated USD in a usage.csv (the current user's by default)."""
    if usage_csv is None:
        f = paths().usage
        usage_csv = f.read_text(encoding="utf-8") if f.exists() else ""
    return sum(float(r[-1]) for r in _usage_rows(usage_csv))


def calls_today(usage_csv: str) -> int:
    """How many Claude calls a usage.csv has for today (a retried call counts twice: it cost twice)."""
    today = f"{now_local():%Y-%m-%d}"
    return sum(1 for r in _usage_rows(usage_csv) if r[0].startswith(today))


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

# Playlist ideas shown under the request box (UI text, in Spanish). 4 of them, rotating every week.
SUGGESTIONS = [
    "tarde de lluvia, tranquilo pero no triste", "para entrenar, energía alta", "rock nacional de los 80",
    "para manejar de noche", "domingo a la mañana con mate", "previa con amigos antes de salir",
    "para concentrarme estudiando, sin letra", "cumbia para la previa", "himnos de los 2000 que sabés de memoria",
    "temas tristes para cantar a los gritos", "viaje en ruta hacia la costa", "para cocinar algo rico",
    "indie suave para trabajar", "pop latino para bailar en casa", "lo-fi para leer", "canciones de películas de los 90",
    "para correr 5 km", "verano en la pileta", "acústicos para una noche tranquila", "electrónica para arrancar el día",
    "baladas en español de los 90", "temas que suenan a viaje en tren", "para limpiar la casa con energía",
    "rap en español", "clásicos del rock que todos conocen", "para dormirme sin pensar en nada",
    "soundtrack de videojuegos para concentrarme", "temas que suenan a final de película",
    "música para una cena con amigos", "R&B para la noche", "para escalar, energía alta",
    "temas de cuando tenía 15 años", "jazz moderno para un café", "canciones felices sin ser empalagosas",
    "pop de los 2010 para cantar en el auto", "folk y guitarras para una tarde de sol", "reggaetón viejo, del bueno",
    "para el último día de vacaciones", "punk y pop punk de los 2000", "temas instrumentales épicos",
]

SUGGESTIONS_EN = [   # same order as SUGGESTIONS, so both languages show the same ideas each week
    "rainy afternoon, calm but not sad", "for working out, high energy", "80s Argentine rock",
    "for driving at night", "slow Sunday morning", "pregame with friends before going out",
    "for focusing while studying, no lyrics", "cumbia for the pregame", "2000s anthems you know by heart",
    "sad songs to scream along to", "road trip to the coast", "for cooking something nice",
    "soft indie for working", "Latin pop to dance at home", "lo-fi for reading", "90s movie songs",
    "for a 5K run", "summer by the pool", "acoustic songs for a quiet night", "electronic to start the day",
    "90s Spanish-language ballads", "songs that feel like a train ride", "for cleaning the house with energy",
    "Spanish-language rap", "rock classics everybody knows", "to fall asleep without thinking",
    "video game soundtracks for focusing", "songs that feel like the end of a movie",
    "music for dinner with friends", "R&B for the night", "for climbing, high energy",
    "songs from when I was 15", "modern jazz for a coffee", "happy songs that aren't cheesy",
    "2010s pop to sing in the car", "folk and guitars for a sunny afternoon", "old-school reggaeton, the good stuff",
    "for the last day of vacation", "2000s punk and pop punk", "epic instrumental tracks",
]


def weekly_suggestions(n: int = 4, today=None) -> list:
    """The same n suggestions all week, a different set the next week (changes on Mondays)."""
    import random
    weeks = ((today or now_local()).date() - date(2024, 1, 1)).days // 7   # 2024-01-01 is a Monday
    per_cycle = len(SUGGESTIONS) // n            # go through the whole list before repeating any idea
    cycle, pos = divmod(weeks, per_cycle)
    order = list(range(len(SUGGESTIONS)))
    random.Random(cycle).shuffle(order)
    texts = SUGGESTIONS_EN if lang() == "en" else SUGGESTIONS
    return [texts[i] for i in order[pos * n:(pos + 1) * n]]


AVG_TRACK_MIN = 3.5  # typical song length, used for duration estimates


def fmt_duration(minutes: float) -> str:
    """'35 min', '1 h 10 min' (rounded to 5 minutes)."""
    m = max(5, int(5 * round(minutes / 5)))
    return f"{m} min" if m < 60 else f"{m // 60} h" + (f" {m % 60} min" if m % 60 else "")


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
        wanted = _norm(artist)
        for item in items:
            artist_names = [n for n in (_norm(a["name"]) for a in item["artists"]) if n]
            if not wanted or not artist_names:   # non-Latin names normalize to "": compare as written
                if any(a["name"].casefold() == artist.casefold() for a in item["artists"]):
                    return item
                continue
            if any(wanted in n or n in wanted for n in artist_names):
                return item
    return None


def create_playlist(sp, name: str, description: str, uris: list, public: bool = False) -> dict:
    """Creates the playlist in the user's account (POST /me/playlists) and adds the tracks."""
    pl = sp.current_user_playlist_create(name, public=public, description=description[:300])
    for i in range(0, len(uris), 100):
        sp.playlist_add_items(pl["id"], uris[i:i + 100])
    return pl


def _load_state() -> dict:
    try:
        state = json.loads(paths().state.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    if "playlist_descubrimientos" in state:  # key used by older versions
        state.setdefault("discoveries_playlist", state.pop("playlist_descubrimientos"))
    return state


def _save_state(state: dict):
    paths().state.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _is_owner() -> bool:
    try:
        return bool(json.loads(paths().profile.read_text(encoding="utf-8")).get("owner"))
    except (FileNotFoundError, json.JSONDecodeError):
        return False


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
    # The env pin belongs to the app owner: in multi-user mode it only applies to their account
    pinned = os.getenv(f"{key.upper()}_ID") if (not MULTIUSER or _is_owner()) else None
    candidates = [c for c in (pinned, state.get(key)) if c]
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


def playlist_tracks(sp, playlist_id: str) -> list:
    """All track objects in a playlist (follows pagination)."""
    tracks = []
    res = sp.playlist_items(playlist_id, limit=100)
    while res:
        for e in res["items"]:
            item = e.get("item") or e.get("track") or {}  # Spotify renamed "track" to "item" in 2026
            if item.get("uri"):
                tracks.append(item)
        res = sp.next(res) if res.get("next") else None
    return tracks


def add_unique(sp, playlist_id: str, uris: list) -> list:
    """Adds only the tracks that are not in the playlist yet. Returns the added URIs."""
    existing = {t["uri"] for t in playlist_tracks(sp, playlist_id)}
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
    print(f"Token guardado en: {paths().root / a.file}")
