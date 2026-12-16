"""Wrapped a demanda: analiza lo que escuchás y genera un reporte HTML con gráficos.

  python wrapped.py                -> wrapped_AAAA-MM-DD.html (+ recomendaciones en Spotify)
  python wrapped.py --sin-claude   -> solo estadísticas, sin análisis de IA
  python wrapped.py --sin-playlist -> no agrega las recomendaciones a Spotify

Cada corrida suma tus últimas reproducciones a historial.json (Spotify solo da las
últimas 50), así el reloj de escucha se vuelve más preciso con el tiempo.
"""
import argparse
import json
import os
import webbrowser
from collections import Counter
from datetime import date, datetime
from statistics import median
from zoneinfo import ZoneInfo

from common import (DATA_DIR, add_unique, ask_claude_json, find_track, fmt_track, get_claude,
                    get_or_create_playlist, get_spotify, top_items)
from report import render

TZ = ZoneInfo(os.getenv("TZ_LOCAL", "America/Argentina/Buenos_Aires"))
HIST_FILE = DATA_DIR / "historial.json"
UNIFIED_NAME = "Descubrimientos de Claude"
PERIODOS = {"short_term": "Último mes", "medium_term": "Últimos 6 meses", "long_term": "Último año"}
DIMENSIONES = ["Energía", "Melancolía", "Bailable", "Nostalgia", "Romántico", "Explorador"]

SCHEMA = {
    "type": "object",
    "properties": {
        "titulo": {"type": "string", "description": "Un título corto y con gracia que resuma su perfil"},
        "resumen": {"type": "string", "description": "2-3 frases sobre su perfil musical"},
        "tema_firma": {
            "type": "object",
            "properties": {"artista": {"type": "string"}, "tema": {"type": "string"},
                           "por_que": {"type": "string"}},
            "required": ["artista", "tema", "por_que"],
            "description": "El tema de sus tops que mejor lo representa",
        },
        "perfil": {
            "type": "array",
            "items": {"type": "object",
                      "properties": {"dimension": {"type": "string", "enum": DIMENSIONES},
                                     "valor": {"type": "integer"}},
                      "required": ["dimension", "valor"]},
            "description": "Un valor de 0 a 100 para cada dimensión, estimado a partir de los temas",
        },
        "generos": {
            "type": "array",
            "items": {"type": "object",
                      "properties": {"genero": {"type": "string"}, "porcentaje": {"type": "integer"}},
                      "required": ["genero", "porcentaje"]},
            "description": "5-6 géneros principales con % aproximado (que sumen 100). Nombres cortos.",
        },
        "idiomas": {
            "type": "array",
            "items": {"type": "object",
                      "properties": {"idioma": {"type": "string"}, "porcentaje": {"type": "integer"}},
                      "required": ["idioma", "porcentaje"]},
            "description": "Idiomas en los que están cantados sus temas, con % aproximado (que sumen 100)",
        },
        "observaciones": {"type": "array", "items": {"type": "string"},
                          "description": "4 observaciones concretas y breves (máx. 2 frases cada una)"},
        "recomendaciones": {
            "type": "array",
            "items": {"type": "object",
                      "properties": {"artista": {"type": "string"}, "tema": {"type": "string"},
                                     "por_que": {"type": "string"}},
                      "required": ["artista", "tema", "por_que"]},
            "description": "10 descubrimientos reales que NO estén en sus tops; por_que en una frase",
        },
    },
    "required": ["titulo", "resumen", "tema_firma", "perfil", "generos", "idiomas",
                 "observaciones", "recomendaciones"],
}


# ---------- Datos ----------

def collect(sp) -> dict:
    me = sp.current_user()
    data = {"usuario": me.get("display_name") or me["id"], "artists": {}, "tracks": {}}
    for p in PERIODOS:
        data["artists"][p] = top_items(sp, "artists", p, 50)
        data["tracks"][p] = top_items(sp, "tracks", p, 50)
    data["recent"] = sp.current_user_recently_played(limit=50)["items"]
    data["history"] = update_history(data["recent"])
    return data


def _local(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TZ)


def update_history(recent: list) -> list:
    """Junta las reproducciones nuevas con las guardadas (sin repetir) y devuelve todo."""
    try:
        hist = json.loads(HIST_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        hist = []
    seen = {h["played_at"] for h in hist}
    for it in recent:
        if it["played_at"] not in seen:
            hist.append({"played_at": it["played_at"], "tema": fmt_track(it["track"])})
    hist.sort(key=lambda h: h["played_at"])
    HIST_FILE.write_text(json.dumps(hist, ensure_ascii=False, indent=1), encoding="utf-8")
    return hist


def _year(t: dict):
    y = (t.get("album", {}).get("release_date") or "")[:4]
    return int(y) if y.isdigit() else None


def _rank(items: list) -> dict:
    return {a["name"]: i + 1 for i, a in enumerate(items)}


def stats(data: dict) -> dict:
    A, T = data["artists"], data["tracks"]
    top6 = T["medium_term"]
    hoy = date.today().year

    # Edad de la música (años desde el lanzamiento)
    con_año = [(t, _year(t)) for t in top6 if _year(t)]
    edades = [hoy - y for _, y in con_año]
    mas_viejo = min(con_año, key=lambda x: x[1]) if con_año else None

    # Concentración y colaboraciones
    top5 = {a["name"] for a in A["medium_term"][:5]}
    principales = [t["artists"][0]["name"] for t in top6 if t["artists"]]
    concentracion = round(100 * sum(n in top5 for n in principales) / len(principales)) if principales else 0
    feats = round(100 * sum(len(t["artists"]) > 1 for t in top6) / len(top6)) if top6 else 0

    # Rankings por período (para el gráfico de movimientos)
    r_mes, r_6m, r_año = _rank(A["short_term"]), _rank(A["medium_term"]), _rank(A["long_term"])
    bump = [{"artista": a["name"], "rangos": [r_año.get(a["name"]), r_6m.get(a["name"]), r_mes.get(a["name"])]}
            for a in A["short_term"][:8]]
    suben = sorted(
        [{"artista": n, "antes": r_año.get(n), "ahora": r}
         for n, r in r_mes.items() if r <= 20 and (r_año.get(n) or 99) - r >= 5],
        key=lambda x: (x["antes"] or 99) - x["ahora"], reverse=True)[:5]
    bajan = sorted(
        [{"artista": n, "antes": r, "ahora": r_mes.get(n)}
         for n, r in r_año.items() if r <= 15 and (r_mes.get(n) or 99) - r >= 5],
        key=lambda x: (x["ahora"] or 99) - x["antes"], reverse=True)[:5]

    a_short, a_med, a_long = list(r_mes), list(r_6m), list(r_año)

    # Reloj de escucha (historial acumulado)
    hist = data["history"]
    locales = [_local(h["played_at"]) for h in hist]
    horas = Counter(d.hour for d in locales)
    dias = Counter(d.weekday() for d in locales)
    repetido = Counter(h["tema"] for h in hist).most_common(1)

    return {
        "edad_mediana": round(median(edades)) if edades else None,
        "mas_viejo": {"tema": fmt_track(mas_viejo[0]), "año": mas_viejo[1]} if mas_viejo else None,
        "años": [{"año": y, "tema": fmt_track(t)} for t, y in con_año],
        "variedad": len(set(principales)),
        "temas_top": len(top6),
        "concentracion": concentracion,
        "feats": feats,
        "bump": bump,
        "suben": suben,
        "bajan": bajan,
        "fieles": [a for a in a_short if a in a_long and a in a_med][:10],
        "nuevos": [a for a in a_short if a not in a_long and a not in a_med][:10],
        "olvidados": [a for a in a_long[:20] if a not in a_short][:10],
        "generos_spotify": Counter(g for a in A["medium_term"] for g in (a.get("genres") or [])).most_common(6),
        "horas": [horas.get(h, 0) for h in range(24)],
        "dias": [dias.get(d, 0) for d in range(7)],
        "reproducciones": len(hist),
        "rango": (locales[0].strftime("%d/%m/%Y"), locales[-1].strftime("%d/%m/%Y")) if locales else None,
        "repetido": {"tema": repetido[0][0], "veces": repetido[0][1]} if repetido and repetido[0][1] > 1 else None,
    }


def summary_for_claude(data: dict, s: dict) -> str:
    out = []
    for p, label in PERIODOS.items():
        out.append(f"## {label}\nArtistas: " + ", ".join(a["name"] for a in data["artists"][p][:20]))
        out.append("Temas: " + "; ".join(fmt_track(t) for t in data["tracks"][p][:25]))
    out.append("\nÚltimos temas escuchados: " + "; ".join(fmt_track(i["track"]) for i in data["recent"][:20]))
    resumen = {k: s[k] for k in ("edad_mediana", "mas_viejo", "variedad", "concentracion", "feats",
                                 "suben", "bajan", "fieles", "nuevos", "olvidados")}
    out.append("\nEstadísticas calculadas:\n" + json.dumps(resumen, ensure_ascii=False))
    out.append(f"\nLos horarios salen de solo {s['reproducciones']} reproducciones: no saques "
               "conclusiones sobre a qué hora escucha.")
    return "\n".join(out)


# ---------- Spotify ----------

def save_recommendations(sp, recs: list) -> str:
    """Agrega las recomendaciones a una única playlist que se va acumulando corrida a corrida."""
    uris, faltan = [], []
    for r in recs:
        t = find_track(sp, r["artista"], r["tema"])
        (uris.append(t["uri"]) if t else faltan.append(f"{r['artista']} - {r['tema']}"))
    pl = get_or_create_playlist(sp, "playlist_descubrimientos", UNIFIED_NAME,
                                "Todas las recomendaciones de mis Wrapped · Hecha con Claude")
    nuevos = add_unique(sp, pl["id"], uris)
    print(f"«{UNIFIED_NAME}»: {len(nuevos)} temas nuevos agregados"
          + (f" (ya estaban: {len(uris) - len(nuevos)})" if len(uris) > len(nuevos) else ""))
    if faltan:
        print("No encontrados en Spotify: " + "; ".join(faltan))
    return pl["external_urls"]["spotify"]


def save_history(sp=None) -> int:
    """Solo guarda las últimas reproducciones en el historial (sin Claude, gratis). Devuelve cuántas nuevas."""
    sp = sp or get_spotify()
    antes = len(json.loads(HIST_FILE.read_text(encoding="utf-8"))) if HIST_FILE.exists() else 0
    hist = update_history(sp.current_user_recently_played(limit=50)["items"])
    nuevas = len(hist) - antes
    print(f"Historial: {nuevas} reproducciones nuevas ({len(hist)} en total)")
    return nuevas


def generate(use_claude: bool = True, playlist: bool = True, sp=None) -> dict:
    """Arma el Wrapped y devuelve la ruta del HTML y un resumen (para el mail)."""
    sp = sp or get_spotify()
    print("Bajando tus datos de Spotify...")
    data = collect(sp)
    s = stats(data)

    ai = None
    if use_claude:
        print("Claude está analizando tu música...")
        ai = ask_claude_json(
            get_claude(),
            "Sos un analista musical con buen ojo y algo de humor. Escribís en español rioplatense, "
            "breve y concreto. Basate solo en los datos; las recomendaciones tienen que ser temas reales.",
            summary_for_claude(data, s), SCHEMA, tool_name="wrapped",
        )

    playlist_url = None
    if ai and playlist:
        playlist_url = save_recommendations(sp, ai["recomendaciones"])

    out = DATA_DIR / f"wrapped_{date.today():%Y-%m-%d}.html"
    out.write_text(render(data, s, ai, playlist_url, UNIFIED_NAME), encoding="utf-8")
    print(f"Listo: {out}")
    star = (data["artists"]["short_term"] or data["artists"]["medium_term"] or [{}])[0]
    song = (data["tracks"]["short_term"] or data["tracks"]["medium_term"] or [None])[0]
    return {"path": out, "usuario": data["usuario"], "ai": ai, "playlist_url": playlist_url,
            "artista": star.get("name"), "tema": fmt_track(song) if song else None, "stats": s}


def main(use_claude: bool = True, open_file: bool = True, playlist: bool = True):
    out = generate(use_claude, playlist)["path"]
    if open_file:
        webbrowser.open(out.as_uri())
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Wrapped a demanda con Spotify + Claude")
    p.add_argument("--sin-claude", action="store_true", help="Solo estadísticas, sin usar la API de Claude")
    p.add_argument("--sin-playlist", action="store_true",
                   help=f"No agregar las recomendaciones a «{UNIFIED_NAME}»")
    p.add_argument("--no-abrir", action="store_true", help="No abrir el navegador")
    a = p.parse_args()
    main(use_claude=not a.sin_claude, open_file=not a.no_abrir, playlist=not a.sin_playlist)
