"""Playlists por mood: describís lo que querés escuchar y Claude arma la playlist.

Ejemplos:
  python mood_playlist.py "tarde de lluvia, tranquilo pero no triste"
  python mood_playlist.py "para escalar, energía alta" -n 30
  python mood_playlist.py "rock nacional de los 80" --sin-gusto --dry-run
"""
import argparse

from common import (ask_claude_json, create_playlist, find_track, fmt_track,
                    get_claude, get_spotify, taste_profile)

SCHEMA = {
    "type": "object",
    "properties": {
        "nombre": {"type": "string", "description": "Nombre corto y creativo para la playlist"},
        "descripcion": {"type": "string", "description": "Una o dos frases"},
        "temas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "artista": {"type": "string"},
                    "titulo": {"type": "string"},
                },
                "required": ["artista", "titulo"],
            },
        },
    },
    "required": ["nombre", "descripcion", "temas"],
}

SYSTEM = (
    "Sos un curador musical. Armás playlists con temas que existen de verdad "
    "(artista y título exactos, tal como aparecen en Spotify). El pedido puede ser un mood, "
    "una actividad, una época, un género, una persona, una película o cualquier tema: "
    "interpretalo con lo que sabés. Cuidás el orden: que la playlist tenga una curva "
    "y no repita artistas seguidos."
)


def build(mood: str, n: int = 25, use_taste: bool = True, dry_run: bool = False):
    sp, claude = get_spotify(), get_claude()

    contexto = ""
    if use_taste:
        contexto = ("Este es el gusto del usuario. Usalo como punto de partida, "
                    "pero mezclá temas conocidos con descubrimientos (~60/40). Si el pedido es "
                    "sobre un tema concreto, el pedido manda por sobre su gusto:\n\n"
                    + taste_profile(sp) + "\n\n")

    # Pedimos de más porque algunos temas no se van a encontrar en Spotify
    pedido = n + 10
    print(f"Pidiéndole a Claude {pedido} temas para: «{mood}»...")
    res = ask_claude_json(
        claude, SYSTEM,
        f"{contexto}Armá una playlist de {pedido} temas para este pedido: {mood}",
        SCHEMA, tool_name="playlist",
    )

    uris, seen, faltantes = [], set(), []
    for t in res["temas"]:
        if len(uris) >= n:
            break
        track = find_track(sp, t["artista"], t["titulo"])
        if not track:
            faltantes.append(f"{t['artista']} - {t['titulo']}")
            continue
        if track["uri"] in seen:
            continue
        seen.add(track["uri"])
        uris.append(track["uri"])
        print(f"  ✓ {fmt_track(track)}")

    if faltantes:
        print(f"\nNo encontrados ({len(faltantes)}): " + "; ".join(faltantes))

    print(f"\n{res['nombre']} — {len(uris)} temas\n{res['descripcion']}")
    if dry_run or not uris:
        print("(dry run: no se creó la playlist)" if dry_run else "No hay temas para crear la playlist.")
        return res, uris, None

    pl = create_playlist(sp, res["nombre"], f"{res['descripcion']} · Hecha con Claude", uris)
    url = pl["external_urls"]["spotify"]
    print(f"\nPlaylist creada: {url}")
    return res, uris, url


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Playlist por mood con Claude + Spotify")
    p.add_argument("mood", help="Qué querés escuchar, en tus palabras")
    p.add_argument("-n", type=int, default=25, help="Cantidad de temas (default 25)")
    p.add_argument("--sin-gusto", action="store_true", help="No usar tu historial como referencia")
    p.add_argument("--dry-run", action="store_true", help="Mostrar los temas sin crear la playlist")
    a = p.parse_args()
    build(a.mood, a.n, use_taste=not a.sin_gusto, dry_run=a.dry_run)
