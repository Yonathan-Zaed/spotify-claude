"""Builds the Wrapped HTML: layout + SVG charts, no external libraries. User-facing text is in Spanish."""
import html
import math
from datetime import date
from statistics import median

e = html.escape

# Categorical palette validated for the dark background (fixed order, never cycled)
PALETTE = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
ACC = "#9887ef"          # single-series color
SURFACE = "#221c3a"
WEEKDAYS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]


def _img(obj: dict, small: bool = False) -> str:
    imgs = obj.get("images") or obj.get("album", {}).get("images") or []
    if not imgs:
        return ""
    return imgs[-1]["url"] if small else imgs[0]["url"]


def _avatar(name: str, url: str, size: int = 44) -> str:
    if url:
        return f"<img class='av' src='{e(url)}' alt='' width='{size}' height='{size}' loading='lazy'>"
    initials = "".join(w[0] for w in name.split()[:2]).upper()
    return f"<span class='av av-empty' style='width:{size}px;height:{size}px'>{e(initials)}</span>"


# ---------- Charts ----------

def bump_chart(rows: list) -> str:
    """How this month's top 8 artists moved compared with 6 months and a year ago."""
    if not rows:
        return ""
    W, H, top_n = 660, 360, 10
    xs = [70, 250, 430]
    y = lambda r: 34 + (r - 1) * 28 if r and r <= top_n else 34 + top_n * 28 + 10
    out_y = y(None)
    parts = [f"<line x1='{xs[0]}' x2='{xs[2]}' y1='{out_y}' y2='{out_y}' class='grid' stroke-dasharray='2 4'/>",
             f"<text x='{xs[0] - 14}' y='{out_y + 4}' class='axis' text-anchor='end'>+10</text>"]
    for r in range(1, top_n + 1):
        parts.append(f"<text x='{xs[0] - 14}' y='{y(r) + 4}' class='axis' text-anchor='end'>#{r}</text>")
    for x, label in zip(xs, ["Hace un año", "Hace 6 meses", "Este mes"]):
        parts.append(f"<text x='{x}' y='14' class='axis' text-anchor='middle'>{label}</text>")
    for i, row in enumerate(rows):
        c = PALETTE[i % len(PALETTE)]
        rk = row["ranks"]
        for j in range(2):
            dashed = "" if (rk[j] and rk[j] <= top_n and rk[j + 1] and rk[j + 1] <= top_n) else " stroke-dasharray='4 4'"
            parts.append(f"<line x1='{xs[j]}' y1='{y(rk[j])}' x2='{xs[j + 1]}' y2='{y(rk[j + 1])}' "
                         f"stroke='{c}' stroke-width='2.5' stroke-linecap='round'{dashed}/>")
        for j, per in enumerate(["hace un año", "hace 6 meses", "este mes"]):
            tip = f"{row['artist']}: " + (f"#{rk[j]} {per}" if rk[j] else f"fuera del top 50 {per}")
            parts.append(f"<circle cx='{xs[j]}' cy='{y(rk[j])}' r='6' fill='{c}' stroke='{SURFACE}' "
                         f"stroke-width='2' data-tip='{e(tip)}'/>")
        parts.append(f"<text x='{xs[2] + 14}' y='{y(rk[2]) + 4}' class='lbl'>{e(row['artist'][:24])}</text>")
    return f"<svg viewBox='0 0 {W} {H}' class='chart bump' role='img' aria-label='Movimiento de tus artistas en el ranking'>{''.join(parts)}</svg>"


def year_dots(items: list) -> str:
    """Each dot is a track from the top list, placed on its release year."""
    if not items:
        return "<p class='muted'>Sin datos de lanzamiento.</p>"
    ys = [i["year"] for i in items]
    y0, y1 = min(ys), max(ys)
    y0 = min(y0, y1 - 10)
    n = y1 - y0 + 1
    W, left, right = 900, 20, 20
    colw = (W - left - right) / n
    r = max(3.0, min(7.0, colw / 2 - 1))
    step = 2 * r + 2
    by_year = {}
    for it in sorted(items, key=lambda i: i["track"]):
        by_year.setdefault(it["year"], []).append(it)
    max_stack = max(len(v) for v in by_year.values())
    base = 20 + max_stack * step
    H = base + 34
    cx = lambda yr: left + (yr - y0 + 0.5) * colw
    parts = [f"<line x1='{left}' x2='{W - right}' y1='{base}' y2='{base}' class='grid'/>"]
    for yr in range(y0, y1 + 1):
        near_decade = any(abs(yr - d) < 5 for d in range(y0 - y0 % 10, y1 + 10, 10) if d != yr and y0 <= d <= y1)
        if yr % 10 == 0 or ((yr == y0 or yr == y1) and not near_decade):
            parts.append(f"<text x='{cx(yr)}' y='{base + 20}' class='axis' text-anchor='middle'>{yr}</text>")
    med = median(ys)
    parts.append(f"<line x1='{cx(med)}' x2='{cx(med)}' y1='8' y2='{base}' stroke='#f4f0ff' "
                 f"stroke-opacity='.35' stroke-dasharray='3 4'/>"
                 f"<text x='{cx(med) + 6}' y='16' class='axis'>mediana: {int(med)}</text>")
    for yr, its in by_year.items():
        for k, it in enumerate(its):
            parts.append(f"<circle cx='{cx(yr):.1f}' cy='{base - r - 2 - k * step:.1f}' r='{r:.1f}' fill='{ACC}' "
                         f"data-tip='{e(it['track'])} ({yr})'/>")
    return f"<svg viewBox='0 0 {W} {H}' class='chart years' role='img' aria-label='Año de lanzamiento de tus temas'>{''.join(parts)}</svg>"


def clock(hours: list) -> str:
    """24-hour clock: the longer the bar, the more you listened at that hour."""
    total = sum(hours)
    if not total:
        return "<p class='muted'>Todavía no hay historial.</p>"
    C, r0, r1 = 150, 46, 128
    top = max(hours)
    parts = [f"<circle cx='{C}' cy='{C}' r='{r1}' class='ring'/>",
             f"<circle cx='{C}' cy='{C}' r='{(r0 + r1) / 2}' class='ring'/>"]
    for h, v in enumerate(hours):
        if not v:
            continue
        a0 = math.radians(h * 15 - 90 + 1.5)
        a1 = math.radians((h + 1) * 15 - 90 - 1.5)
        rr = r0 + (r1 - r0) * v / top
        p = [(C + r0 * math.cos(a0), C + r0 * math.sin(a0)), (C + rr * math.cos(a0), C + rr * math.sin(a0)),
             (C + rr * math.cos(a1), C + rr * math.sin(a1)), (C + r0 * math.cos(a1), C + r0 * math.sin(a1))]
        d = (f"M{p[0][0]:.1f},{p[0][1]:.1f} L{p[1][0]:.1f},{p[1][1]:.1f} "
             f"A{rr:.1f},{rr:.1f} 0 0 1 {p[2][0]:.1f},{p[2][1]:.1f} L{p[3][0]:.1f},{p[3][1]:.1f} "
             f"A{r0},{r0} 0 0 0 {p[0][0]:.1f},{p[0][1]:.1f}Z")
        parts.append(f"<path d='{d}' fill='{ACC}' data-tip='{h:02d}:00 a {(h + 1) % 24:02d}:00 · {v} temas'/>")
    for h, (dx, dy) in {0: (0, -1), 6: (1, 0), 12: (0, 1), 18: (-1, 0)}.items():
        parts.append(f"<text x='{C + dx * (r1 + 14)}' y='{C + dy * (r1 + 14) + 4}' class='axis' "
                     f"text-anchor='middle'>{h:02d}h</text>")
    peak = hours.index(top)
    parts.append(f"<text x='{C}' y='{C - 2}' class='big-in' text-anchor='middle'>{peak:02d}h</text>"
                 f"<text x='{C}' y='{C + 16}' class='axis' text-anchor='middle'>hora pico</text>")
    return f"<svg viewBox='0 0 300 300' class='chart clock' role='img' aria-label='Reloj de escucha'>{''.join(parts)}</svg>"


def weekday_bars(counts: list) -> str:
    top = max(counts) or 1
    bars = "".join(
        f"<div class='wd' data-tip='{WEEKDAYS[i]}: {v} temas'><i style='height:{max(3, 100 * v / top):.0f}%'></i>"
        f"<small>{WEEKDAYS[i][:2]}</small></div>" for i, v in enumerate(counts))
    return f"<div class='weekdays'>{bars}</div>"


def radar(profile: list) -> str:
    if not profile:
        return ""
    n, C, R = len(profile), 160, 100
    ang = lambda i: math.radians(-90 + i * 360 / n)
    pt = lambda i, v: (C + R * v / 100 * math.cos(ang(i)), C + R * v / 100 * math.sin(ang(i)))
    parts = []
    for lvl in (25, 50, 75, 100):
        ring = " ".join(f"{x:.1f},{y:.1f}" for x, y in (pt(i, lvl) for i in range(n)))
        parts.append(f"<polygon points='{ring}' class='ring'/>")
    for i in range(n):
        x, y = pt(i, 100)
        parts.append(f"<line x1='{C}' y1='{C}' x2='{x:.1f}' y2='{y:.1f}' class='grid'/>")
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in (pt(i, p["score"]) for i, p in enumerate(profile)))
    parts.append(f"<polygon points='{poly}' fill='{ACC}' fill-opacity='.28' stroke='{ACC}' stroke-width='2' stroke-linejoin='round'/>")
    for i, p in enumerate(profile):
        x, y = pt(i, p["score"])
        parts.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='5' fill='{ACC}' stroke='{SURFACE}' stroke-width='2' "
                     f"data-tip='{e(p['dimension'])}: {p['score']}/100'/>")
        lx, ly = pt(i, 126)
        anchor = "middle" if abs(lx - C) < 10 else ("start" if lx > C else "end")
        parts.append(f"<text x='{lx:.1f}' y='{ly + 4:.1f}' class='lbl' text-anchor='{anchor}'>{e(p['dimension'])} "
                     f"<tspan class='axis'>{p['score']}</tspan></text>")
    return f"<svg viewBox='-60 0 440 320' class='chart radar' role='img' aria-label='Perfil sonoro'>{''.join(parts)}</svg>"


def donut(items: list) -> str:
    items = [(k, v) for k, v in items if v > 0][:len(PALETTE)]
    total = sum(v for _, v in items)
    if not total:
        return ""
    C, R, w = 90, 74, 26
    a, parts = -90.0, []
    for i, (k, v) in enumerate(items):
        span = 360 * v / total
        a0, a1 = math.radians(a), math.radians(a + span - 0.01)
        large = 1 if span > 180 else 0
        x0, y0 = C + R * math.cos(a0), C + R * math.sin(a0)
        x1, y1 = C + R * math.cos(a1), C + R * math.sin(a1)
        parts.append(f"<path d='M{x0:.2f},{y0:.2f} A{R},{R} 0 {large} 1 {x1:.2f},{y1:.2f}' fill='none' "
                     f"stroke='{PALETTE[i]}' stroke-width='{w}' data-tip='{e(k)}: {round(100 * v / total)}%'/>")
        a += span
    # 2px gaps between slices
    a = -90.0
    for _, v in items:
        rad = math.radians(a)
        parts.append(f"<line x1='{C + (R - w / 2 - 1) * math.cos(rad):.1f}' y1='{C + (R - w / 2 - 1) * math.sin(rad):.1f}' "
                     f"x2='{C + (R + w / 2 + 1) * math.cos(rad):.1f}' y2='{C + (R + w / 2 + 1) * math.sin(rad):.1f}' "
                     f"stroke='{SURFACE}' stroke-width='3'/>")
        a += 360 * v / total
    legend = "".join(f"<li><i style='background:{PALETTE[i]}'></i><span>{e(k)}</span><b>{round(100 * v / total)}%</b></li>"
                     for i, (k, v) in enumerate(items))
    return (f"<div class='donut'><svg viewBox='0 0 180 180' class='chart' role='img' aria-label='Géneros'>"
            f"{''.join(parts)}</svg><ul class='legend'>{legend}</ul></div>")


def stacked_bar(items: list) -> str:
    items = [(k, v) for k, v in items if v > 0][:len(PALETTE)]
    total = sum(v for _, v in items) or 1
    segs = "".join(f"<i style='flex:{v};background:{PALETTE[i]}' data-tip='{e(k)}: {round(100 * v / total)}%'></i>"
                   for i, (k, v) in enumerate(items))
    legend = "".join(f"<li><i style='background:{PALETTE[i]}'></i><span>{e(k)}</span><b>{round(100 * v / total)}%</b></li>"
                     for i, (k, v) in enumerate(items))
    return f"<div class='stack'>{segs}</div><ul class='legend row'>{legend}</ul>"


HIT_COLORS = {"liked": "#338ced", "pending": "#4d4578", "disliked": "#e76624"}
HIT_LABELS = {"liked": "Te gustaron", "pending": "Sin reacción todavía", "disliked": "Las sacaste"}


def hit_rate(weeks: list) -> str:
    """100% stacked bar per recommendation week: liked / no reaction yet / removed."""
    weeks = [w for w in weeks if w["liked"] + w["pending"] + w["disliked"]]
    if not weeks:
        return ""
    tot = {k: sum(w[k] for w in weeks) for k in HIT_COLORS}
    n = sum(tot.values())
    head = (f"<div class='hit-head'><b>{round(100 * tot['liked'] / n)}<small>%</small></b>"
            f"<span>de las {n} recomendaciones te gustaron"
            f"<em>Las guardaste en «Me gusta» o las escuchaste 2 veces o más. "
            f"Sacaste {round(100 * tot['disliked'] / n)}%.</em></span></div>")
    rows = []
    for w in weeks:
        total = w["liked"] + w["pending"] + w["disliked"]
        segs = "".join(f"<i style='flex:{w[k]};background:{c}' data-tip='{HIT_LABELS[k]}: {w[k]} de {total}'></i>"
                       for k, c in HIT_COLORS.items() if w[k])
        rows.append(f"<li><span>Sem. {e(w['week'])}</span><div class='stack'>{segs}</div>"
                    f"<b>{round(100 * w['liked'] / total)}%</b></li>")
    legend = "".join(f"<li><i style='background:{c}'></i><span>{HIT_LABELS[k]}</span></li>"
                     for k, c in HIT_COLORS.items())
    return (f"<div class='hit'>{head}<ul class='legend row'>{legend}</ul>"
            f"<ul class='hit-rows'>{''.join(rows)}</ul></div>")


# ---------- Page ----------

def render(data: dict, s: dict, ai, playlist_url, playlist_name: str) -> str:
    A, T = data["artists"], data["tracks"]
    photos = {}
    for p in A.values():
        for a in p:
            photos.setdefault(a["name"], (_img(a, small=True), _img(a)))

    # Hero: #1 artist and track of the month
    star = (A["short_term"] or A["medium_term"] or [{}])[0]
    star_name = star.get("name", "—")
    top_song = (T["short_term"] or T["medium_term"] or [None])[0]
    song_html = ""
    if top_song:
        song_html = (f"<div class='song'>{_avatar(top_song['name'], _img(top_song, True), 56)}"
                     f"<div><span class='muted'>Tu tema del mes</span><b>{e(top_song['name'])}</b>"
                     f"<span>{e(', '.join(a['name'] for a in top_song['artists']))}</span></div></div>")
    hero_img = _img(star)
    hero_photo = f"<div class='duo'><img src='{e(hero_img)}' alt='{e(star_name)}'></div>" if hero_img else "<div class='duo'></div>"

    reading = ""
    if ai:
        reading = f"<section class='read'><h2>{e(ai['title'])}</h2><p>{e(ai['summary'])}</p></section>"

    # Stat tiles
    tiles = []
    if s["median_age"] is not None:
        oldest = s["oldest"]
        tiles.append(("años", s["median_age"], "tiene en promedio tu música",
                      f"El más viejo de tu top: {oldest['track']} ({oldest['year']})" if oldest else ""))
    tiles.append(("", s["variety"], f"artistas distintos en tu top {s['top_count']}",
                  "Cerca de 50 = escuchás muy variado"))
    tiles.append(("%", s["concentration"], "de tu top es de tus 5 artistas favoritos",
                  "Cuánto dependés de tus favoritos"))
    tiles.append(("%", s["feats"], "de tus temas son colaboraciones", "Temas con más de un artista"))
    tiles_html = "".join(f"<div class='tile'><b>{v}<small>{u}</small></b><span>{e(t)}</span><em>{e(h)}</em></div>"
                         for u, v, t, h in tiles)

    # Movers
    def mover(m, up):
        before = f"#{m['before']}" if m["before"] else "fuera"
        now = f"#{m['now']}" if m["now"] else "fuera"
        arrow = "▲" if up else "▼"
        return (f"<li>{_avatar(m['artist'], photos.get(m['artist'], ('', ''))[0], 36)}<span>{e(m['artist'])}</span>"
                f"<b class='{'up' if up else 'down'}'>{arrow} {before} → {now}</b></li>")
    rising = "".join(mover(m, True) for m in s["rising"]) or "<li class='muted'>Nadie pegó un salto grande.</li>"
    falling = "".join(mover(m, False) for m in s["falling"]) or "<li class='muted'>Tus favoritos siguen firmes.</li>"

    # Loyal / newcomers / forgotten
    def people(names, cap=6):
        lis = "".join(f"<li>{_avatar(n, photos.get(n, ('', ''))[0], 40)}<span>{e(n)}</span></li>" for n in names[:cap])
        if len(names) > cap:
            lis += f"<li class='more' data-tip='{e(', '.join(names[cap:]))}'>+{len(names) - cap} más</li>"
        return lis or "<li class='muted'>Nadie por acá.</li>"

    # Profile (Claude)
    if ai:
        genres = donut([(g["genre"], g["percent"]) for g in ai["genres"]])
        languages = stacked_bar([(i["language"], i["percent"]) for i in ai["languages"]])
        order = {d: i for i, d in enumerate(["Energía", "Melancolía", "Bailable", "Nostalgia", "Romántico", "Explorador"])}
        profile = radar(sorted(ai["profile"], key=lambda p: order.get(p["dimension"], 9)))
        sig = ai["signature_track"]
        profile_html = f"""
<section class="grid g3">
  <div class="card"><h3>Perfil sonoro</h3><p class="note">Estimado por Claude a partir de tus temas</p>{profile}</div>
  <div class="card"><h3>Géneros</h3><p class="note">Estimados por Claude</p>{genres}
    <h3 class="mt">Idiomas</h3>{languages}</div>
  <div class="card signature"><h3>Tu tema firma</h3><p class="note">El que mejor te representa</p>
    <b>{e(sig['track'])}</b><span>{e(sig['artist'])}</span><p>{e(sig['why'])}</p></div>
</section>"""
        lr = ai.get("learning") or {}
        learning_note = "Temas que no están en tus tops. Se suman a tu playlist acumulada."
        if lr.get("liked") or lr.get("disliked"):
            learning_note = (f"Elegidos teniendo en cuenta {lr.get('liked', 0)} recomendaciones que te gustaron "
                             f"y {lr.get('disliked', 0)} que sacaste de la playlist.")
        obs = "".join(f"<li>{e(o)}</li>" for o in ai["observations"])
        recs = "".join(f"<li><b>{e(r['track'])}</b><span>{e(r['artist'])}</span><p>{e(r['why'])}</p></li>"
                       for r in ai["recommendations"])
        link = (f"<a class='btn' href='{e(playlist_url)}' target='_blank' rel='noopener'>Abrir «{e(playlist_name)}» en Spotify</a>"
                if playlist_url else "")
        claude_html = f"""
<section class="card"><h3>Lo que dicen tus datos</h3><p class="note">La lectura de Claude</p><ul class="obs">{obs}</ul></section>
<section class="card"><div class="tabs-head"><div><h3>Para descubrir</h3>
  <p class="note">{e(learning_note)}</p></div>{link}</div>
  {hit_rate(lr.get("weeks") or [])}
  <ol class="recs">{recs}</ol></section>"""
    else:
        profile_html = ("<section class='card'><p class='muted'>Corré <code>python wrapped.py</code> sin "
                       "<code>--no-claude</code> para ver tu perfil sonoro, géneros, idiomas y recomendaciones.</p></section>")
        claude_html = ""

    # Listening clock
    range_txt = f"{s['plays']} reproducciones" + (f", del {s['range'][0]} al {s['range'][1]}" if s["range"] else "")
    repeated = (f"<p class='fact'>El tema que más repetiste: <b>{e(s['most_repeated']['track'])}</b> "
                f"({s['most_repeated']['times']} veces)</p>") if s["most_repeated"] else ""
    low_data = "<p class='note warn'>Todavía es poca data: el reloj se completa a medida que corrés el Wrapped en distintos días.</p>" \
        if s["plays"] < 300 else ""

    # Top tracks with tabs
    tabs, panels = [], []
    for i, (p, label) in enumerate([("short_term", "Este mes"), ("medium_term", "6 meses"), ("long_term", "Un año")]):
        tabs.append(f"<button role='tab' aria-selected='{'true' if i == 0 else 'false'}' data-tab='{p}'>{label}</button>")
        lis = "".join(f"<li><span class='n'>{k + 1}</span>{_avatar(t['name'], _img(t, True), 44)}"
                      f"<div><b>{e(t['name'])}</b><span>{e(', '.join(a['name'] for a in t['artists']))}</span></div></li>"
                      for k, t in enumerate(T[p][:10]))
        panels.append(f"<ol class='tracks' data-panel='{p}' data-label='{label}' {'hidden' if i else ''}>{lis}</ol>")

    return f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Wrapped de {e(data['user'])} · {date.today():%d/%m/%Y}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500..800&family=Figtree:wght@400;500;600&display=swap" rel="stylesheet">
<style>{CSS}</style></head>
<body><main>
<header class="top"><span>Wrapped de {e(data['user'])}</span><span class="muted">{date.today():%d/%m/%Y}</span></header>

<section class="hero">
  {hero_photo}
  <div class="hero-text">
    <span class="muted">Tu artista del mes</span>
    <h1>{e(star_name)}</h1>
    {song_html}
  </div>
</section>
{reading}

<section class="tiles">{tiles_html}</section>

<section class="card">
  <h3>Cómo se movió tu ranking</h3>
  <p class="note">Tu top 8 de artistas de este mes y dónde estaban antes. Pasá el mouse por los puntos.</p>
  <div class="scroll">{bump_chart(s['bump'])}</div>
</section>

<section class="grid g2">
  <div class="card"><h3>En subida</h3><ul class="people">{rising}</ul></div>
  <div class="card"><h3>En bajada</h3><ul class="people">{falling}</ul></div>
</section>

{profile_html}

<section class="card">
  <h3>Tu música en el tiempo</h3>
  <p class="note">Cada punto es un tema de tu top de los últimos 6 meses, en el año en que salió</p>
  <div class="scroll" data-end>{year_dots(s['years'])}</div>
</section>

<section class="grid g3">
  <div class="card"><h3>Fieles</h3><p class="note">En tu top del mes, del semestre y del año</p><ul class="people">{people(s['loyal'])}</ul></div>
  <div class="card"><h3>Recién llegados</h3><p class="note">Aparecieron este mes</p><ul class="people">{people(s['newcomers'])}</ul></div>
  <div class="card"><h3>Olvidados</h3><p class="note">Top del año que dejaste de escuchar</p><ul class="people">{people(s['forgotten'])}</ul></div>
</section>

<section class="card">
  <h3>Cuándo escuchás</h3>
  <p class="note">{e(range_txt)}</p>
  <div class="when">{clock(s['hours'])}<div class="when-side"><h4>Por día de la semana</h4>{weekday_bars(s['weekdays'])}{repeated}</div></div>
  {low_data}
</section>

{claude_html}

<section class="card">
  <div class="tabs-head"><h3>Tus top 10</h3><div class="tabs" role="tablist">{''.join(tabs)}</div></div>
  {''.join(panels)}
</section>

<footer class="muted">Hecho con la API de Spotify y Claude</footer>
</main>
<div class="tip" role="tooltip" hidden></div>
<script>{JS}</script>
</body></html>"""


CSS = """
:root{--bg:#17122b;--surface:#221c3a;--raised:#2d2650;--line:#3a3263;--text:#f4f0ff;--muted:#a79fc9;
--acc:#9887ef;--hot:#e24d8b;--up:#0aac23;--down:#eb6263;color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.5 Figtree,system-ui,sans-serif;-webkit-font-smoothing:antialiased}
main{max-width:1040px;margin:auto;padding:28px 20px 60px}
h1,h2,h3,h4,.tile b,.big-in{font-family:'Bricolage Grotesque',Figtree,sans-serif}
h3{font-size:20px;margin:0 0 2px;font-weight:700}h4{margin:0 0 10px;font-size:15px;color:var(--muted);font-weight:600}
.muted{color:var(--muted)}.note{color:var(--muted);font-size:14px;margin:0 0 14px}.mt{margin-top:22px}
.warn{margin:12px 0 0}
code{background:var(--raised);padding:1px 6px;border-radius:6px;font-size:14px}
.top{display:flex;justify-content:space-between;font-weight:600;margin-bottom:22px}

.hero{display:grid;grid-template-columns:minmax(0,360px) 1fr;gap:36px;align-items:end;margin-bottom:28px}
.duo{aspect-ratio:1;border-radius:28px 28px 28px 120px;overflow:hidden;background:linear-gradient(150deg,var(--acc),var(--hot))}
.duo img{width:100%;height:100%;object-fit:cover;filter:grayscale(1) contrast(1.15);mix-blend-mode:multiply;display:block}
.hero-text h1{font-size:clamp(48px,9vw,104px);line-height:.92;margin:6px 0 26px;font-weight:800;letter-spacing:-.03em;overflow-wrap:anywhere}
.song{display:flex;gap:14px;align-items:center;background:var(--surface);border-radius:16px;padding:12px 16px;max-width:460px}
.song div{display:flex;flex-direction:column;min-width:0}.song b{font-size:18px}
.song span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}

.read{margin:8px 0 30px;max-width:760px}
.read h2{font-size:clamp(26px,4vw,38px);line-height:1.1;margin:0 0 10px;font-weight:700}
.read p{font-size:18px;color:#d9d2f2;margin:0}

.tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:14px}
.tile{background:var(--surface);border-radius:18px;padding:18px;display:flex;flex-direction:column}
.tile b{font-size:52px;line-height:1;font-weight:800;color:var(--acc)}
.tile b small{font-size:22px;margin-left:4px;font-weight:700}
.tile span{margin-top:8px;font-weight:600}.tile em{font-style:normal;color:var(--muted);font-size:13px;margin-top:6px}

.card{background:var(--surface);border-radius:22px;padding:22px;margin-bottom:14px}
.grid{display:grid;gap:14px;margin-bottom:14px}.grid .card{margin:0}
.g2{grid-template-columns:1fr 1fr}.g3{grid-template-columns:repeat(3,1fr)}

.chart{width:100%;height:auto;display:block;overflow:visible}
.chart .grid{stroke:var(--line);stroke-width:1}
.chart .ring{fill:none;stroke:var(--line);stroke-width:1}
.chart .axis{fill:var(--muted);font-size:12px}
.chart .lbl{fill:var(--text);font-size:13px;font-weight:500}
.chart .big-in{fill:var(--text);font-size:30px;font-weight:800}
.chart [data-tip]{cursor:pointer}.chart circle[data-tip]:hover,.chart path[data-tip]:hover{filter:brightness(1.25)}
.radar{max-width:420px;margin:auto}.radar .lbl{font-size:15px}.radar .axis{font-size:14px}
.bump{max-width:760px;min-width:560px}.years{min-width:680px}
.scroll{overflow-x:auto;margin:0 -6px;padding:0 6px}
.grid>*{min-width:0}
[hidden]{display:none!important}
.more{color:var(--muted);font-size:14px;padding-left:52px;cursor:pointer}

.people{list-style:none;padding:0;margin:0;display:flex;flex-direction:column;gap:10px}
.people li{display:flex;align-items:center;gap:12px}
.people span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.people b{font-size:14px;white-space:nowrap}.up{color:var(--up)}.down{color:var(--down)}
.av{border-radius:50%;object-fit:cover;flex:none;background:var(--raised)}
.av-empty{display:inline-flex;align-items:center;justify-content:center;font-size:13px;font-weight:700;color:var(--muted)}
.tracks .av,.song .av{border-radius:8px}

.donut{display:flex;gap:18px;align-items:center}.donut svg{width:150px;flex:none}
.legend{list-style:none;padding:0;margin:0;display:flex;flex-direction:column;gap:6px;font-size:14px;flex:1;min-width:0}
.legend li{display:flex;align-items:center;gap:8px}.legend i{width:10px;height:10px;border-radius:3px;flex:none}
.legend span{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.legend b{font-weight:600;color:var(--muted)}
.legend.row{flex-direction:row;flex-wrap:wrap;gap:6px 16px;margin-top:10px}.legend.row span{flex:none}
.stack{display:flex;gap:2px;height:14px;border-radius:7px;overflow:hidden}.stack i{display:block;min-width:4px}
.hit{background:var(--bg);border-radius:16px;padding:16px 18px;margin-bottom:20px}
.hit-head{display:flex;gap:14px;align-items:center}
.hit-head b{font:800 46px/1 'Bricolage Grotesque',sans-serif;color:#338ced}.hit-head small{font-size:22px}
.hit-head span{font-weight:600;display:flex;flex-direction:column}
.hit-head em{font-style:normal;font-weight:400;color:var(--muted);font-size:13px}
.hit-rows{list-style:none;padding:0;margin:14px 0 0;display:flex;flex-direction:column;gap:8px}
.hit-rows li{display:grid;grid-template-columns:76px 1fr 40px;gap:10px;align-items:center;font-size:14px}
.hit-rows span{color:var(--muted)}.hit-rows b{text-align:right}.hit-rows .stack{height:12px;cursor:pointer}
.signature b{display:block;font-family:'Bricolage Grotesque',sans-serif;font-size:30px;line-height:1.1;margin-top:6px}
.signature span{color:var(--acc);font-weight:600}.signature p{color:#d9d2f2}

.when{display:grid;grid-template-columns:300px 1fr;gap:30px;align-items:center}
.weekdays{display:grid;grid-template-columns:repeat(7,1fr);gap:8px;height:150px}
.wd{display:flex;flex-direction:column;justify-content:flex-end;align-items:center;height:100%;gap:6px;cursor:pointer}
.wd i{display:block;width:100%;max-width:34px;background:var(--acc);border-radius:4px 4px 0 0}
.wd small{color:var(--muted)}
.fact{margin:18px 0 0;color:#d9d2f2}

.obs{padding-left:18px;margin:0;display:grid;grid-template-columns:1fr 1fr;gap:10px 32px}
.recs{padding-left:24px;margin:0;display:grid;grid-template-columns:1fr 1fr;gap:14px 32px}
.recs li::marker{color:var(--muted)}.recs b{display:block}.recs span{color:var(--acc);font-size:14px;font-weight:600}
.recs p{margin:2px 0 0;color:var(--muted);font-size:14px}
.btn{display:inline-block;background:var(--acc);color:#17122b;font-weight:700;padding:10px 18px;border-radius:999px;text-decoration:none}
.btn:focus-visible,.tabs button:focus-visible{outline:2px solid var(--text);outline-offset:2px}

.tabs-head{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:14px}
.tabs{display:flex;background:var(--bg);border-radius:999px;padding:4px}
.tabs button{background:none;border:0;color:var(--muted);font:600 14px Figtree,sans-serif;padding:7px 14px;border-radius:999px;cursor:pointer}
.tabs button[aria-selected=true]{background:var(--raised);color:var(--text)}
.tracks{list-style:none;padding:0;margin:0;display:grid;grid-template-columns:1fr 1fr;gap:10px 24px}
.tracks li{display:flex;align-items:center;gap:12px;min-width:0}
.tracks .n{width:22px;text-align:right;color:var(--muted);font-weight:600;flex:none}
.tracks div{display:flex;flex-direction:column;min-width:0}
.tracks b,.tracks div span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tracks div span{color:var(--muted);font-size:14px}
footer{text-align:center;margin-top:30px;font-size:14px}

.tip{position:fixed;z-index:9;pointer-events:none;background:#f4f0ff;color:#17122b;font-size:13px;font-weight:600;
padding:6px 10px;border-radius:8px;max-width:280px;box-shadow:0 6px 20px rgba(0,0,0,.35)}

@media(max-width:820px){
 .hero{grid-template-columns:1fr;gap:20px}.duo{max-width:320px}
 .tiles{grid-template-columns:1fr 1fr}.g2,.g3{grid-template-columns:1fr}
 .when{grid-template-columns:1fr}.tracks,.obs,.recs{grid-template-columns:1fr}.tile b{font-size:42px}
}
/* PDF/print: show all 3 top-10 tabs and no animations */
@media print{
 body{-webkit-print-color-adjust:exact;print-color-adjust:exact}
 .tabs{display:none}[data-panel]{display:grid!important;margin-top:8px}
 [data-panel]::before{content:attr(data-label);grid-column:1/-1;color:var(--muted);font-weight:600;margin-top:10px}
 .scroll{overflow:visible}.hero-text h1{animation:none!important}.card,.tile{break-inside:avoid}
}
@media(prefers-reduced-motion:no-preference){.hero-text h1{animation:rise .7s cubic-bezier(.2,.8,.2,1) both}
 @keyframes rise{from{opacity:0;transform:translateY(18px)}to{opacity:1;transform:none}}}
"""

JS = """
const tip=document.querySelector('.tip');
document.addEventListener('mousemove',ev=>{
  const t=ev.target.closest('[data-tip]');
  if(!t){tip.hidden=true;return}
  tip.textContent=t.dataset.tip;tip.hidden=false;
  const x=Math.min(ev.clientX+14,innerWidth-tip.offsetWidth-8);
  tip.style.left=x+'px';tip.style.top=(ev.clientY+16)+'px';
});
document.querySelectorAll('.scroll[data-end]').forEach(el=>el.scrollLeft=el.scrollWidth);
document.querySelectorAll('.tabs button').forEach(b=>b.addEventListener('click',()=>{
  document.querySelectorAll('.scroll[data-end]').forEach(el=>el.scrollLeft=el.scrollWidth);
document.querySelectorAll('.tabs button').forEach(x=>x.setAttribute('aria-selected',x===b));
  document.querySelectorAll('[data-panel]').forEach(p=>p.hidden=p.dataset.panel!==b.dataset.tab);
}));
"""
