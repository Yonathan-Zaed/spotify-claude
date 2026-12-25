"""Builds the Wrapped HTML: layout + SVG charts, no external libraries. User-facing text in Spanish or English."""
import base64
import html
import math
from pathlib import Path
from statistics import median

from common import today_local
from i18n import lang, t

e = html.escape

# Categorical palette validated for the dark background (fixed order, never cycled)
PALETTE = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
ACC = "#5cc6f2"          # single-series color
SURFACE = "#1a2a3c"
def weekdays():
    return t("Lun Mar Mié Jue Vie Sáb Dom", "Mon Tue Wed Thu Fri Sat Sun").split()


# Claude scores these dimensions (enum keys stay in Spanish); this is what the reader sees
DIMENSION_EN = {"Energía": "Energy", "Melancolía": "Melancholy", "Bailable": "Danceable", "Nostalgia": "Nostalgia",
                "Romántico": "Romantic", "Explorador": "Explorer"}


def dim_label(d: str) -> str:
    return DIMENSION_EN.get(d, d) if lang() == "en" else d


def fmt_date(d) -> str:
    return d.strftime("%m/%d/%Y") if lang() == "en" else d.strftime("%d/%m/%Y")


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

def bump_chart(b: dict) -> str:
    """Where this month's top 8 artists were in each previous column (months, or Spotify's periods)."""
    rows, cols = b["rows"], b["cols"]
    if not rows or len(cols) < 2:
        return ""
    W, top_n = 660, 10
    H = 34 + top_n * 28 + 30
    x0, x1 = 70, 430
    xs = [x0 + (x1 - x0) * j / (len(cols) - 1) for j in range(len(cols))]
    y = lambda r: 34 + (r - 1) * 28 if r and r <= top_n else 34 + top_n * 28 + 10
    out_y = y(None)
    parts = [f"<line x1='{x0}' x2='{x1}' y1='{out_y}' y2='{out_y}' class='grid' stroke-dasharray='2 4'/>",
             f"<text x='{x0 - 14}' y='{out_y + 4}' class='axis' text-anchor='end'>+10</text>"]
    for r in range(1, top_n + 1):
        parts.append(f"<text x='{x0 - 14}' y='{y(r) + 4}' class='axis' text-anchor='end'>#{r}</text>")
    for x, c in zip(xs, cols):
        parts.append(f"<text x='{x:.0f}' y='14' class='axis' text-anchor='middle'>{e(c['label'])}</text>")
    for i, row in enumerate(rows):
        color = PALETTE[i % len(PALETTE)]
        rk, pl = row["ranks"], row.get("plays")
        for j in range(len(cols) - 1):
            inside = rk[j] and rk[j] <= top_n and rk[j + 1] and rk[j + 1] <= top_n
            dash = "" if inside else " stroke-dasharray='4 4'"
            parts.append(f"<line x1='{xs[j]:.0f}' y1='{y(rk[j])}' x2='{xs[j + 1]:.0f}' y2='{y(rk[j + 1])}' "
                         f"stroke='{color}' stroke-width='2.5' stroke-linecap='round'{dash}/>")
        for j, c in enumerate(cols):
            if rk[j]:
                tip = f"{row['artist']}: #{rk[j]} {c['full']}"
                if pl:
                    tip += f" ({pl[j]} {t('reproducciones', 'plays')})"
            else:
                tip = f"{row['artist']}: " + (t("no lo escuchaste ", "not played ") if pl else t("fuera del top 50 ", "outside the top 50 ")) + c["full"]
            parts.append(f"<circle cx='{xs[j]:.0f}' cy='{y(rk[j])}' r='6' fill='{color}' stroke='{SURFACE}' "
                         f"stroke-width='2' data-tip='{e(tip)}'/>")
        parts.append(f"<text x='{xs[-1] + 14:.0f}' y='{y(rk[-1]) + 4}' class='lbl'>{e(row['artist'][:24])}</text>")
    return (f"<svg viewBox='0 0 {W} {H}' class='chart bump' role='img' "
            f"aria-label='{t('Cómo se movieron tus artistas en el ranking', 'How your artists moved in the ranking')}'>{''.join(parts)}</svg>")


def year_dots(items: list) -> str:
    """Each dot is a track from the top list, placed on its release year."""
    if not items:
        return f"<p class='muted'>{t('Sin datos de lanzamiento.', 'No release data.')}</p>"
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
    parts.append(f"<line x1='{cx(med)}' x2='{cx(med)}' y1='8' y2='{base}' stroke='#f0f7ff' "
                 f"stroke-opacity='.35' stroke-dasharray='3 4'/>"
                 f"<text x='{cx(med) + 6}' y='16' class='axis'>{t('mediana', 'median')}: {int(med)}</text>")
    for yr, its in by_year.items():
        for k, it in enumerate(its):
            parts.append(f"<circle cx='{cx(yr):.1f}' cy='{base - r - 2 - k * step:.1f}' r='{r:.1f}' fill='{ACC}' "
                         f"data-tip='{e(it['track'])} ({yr})'/>")
    return f"<svg viewBox='0 0 {W} {H}' class='chart years' role='img' aria-label='{t('Año de lanzamiento de tus temas', 'Release year of your tracks')}'>{''.join(parts)}</svg>"


def clock(hours: list) -> str:
    """24-hour clock: the longer the bar, the more you listened at that hour."""
    total = sum(hours)
    if not total:
        return f"<p class='muted'>{t('Todavía no hay historial.', 'No history yet.')}</p>"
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
        parts.append(f"<path d='{d}' fill='{ACC}' data-tip='{h:02d}:00 {t('a', 'to')} {(h + 1) % 24:02d}:00 · {v} {t('temas', 'plays')}'/>")
    for h, (dx, dy) in {0: (0, -1), 6: (1, 0), 12: (0, 1), 18: (-1, 0)}.items():
        parts.append(f"<text x='{C + dx * (r1 + 14)}' y='{C + dy * (r1 + 14) + 4}' class='axis' "
                     f"text-anchor='middle'>{h:02d}h</text>")
    peak = hours.index(top)
    parts.append(f"<text x='{C}' y='{C - 2}' class='big-in' text-anchor='middle'>{peak:02d}h</text>"
                 f"<text x='{C}' y='{C + 16}' class='axis' text-anchor='middle'>{t('hora pico', 'peak hour')}</text>")
    return f"<svg viewBox='0 0 300 300' class='chart clock' role='img' aria-label='{t('Reloj de escucha', 'Listening clock')}'>{''.join(parts)}</svg>"


def weekday_bars(counts: list) -> str:
    top = max(counts) or 1
    names, unit = weekdays(), t("temas", "plays")
    bars = "".join(
        f"<div class='wd' data-tip='{names[i]}: {v} {unit}'><i style='height:{max(3, 100 * v / top):.0f}%'></i>"
        f"<small>{names[i][:2]}</small></div>" for i, v in enumerate(counts))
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
                     f"data-tip='{e(dim_label(p['dimension']))}: {p['score']}/100'/>")
        lx, ly = pt(i, 126)
        anchor = "middle" if abs(lx - C) < 10 else ("start" if lx > C else "end")
        parts.append(f"<text x='{lx:.1f}' y='{ly + 4:.1f}' class='lbl' text-anchor='{anchor}'>{e(dim_label(p['dimension']))} "
                     f"<tspan class='axis'>{p['score']}</tspan></text>")
    return f"<svg viewBox='-60 0 440 320' class='chart radar' role='img' aria-label='{t('Perfil sonoro', 'Sound profile')}'>{''.join(parts)}</svg>"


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
    return (f"<div class='donut'><svg viewBox='0 0 180 180' class='chart' role='img' aria-label='{t('Géneros', 'Genres')}'>"
            f"{''.join(parts)}</svg><ul class='legend'>{legend}</ul></div>")


def stacked_bar(items: list) -> str:
    items = [(k, v) for k, v in items if v > 0][:len(PALETTE)]
    total = sum(v for _, v in items) or 1
    segs = "".join(f"<i style='flex:{v};background:{PALETTE[i]}' data-tip='{e(k)}: {round(100 * v / total)}%'></i>"
                   for i, (k, v) in enumerate(items))
    legend = "".join(f"<li><i style='background:{PALETTE[i]}'></i><span>{e(k)}</span><b>{round(100 * v / total)}%</b></li>"
                     for i, (k, v) in enumerate(items))
    return f"<div class='stack'>{segs}</div><ul class='legend row'>{legend}</ul>"


HIT_COLORS = {"liked": "#338ced", "pending": "#415d7c", "disliked": "#e76624"}
def hit_labels():
    return {"liked": t("Te gustaron", "Liked"), "pending": t("Sin reacción todavía", "No reaction yet"),
            "disliked": t("Las sacaste", "Removed")}


def hit_rate(weeks: list) -> str:
    """100% stacked bar per recommendation week: liked / no reaction yet / removed."""
    weeks = [w for w in weeks if w["liked"] + w["pending"] + w["disliked"]]
    if not weeks:
        return ""
    tot = {k: sum(w[k] for w in weeks) for k in HIT_COLORS}
    n = sum(tot.values())
    head = (f"<div class='hit-head'><b>{round(100 * tot['liked'] / n)}<small>%</small></b>"
            + t(f"<span>de las {n} recomendaciones te gustaron"
                f"<em>Las guardaste en «Me gusta» o las escuchaste 2 veces o más. "
                f"Sacaste {round(100 * tot['disliked'] / n)}%.</em></span></div>",
                f"<span>of the {n} recommendations you liked"
                f"<em>You saved them to Liked Songs or played them 2+ times. "
                f"You removed {round(100 * tot['disliked'] / n)}%.</em></span></div>"))
    rows, labels = [], hit_labels()
    for w in weeks:
        total = w["liked"] + w["pending"] + w["disliked"]
        segs = "".join(f"<i style='flex:{w[k]};background:{c}' data-tip='{labels[k]}: {w[k]} {t('de', 'of')} {total}'></i>"
                       for k, c in HIT_COLORS.items() if w[k])
        rows.append(f"<li><span>{t('Sem.', 'Wk')} {e(w['week'])}</span><div class='stack'>{segs}</div>"
                    f"<b>{round(100 * w['liked'] / total)}%</b></li>")
    legend = "".join(f"<li><i style='background:{c}'></i><span>{labels[k]}</span></li>"
                     for k, c in HIT_COLORS.items())
    return (f"<div class='hit'>{head}<ul class='legend row'>{legend}</ul>"
            f"<ul class='hit-rows'>{''.join(rows)}</ul></div>")


# ---------- Page ----------

def _logo_data_uri() -> str:
    """The app icon embedded in the page, so the card also works in the PDF and in local files."""
    try:
        raw = (Path(__file__).with_name("static") / "icon-192.png").read_bytes()
        return "data:image/png;base64," + base64.b64encode(raw).decode()
    except OSError:
        return ""


def _split_track(name: str) -> tuple[str, str]:
    """'Artist - Title' -> (title, artist)."""
    artist, _, title = name.partition(" - ")
    return (title, artist) if title else (name, "")


def by_year_html(rows: list) -> str:
    """Hours per year with that year's top artist and track: one series, one axis."""
    if len(rows) < 2:
        return ""
    top = max(r["minutes"] for r in rows) or 1
    lis = []
    for r in rows:
        hours = f"{round(r['minutes'] / 60):,}".replace(",", t(".", ","))
        title, artist = _split_track(r["track"])
        label = f"{r['year']}" + (t(" (hasta hoy)", " (so far)") if r["partial"] else "")
        year_html = f"{r['year']}" + (f"<small>{t('hasta hoy', 'so far')}</small>" if r["partial"] else "")
        approx = "≈" if r.get("estimated") else ""
        tip = t(f"{label}: {approx}{hours} h, {r['plays']} reproducciones", f"{label}: {approx}{hours} h, {r['plays']} plays")
        share = max(0.02, r["minutes"] / top)
        lis.append(f"<li data-tip='{e(tip)}'><span class='y'>{year_html}</span>"
                   f"<div class='yb'><i style='width:calc((100% - 64px) * {share:.3f})'></i><b>{approx}{hours} h</b></div>"
                   f"<div class='yt'><b>{e(r['artist'])}</b><span>{e(title)}{(' · ' + e(artist)) if artist and artist != r['artist'] else ''}</span></div></li>")
    total_h = round(sum(r["minutes"] for r in rows) / 60)
    total = f"{total_h:,}".replace(",", t(".", ","))
    note = t(f"Horas escuchadas cada año, con tu artista y tu tema más escuchados. {total} horas en total.",
             f"Hours played each year, with your most played artist and track. {total} hours in total.")
    return f"""<section class="card">
  <h3>{t('Tu música año por año', 'Your music, year by year')}</h3>
  <p class="note">{note}</p>
  <ol class="yearlist">{''.join(lis)}</ol>
</section>"""


def share_card(data: dict, s: dict, ai) -> str:
    """A 9:16 summary (Instagram-story shape) that fits in one phone screenshot."""
    A, T = data["artists"], data["tracks"]
    artists = (A["short_term"] or A["medium_term"])[:5]
    tracks = (T["short_term"] or T["medium_term"])[:5]
    if not artists:
        return ""
    star = artists[0]
    photo = _img(star)
    photo_html = f"<img src='{e(photo)}' alt=''>" if photo else ""

    def top_list(items, label):
        lis = "".join(f"<li><b>{i + 1}</b><span>{e(x['name'])}</span></li>" for i, x in enumerate(items))
        return f"<div class='sc-list'><h4>{label}</h4><ol>{lis}</ol></div>"

    stats = []
    if s.get("median_age") is not None:
        stats.append((f"{s['median_age']}", t("años", "yrs"), t("edad promedio de tu música", "average age of your music")))
    hours = s.get("hours") or []
    if sum(hours) >= 20:
        peak = max(range(24), key=lambda h: hours[h])
        stats.append((f"{peak}", "h", t("tu hora pico", "your peak hour")))
    if ai and ai.get("genres"):
        stats.append((e(ai["genres"][0]["genre"]), "", t("tu género", "your top genre")))
    else:
        stats.append((f"{s['variety']}", "", t("artistas distintos", "different artists")))
    stats_html = "".join(f"<div><b{'' if v.isdigit() else ' class=txt'}>{v}<small>{u}</small></b><span>{lbl}</span></div>"
                         for v, u, lbl in stats[:3])

    quote = f"<p class='sc-quote'>{e(ai['title'])}</p>" if ai and ai.get("title") else ""
    hours_html = ""
    if sum(hours) >= 20:
        top = max(hours) or 1
        bars = "".join(f"<i class='{'pk' if h == peak else ''}' style='height:{max(4, 100 * v / top):.0f}%'></i>"
                       for h, v in enumerate(hours))
        hours_html = (f"<div class='sc-hours'><h4>{t('Cuándo escucho', 'When I listen')}</h4><div class='sc-bars'>{bars}</div>"
                      f"<div class='sc-axis'><span>0 h</span><span>6 h</span><span>12 h</span><span>18 h</span><span>23 h</span></div></div>")
    logo = _logo_data_uri()
    logo_html = f"<img src='{logo}' alt='Spotify + Claude'>" if logo else ""
    labels = {"save": t("Guardar imagen", "Save image"), "share": t("Compartir imagen", "Share image"),
              "busy": t("Generando imagen…", "Creating image…"),
              "fail": t("No se pudo crear la imagen. Sacale una captura.", "Couldn't create the image. Take a screenshot instead.")}
    data_attrs = " ".join(f"data-{k}='{e(v)}'" for k, v in labels.items())
    return f"""
<section class="card share-wrap">
  <h3>{t('Para compartir', 'To share')}</h3>
  <p class="note">{t('Guardala como imagen o sacale una captura y subila a tus historias.', 'Save it as an image or take a screenshot and post it to your stories.')}</p>
  <div class="share" role="img" aria-label="{t('Resumen de tu Wrapped', 'Your Wrapped summary')}">
    <div class="sc-top"><span class="sc-brand">{logo_html}{t('Mi Wrapped', 'My Wrapped')}</span><span>{fmt_date(today_local())}</span></div>
    <div class="sc-hero"><div class="sc-photo">{photo_html}</div>
      <div><span class="sc-k">{t('Mi artista del mes', 'My artist of the month')}</span><p class="sc-name">{e(star['name'])}</p></div></div>
    {quote}
    <div class="sc-lists">{top_list(artists, t('Top artistas', 'Top artists'))}{top_list(tracks, t('Top temas', 'Top tracks'))}</div>
    {hours_html}
    <div class="sc-stats">{stats_html}</div>
  </div>
  <button type="button" class="btn share-btn" id="share-btn" hidden {data_attrs}>{labels['save']}</button>
  <p class="note share-msg" id="share-msg" hidden></p>
</section>"""


def render(data: dict, s: dict, ai, playlist_url, playlist_name: str) -> str:
    A, T = data["artists"], data["tracks"]

    # Hero: #1 artist and track of the month
    star = (A["short_term"] or A["medium_term"] or [{}])[0]
    star_name = star.get("name", "—")
    top_song = (T["short_term"] or T["medium_term"] or [None])[0]
    song_html = ""
    if top_song:
        song_html = (f"<div class='song'>{_avatar(top_song['name'], _img(top_song, True), 56)}"
                     f"<div><span class='muted'>{t('Tu tema del mes', 'Your track of the month')}</span><b>{e(top_song['name'])}</b>"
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
        tiles.append((t("años", "years"), s["median_age"], t("tiene en promedio tu música", "is the average age of your music"),
                      (t("El más viejo de tu top", "Oldest in your top") + f": {oldest['track']} ({oldest['year']})")
                      if oldest else ""))
    tiles.append(("", s["variety"], t(f"artistas distintos en tu top {s['top_count']}",
                                      f"different artists in your top {s['top_count']}"),
                  t("Cerca de 50 = escuchás muy variado", "Close to 50 = you listen very widely")))
    tiles.append(("%", s["concentration"], t("de tu top es de tus 5 artistas favoritos", "of your top is your 5 favorite artists"),
                  t("Cuánto dependés de tus favoritos", "How much you lean on your favorites")))
    tiles_html = "".join(f"<div class='tile'><b>{v}<small>{u}</small></b><span>{e(txt)}</span><em>{e(h)}</em></div>"
                         for u, v, txt, h in tiles)

    # Profile (Claude)
    if ai:
        genres = donut([(g["genre"], g["percent"]) for g in ai["genres"]])
        languages = stacked_bar([(i["language"], i["percent"]) for i in ai["languages"]])
        order = {d: i for i, d in enumerate(["Energía", "Melancolía", "Bailable", "Nostalgia", "Romántico", "Explorador"])}
        profile = radar(sorted(ai["profile"], key=lambda p: order.get(p["dimension"], 9)))
        sig = ai["signature_track"]
        profile_html = f"""
<section class="grid g3">
  <div class="card"><h3>{t('Perfil sonoro', 'Sound profile')}</h3><p class="note">{t('Estimado por Claude a partir de tus temas', 'Estimated by Claude from your tracks')}</p>{profile}</div>
  <div class="card"><h3>{t('Géneros', 'Genres')}</h3><p class="note">{t('Estimados por Claude', 'Estimated by Claude')}</p>{genres}
    <h3 class="mt">{t('Idiomas', 'Languages')}</h3>{languages}</div>
  <div class="card signature"><h3>{t('Tu tema firma', 'Your signature track')}</h3><p class="note">{t('El que mejor te representa', 'The one that represents you best')}</p>
    <b>{e(sig['track'])}</b><span>{e(sig['artist'])}</span><p>{e(sig['why'])}</p></div>
</section>"""
        lr = ai.get("learning") or {}
        learning_note = t("Temas que no están en tus tops. Se suman a tu playlist acumulada.",
                          "Tracks that aren't in your tops. They're added to your running playlist.")
        if lr.get("liked") or lr.get("disliked"):
            learning_note = t(f"Elegidos teniendo en cuenta {lr.get('liked', 0)} recomendaciones que te gustaron "
                              f"y {lr.get('disliked', 0)} que sacaste de la playlist.",
                              f"Picked taking into account {lr.get('liked', 0)} recommendations you liked "
                              f"and {lr.get('disliked', 0)} you removed from the playlist.")
        obs = "".join(f"<li>{e(o)}</li>" for o in ai["observations"])
        recs = "".join(f"<li><b>{e(r['track'])}</b><span>{e(r['artist'])}</span><p>{e(r['why'])}</p></li>"
                       for r in ai["recommendations"])
        link = (f"<a class='btn' href='{e(playlist_url)}' target='_blank' rel='noopener'>{t('Abrir', 'Open')} «{e(playlist_name)}» {t('en Spotify', 'in Spotify')}</a>"
                if playlist_url else "")
        claude_html = f"""
<section class="card"><h3>{t('Lo que dicen tus datos', 'What your data says')}</h3><p class="note">{t('La lectura de Claude', 'Claude’s reading')}</p><ul class="obs">{obs}</ul></section>
<section class="card"><div class="tabs-head"><div><h3>{t('Para descubrir', 'To discover')}</h3>
  <p class="note">{e(learning_note)}</p></div>{link}</div>
  {hit_rate(lr.get("weeks") or [])}
  <ol class="recs">{recs}</ol></section>"""
    else:
        profile_html = ("<section class='card'><p class='muted'>"
                        + t("Corré <code>python wrapped.py</code> sin <code>--no-claude</code> para ver tu perfil "
                            "sonoro, géneros, idiomas y recomendaciones.",
                            "Run <code>python wrapped.py</code> without <code>--no-claude</code> to see your sound "
                            "profile, genres, languages and recommendations.")
                        + "</p></section>")
        claude_html = ""

    bump_note = (t("Tu top 8 de artistas de este mes y en qué puesto estuvieron cada mes, según lo que escuchaste. "
                   "Pasá el mouse por los puntos para ver las reproducciones.",
                   "This month's top 8 artists and where they ranked each month, based on what you played. "
                   "Hover the dots to see the plays.")
                 if s["bump"]["monthly"] else
                 t("Tu top 8 de artistas de este mes y dónde estaban antes, según Spotify. Cuando juntes 2 meses "
                   "de historial, este gráfico pasa a mostrar tu ranking mes a mes.",
                   "This month's top 8 artists and where they were before, according to Spotify. Once you have "
                   "2 months of history, this chart switches to your month-by-month ranking."))

    # Listening clock
    range_txt = f"{s['plays']} {t('reproducciones', 'plays')}" + (
        t(f", del {s['range'][0]} al {s['range'][1]}", f", from {s['range'][0]} to {s['range'][1]}") if s["range"] else "")
    repeated = (f"<p class='fact'>{t('El tema que más repetiste', 'Your most repeated track')}: "
                f"<b>{e(s['most_repeated']['track'])}</b> "
                f"({s['most_repeated']['times']} {t('veces', 'times')})</p>") if s["most_repeated"] else ""
    low_data = ("<p class='note warn'>" + t("Todavía es poca data: el reloj se completa a medida que corrés el Wrapped en distintos días.",
                                            "Not much data yet: the clock fills in as the Wrapped runs on different days.")
                + "</p>") if s["plays"] < 300 else ""

    # Top tracks with tabs
    tabs, panels = [], []
    for i, (p, label) in enumerate([("short_term", t("Este mes", "This month")), ("medium_term", t("6 meses", "6 months")),
                                    ("long_term", t("Un año", "One year"))]):
        tabs.append(f"<button role='tab' aria-selected='{'true' if i == 0 else 'false'}' data-tab='{p}'>{label}</button>")
        lis = "".join(f"<li><span class='n'>{k + 1}</span>{_avatar(tr['name'], _img(tr, True), 44)}"
                      f"<div><b>{e(tr['name'])}</b><span>{e(', '.join(a['name'] for a in tr['artists']))}</span></div></li>"
                      for k, tr in enumerate(T[p][:10]))
        panels.append(f"<ol class='tracks' data-panel='{p}' data-label='{label}' {'hidden' if i else ''}>{lis}</ol>")

    return f"""<!DOCTYPE html>
<html lang="{lang()}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{t('Wrapped de', 'Wrapped for')} {e(data['user'])} · {fmt_date(today_local())}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500..800&family=Figtree:wght@400;500;600&display=swap" rel="stylesheet">
<style>{CSS}</style></head>
<body><main>
<header class="top"><span>{t('Wrapped de', 'Wrapped for')} {e(data['user'])}</span><span class="muted">{fmt_date(today_local())}</span></header>

<section class="hero">
  {hero_photo}
  <div class="hero-text">
    <span class="muted">{t('Tu artista del mes', 'Your artist of the month')}</span>
    <h1>{e(star_name)}</h1>
    {song_html}
  </div>
</section>
{reading}

<section class="tiles">{tiles_html}</section>

<section class="card">
  <h3>{t('Cómo se movió tu ranking', 'How your ranking moved')}</h3>
  <p class="note">{e(bump_note)}</p>
  <div class="scroll">{bump_chart(s['bump'])}</div>
</section>

{profile_html}

<section class="card">
  <h3>{t('Tu música en el tiempo', 'Your music through time')}</h3>
  <p class="note">{t('Cada punto es un tema de tu top de los últimos 6 meses, en el año en que salió', 'Each dot is a track from your last-6-months top, placed on its release year')}</p>
  <div class="scroll" data-end>{year_dots(s['years'])}</div>
</section>

{by_year_html(s.get('by_year') or [])}

<section class="card">
  <h3>{t('Cuándo escuchás', 'When you listen')}</h3>
  <p class="note">{e(range_txt)}</p>
  <div class="when">{clock(s['hours'])}<div class="when-side"><h4>{t('Por día de la semana', 'By day of the week')}</h4>{weekday_bars(s['weekdays'])}{repeated}</div></div>
  {low_data}
</section>

{claude_html}

<section class="card">
  <div class="tabs-head"><h3>{t('Tus top 10', 'Your top 10')}</h3><div class="tabs" role="tablist">{''.join(tabs)}</div></div>
  {''.join(panels)}
</section>

{share_card(data, s, ai)}

<footer class="muted">{t('Hecho con la API de Spotify y Claude', 'Made with the Spotify API and Claude')}</footer>
</main>
<div class="tip" role="tooltip" hidden></div>
<script>{JS}</script>
</body></html>"""


CSS = """
:root{--bg:#101e2d;--surface:#1a2a3c;--raised:#233953;--line:#2e4967;--text:#f0f7ff;--muted:#9cb2cc;
--acc:#5cc6f2;--grad:linear-gradient(135deg,#4d8cf4,#5fd8f5);--hot:#e24d8b;--up:#0aac23;--down:#eb6263;color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:linear-gradient(180deg,#14304d 0,var(--bg) 640px) no-repeat,var(--bg);color:var(--text);font:16px/1.5 Figtree,system-ui,sans-serif;-webkit-font-smoothing:antialiased}
main{max-width:1040px;margin:auto;padding:28px 20px 60px}
h1,h2,h3,h4,.tile b,.big-in{font-family:'Bricolage Grotesque',Figtree,sans-serif}
h3{font-size:20px;margin:0 0 2px;font-weight:700}h4{margin:0 0 10px;font-size:15px;color:var(--muted);font-weight:600}
.muted{color:var(--muted)}.note{color:var(--muted);font-size:14px;margin:0 0 14px}.mt{margin-top:22px}
.warn{margin:12px 0 0}
code{background:var(--raised);padding:1px 6px;border-radius:6px;font-size:14px}
.top{display:flex;justify-content:space-between;font-weight:600;margin-bottom:22px}

.hero{display:grid;grid-template-columns:minmax(0,360px) 1fr;gap:36px;align-items:end;margin-bottom:28px}
.yearlist{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:12px}
.yearlist li{display:grid;grid-template-columns:72px minmax(120px,1.3fr) minmax(0,1fr);gap:16px;align-items:center;cursor:default}
.yearlist .y{font-weight:700}.yearlist .y small{display:block;font-weight:400;font-size:12px;color:var(--muted)}
.yb{display:flex;align-items:center;gap:10px;min-width:0;width:100%}
.yb i{display:block;height:12px;border-radius:6px;background:var(--grad);flex:none}
.yb b{font-size:13px;color:var(--soft);font-weight:600;white-space:nowrap}
.yt{min-width:0}.yt b{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.yt span{display:block;font-size:13px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
@media(max-width:600px){.yearlist li{grid-template-columns:64px minmax(0,1fr);row-gap:4px}.yearlist .yt{grid-column:2}}
.share-wrap{display:flex;flex-direction:column;align-items:center;text-align:center}
.share{container-type:inline-size;width:min(100%,380px);aspect-ratio:9/16;margin-top:6px;border-radius:24px;overflow:hidden;
  background:radial-gradient(120% 70% at 85% 0%,#1f5fa8 0,transparent 60%),linear-gradient(180deg,#14304d,#0d1926);
  color:var(--text);text-align:left;display:flex;flex-direction:column;padding:7cqw 7cqw 6cqw;gap:4.5cqw;break-inside:avoid}
.sc-top{display:flex;justify-content:space-between;font-size:3.6cqw;color:var(--muted);font-weight:600}
.sc-hero{display:grid;grid-template-columns:38cqw 1fr;gap:4.5cqw;align-items:end}
.sc-photo{aspect-ratio:1;border-radius:6cqw 6cqw 6cqw 22cqw;overflow:hidden;background:var(--grad)}
.sc-photo img{width:100%;height:100%;object-fit:cover;filter:grayscale(1) contrast(1.15);mix-blend-mode:multiply;display:block}
.sc-k{font-size:3.4cqw;color:var(--muted)}
.sc-name{margin:1cqw 0 0;font:800 8.4cqw/1 'Bricolage Grotesque',sans-serif;letter-spacing:-.02em;overflow-wrap:anywhere;
  display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.sc-quote{margin:0;font:700 5cqw/1.2 'Bricolage Grotesque',sans-serif;color:var(--soft);
  display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.sc-lists{display:grid;grid-template-columns:1fr 1fr;gap:5cqw}
.sc-list h4{margin:0 0 2cqw;font-size:3.6cqw;color:var(--acc);font-weight:700}
.sc-list ol{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:2.2cqw}
.sc-list li{display:grid;grid-template-columns:5cqw 1fr;gap:1.5cqw;font-size:4.3cqw;line-height:1.25;min-width:0}
.sc-list li b{color:var(--muted);font-weight:700}
.sc-list li span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:600}
.sc-hours{flex:1;min-height:0;display:flex;flex-direction:column}
.sc-hours h4{margin:0 0 2cqw;font-size:3.6cqw;color:var(--acc);font-weight:700}
.sc-bars{flex:1;min-height:12cqw;display:flex;align-items:flex-end;gap:.8cqw}
.sc-bars i{flex:1;border-radius:1cqw 1cqw 0 0;background:#2e5d8a}.sc-bars i.pk{background:var(--grad)}
.sc-axis{display:flex;justify-content:space-between;font-size:2.8cqw;color:var(--muted);margin-top:1.2cqw}
.sc-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:2.5cqw}
.sc-stats div{background:rgba(255,255,255,.06);border-radius:3.5cqw;padding:3cqw;min-width:0}
.sc-stats b{display:block;font:800 6.4cqw/1.05 'Bricolage Grotesque',sans-serif;background:var(--grad);-webkit-background-clip:text;
  background-clip:text;-webkit-text-fill-color:transparent;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sc-stats b.txt{font-size:4.2cqw;line-height:1.15;white-space:normal;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.sc-stats b small{font-size:3.6cqw;margin-left:.6cqw}
.sc-stats span{display:block;font-size:2.9cqw;line-height:1.25;color:var(--muted);margin-top:1cqw}
.sc-top{align-items:center}
.sc-brand{display:flex;align-items:center;gap:2cqw;color:var(--soft)}
.sc-brand img{width:7.5cqw;height:7.5cqw;border-radius:2cqw}
.share-btn{margin-top:16px;border:0;font:700 15px Figtree,sans-serif;cursor:pointer}
.share-btn:disabled{opacity:.6;cursor:default}
.share-msg{margin-top:10px}
.duo{aspect-ratio:1;border-radius:28px 28px 28px 120px;overflow:hidden;background:var(--grad)}
.duo img{width:100%;height:100%;object-fit:cover;filter:grayscale(1) contrast(1.15);mix-blend-mode:multiply;display:block}
.hero-text h1{font-size:clamp(48px,9vw,104px);line-height:.92;margin:6px 0 26px;font-weight:800;letter-spacing:-.03em;overflow-wrap:anywhere}
.song{display:flex;gap:14px;align-items:center;background:var(--surface);border-radius:16px;padding:12px 16px;max-width:460px}
.song div{display:flex;flex-direction:column;min-width:0}.song b{font-size:18px}
.song span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}

.read{margin:8px 0 30px;max-width:760px}
.read h2{font-size:clamp(26px,4vw,38px);line-height:1.1;margin:0 0 10px;font-weight:700}
.read p{font-size:18px;color:#d0e1f4;margin:0}

.tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:14px}
.tile{background:var(--surface);border-radius:18px;padding:18px;display:flex;flex-direction:column}
.tile b{font-size:52px;line-height:1;font-weight:800;color:var(--acc);background:var(--grad);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;align-self:flex-start}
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
.signature span{color:var(--acc);font-weight:600}.signature p{color:#d0e1f4}

.when{display:grid;grid-template-columns:300px 1fr;gap:30px;align-items:center}
.weekdays{display:grid;grid-template-columns:repeat(7,1fr);gap:8px;height:150px}
.wd{display:flex;flex-direction:column;justify-content:flex-end;align-items:center;height:100%;gap:6px;cursor:pointer}
.wd i{display:block;width:100%;max-width:34px;background:linear-gradient(0deg,#4d8cf4,#5fd8f5);border-radius:4px 4px 0 0}
.wd small{color:var(--muted)}
.fact{margin:18px 0 0;color:#d0e1f4}

.obs{padding-left:18px;margin:0;display:grid;grid-template-columns:1fr 1fr;gap:10px 32px}
.recs{padding-left:24px;margin:0;display:grid;grid-template-columns:1fr 1fr;gap:14px 32px}
.recs li::marker{color:var(--muted)}.recs b{display:block}.recs span{color:var(--acc);font-size:14px;font-weight:600}
.recs p{margin:2px 0 0;color:var(--muted);font-size:14px}
.btn{display:inline-block;background:var(--grad);color:#101e2d;font-weight:700;padding:10px 18px;border-radius:999px;text-decoration:none}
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

.tip{position:fixed;z-index:9;pointer-events:none;background:#f0f7ff;color:#101e2d;font-size:13px;font-weight:600;
padding:6px 10px;border-radius:8px;max-width:280px;box-shadow:0 6px 20px rgba(0,0,0,.35)}

@media(max-width:820px){
 .share-wrap{padding-left:10px;padding-right:10px}
 .hero{grid-template-columns:1fr;gap:20px}.duo{max-width:320px}
 .tiles{grid-template-columns:1fr 1fr}.tile:first-child{grid-column:1/-1}.g2,.g3{grid-template-columns:1fr}
 .when{grid-template-columns:1fr}.tracks,.obs,.recs{grid-template-columns:1fr}.tile b{font-size:42px}
}
/* PDF/print: show all 3 top-10 tabs and no animations */
@media print{
 body{-webkit-print-color-adjust:exact;print-color-adjust:exact}
 .tabs{display:none}[data-panel]{display:grid!important;margin-top:8px}
 [data-panel]::before{content:attr(data-label);grid-column:1/-1;color:var(--muted);font-weight:600;margin-top:10px}
 .scroll{overflow:visible}.hero-text h1{animation:none!important}.card,.tile{break-inside:avoid}
 .share-wrap{display:none}
}
@media(prefers-reduced-motion:no-preference){.hero-text h1{animation:rise .7s cubic-bezier(.2,.8,.2,1) both}
 @keyframes rise{from{opacity:0;transform:translateY(18px)}to{opacity:1;transform:none}}}
"""

JS = r"""
// "Save image" button: only when the report is served by the web app, which renders the PNG
(()=>{
  const b=document.getElementById('share-btn'), msg=document.getElementById('share-msg');
  if(!b||!/^https?:$/.test(location.protocol)||!/\/reports\/wrapped_[\d-]+\.html$/.test(location.pathname))return;
  const name=location.pathname.split('/').pop().replace('.html','.png');
  const canShare=f=>navigator.canShare&&navigator.canShare({files:[f]});
  if(canShare(new File([''],'x.png',{type:'image/png'})))b.textContent=b.dataset.share;
  const label=b.textContent; b.hidden=false;
  b.onclick=async()=>{
    b.disabled=true;b.textContent=b.dataset.busy;msg.hidden=true;
    try{
      const r=await fetch(location.pathname+'/share.png');if(!r.ok)throw new Error(r.status);
      const file=new File([await r.blob()],name,{type:'image/png'});
      if(canShare(file)){try{await navigator.share({files:[file]})}catch(e){if(e.name!=='AbortError')throw e}}
      else{const a=document.createElement('a');a.href=URL.createObjectURL(file);a.download=name;document.body.append(a);a.click();a.remove()}
    }catch(e){msg.textContent=b.dataset.fail;msg.hidden=false}
    b.disabled=false;b.textContent=label;
  };
})();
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
