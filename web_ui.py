"""HTML for the web app (user-facing text in Spanish). Plain strings, no template engine."""
import hashlib
import html
import json
from datetime import datetime
from pathlib import Path

from common import AVG_TRACK_MIN, fmt_duration, weekly_suggestions
from i18n import lang, t

e = html.escape


def _icon_version() -> str:
    """Short hash of the icon, added to its URL (?v=...) so browsers drop their cached copy when it changes."""
    try:
        return hashlib.md5((Path(__file__).with_name("static") / "icon-192.png").read_bytes()).hexdigest()[:8]
    except OSError:
        return "1"


ICON_V = _icon_version()

CSS = """
:root{--bg:#101e2d;--surface:#1a2a3c;--raised:#233953;--line:#2e4967;--text:#f0f7ff;--muted:#9cb2cc;--soft:#d0e1f4;
--acc:#5cc6f2;--grad:linear-gradient(135deg,#4d8cf4,#5fd8f5);--ok:#0aac23;--bad:#eb6263;color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:linear-gradient(180deg,#14304d 0,var(--bg) 560px) no-repeat,var(--bg);color:var(--text);
font:16px/1.5 Figtree,system-ui,sans-serif;-webkit-font-smoothing:antialiased;min-height:100vh}
main{max-width:720px;margin:auto;padding:18px 18px 60px}
h1,h2,h3{font-family:'Bricolage Grotesque',Figtree,sans-serif;margin:0}
h2{font-size:24px;font-weight:700;letter-spacing:-.01em}p{margin:0}
a{color:var(--acc)}
.muted{color:var(--muted)}.small{font-size:14px}
.bar{display:flex;align-items:center;gap:10px;margin-bottom:26px}
.bar .logo{width:34px;height:34px;border-radius:9px}
.bar b{flex:1;min-width:0;font:700 16px 'Bricolage Grotesque',sans-serif;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bar img.av{width:34px;height:34px;border-radius:50%;object-fit:cover;background:var(--raised)}
.lang{display:inline-flex;background:var(--bg);border:1px solid var(--line);border-radius:999px;padding:2px}
.lang button{background:none;border:0;color:var(--muted);font:700 12px Figtree,sans-serif;padding:5px 9px;border-radius:999px;cursor:pointer}
.lang button[aria-pressed=true]{background:var(--raised);color:var(--text)}
.lang button:focus-visible{outline:2px solid var(--acc);outline-offset:1px}
.landing-top{display:flex;justify-content:flex-end}
.bar .out{color:var(--muted);font-size:14px;text-decoration:none;padding:6px 4px}
.hello{margin-bottom:22px}
.hello h1{font-size:clamp(38px,10vw,56px);line-height:1;font-weight:800;letter-spacing:-.03em;margin-bottom:8px;overflow-wrap:anywhere}
.card{background:var(--surface);border-radius:22px;padding:22px;margin-bottom:14px}
.card h2{margin-bottom:4px}.card>p.muted{margin-bottom:16px;font-size:15px}
.card.feature{position:relative;overflow:hidden}
.card.feature::before{content:"";position:absolute;inset:0 0 auto 0;height:4px;background:var(--grad)}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;border:0;border-radius:999px;
padding:14px 22px;font:700 16px Figtree,sans-serif;cursor:pointer;text-decoration:none;background:var(--grad);color:var(--bg)}
.btn.wide{width:100%}.btn.ghost{background:var(--raised);color:var(--text)}
.btn:disabled{opacity:.5;cursor:default}
.btn:focus-visible,textarea:focus-visible,input:focus-visible,select:focus-visible,.chip:focus-visible,.reports a:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
textarea,input[type=email],select{width:100%;background:var(--bg);color:var(--text);border:1px solid var(--line);
border-radius:14px;padding:12px 14px;font:16px Figtree,sans-serif}
textarea::placeholder,input::placeholder{color:#6f87a3}
textarea{min-height:92px;resize:vertical}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0 16px}
.chip{background:none;border:1px solid var(--line);color:var(--soft);border-radius:999px;padding:6px 13px;font:14px Figtree,sans-serif;cursor:pointer}
.chip:hover{border-color:var(--acc);color:var(--text)}
.chips-note{font-size:13px;color:var(--muted);margin-top:-8px;margin-bottom:14px}
.row{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:16px}
.row label{display:flex;gap:8px;align-items:center}
.row select{width:auto}
input[type=checkbox]{width:20px;height:20px;accent-color:var(--acc)}
.history{margin-top:18px}
.history-head{display:flex;justify-content:space-between;align-items:baseline;margin-bottom:8px}
.history-head h3{font-size:16px;font-weight:700}
.reports{list-style:none;padding:0 4px 0 0;margin:0;display:flex;flex-direction:column;gap:6px;max-height:212px;overflow-y:auto;
scrollbar-width:thin;scrollbar-color:var(--line) transparent;overscroll-behavior:contain}
.reports.fade{-webkit-mask-image:linear-gradient(180deg,#000 80%,transparent);mask-image:linear-gradient(180deg,#000 80%,transparent)}
.reports a{display:flex;justify-content:space-between;align-items:center;background:var(--bg);border-radius:12px;padding:11px 14px;text-decoration:none;color:var(--text)}
.reports a:hover{background:var(--raised)}
.reports span{color:var(--muted);font-size:14px}.reports .new{color:var(--acc);font-weight:600}
.note{background:var(--raised);border-radius:14px;padding:12px 14px;margin-bottom:14px;font-size:15px}
.note.bad{border-left:4px solid var(--bad)}
.landing{min-height:88vh;display:flex;flex-direction:column;justify-content:center;gap:22px}
.landing .logo{width:76px;height:76px;border-radius:20px}
.landing h1{font-size:clamp(44px,12vw,76px);line-height:.95;font-weight:800;letter-spacing:-.03em}
.landing ul{padding-left:20px;margin:0;color:var(--soft)}
.sheet{position:fixed;inset:auto 0 0 0;background:var(--surface);border-radius:22px 22px 0 0;padding:20px 18px 26px;
box-shadow:0 -10px 40px rgba(0,0,0,.45);max-height:75vh;display:flex;flex-direction:column;gap:12px}
.sheet[hidden]{display:none}
.sheet .head{display:flex;justify-content:space-between;align-items:center;gap:12px}
.sheet pre{margin:0;background:var(--bg);border-radius:14px;padding:12px;overflow:auto;flex:1;min-height:120px;
font:13px/1.5 ui-monospace,Consolas,monospace;color:var(--soft);white-space:pre-wrap}
.spin{width:18px;height:18px;border:3px solid var(--raised);border-top-color:var(--acc);border-radius:50%;animation:s 1s linear infinite}
@keyframes s{to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){.spin{animation-duration:3s}}
.toast{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);background:var(--text);color:var(--bg);
padding:10px 16px;border-radius:999px;font-weight:700}
footer{margin-top:26px;text-align:center}
@media(min-width:720px){.sheet{left:50%;transform:translateX(-50%);width:680px;bottom:20px;border-radius:22px}}
"""

HEAD = """<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#14304d">
<link rel="manifest" href="/manifest.webmanifest?v={v}"><link rel="apple-touch-icon" href="/static/apple-touch-icon.png?v={v}">
<link rel="icon" href="/static/icon-192.png?v={v}" sizes="192x192">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600..800&family=Figtree:wght@400;600;700&display=swap" rel="stylesheet">
<title>{title}</title><style>{css}</style></head><body>"""

# Language toggle: saves the choice (profile when logged in, session otherwise) and reloads
LANG_JS = r"""
document.querySelectorAll('.lang button').forEach(b=>b.onclick=async()=>{
  if(b.getAttribute('aria-pressed')==='true')return;
  await fetch('/api/lang',{method:'POST',headers:{'Content-Type':'application/json','X-Requested-With':'fetch'},
    body:JSON.stringify({lang:b.dataset.lang})});
  location.reload();
});
"""


def lang_toggle() -> str:
    cur = lang()
    btns = "".join(f"<button type='button' data-lang='{code}' aria-pressed='{'true' if code == cur else 'false'}' "
                   f"aria-label='{label}'>{code.upper()}</button>"
                   for code, label in (("es", "Español"), ("en", "English")))
    return f"<div class='lang' role='group' aria-label='{t('Idioma', 'Language')}'>{btns}</div>"


def page(title: str, body: str, script: str = "") -> str:
    return (HEAD.format(title=e(title), css=CSS, v=ICON_V, lang=lang()) + f"<main>{body}</main>"
            + f"<script>{LANG_JS}{script}</script></body></html>")


def landing(owner_name: str, message: str = "") -> str:
    note = f"<p class='note bad'>{e(message)}</p>" if message else ""
    return page("Spotify + Claude", f"""
<div class="landing-top">{lang_toggle()}</div>
<section class="landing">
  <img class="logo" src="/static/icon-192.png?v={ICON_V}" alt="">
  <h1>{t('Tu música, leída por Claude', 'Your music, read by Claude')}</h1>
  <ul>
    <li>{t('Tu Wrapped cuando quieras, con gráficos y un análisis de tu perfil', 'Your Wrapped whenever you want, with charts and an analysis of your taste')}</li>
    <li>{t('Playlists armadas con IA a partir de lo que tenés ganas de escuchar', 'AI-built playlists from whatever you feel like listening to')}</li>
    <li>{t('Recomendaciones nuevas cada semana, directo en tu Spotify', 'New recommendations every week, straight into your Spotify')}</li>
  </ul>
  {note}
  <a class="btn wide" href="/login">{t('Entrar con Spotify', 'Sign in with Spotify')}</a>
  <p class="muted small">{t(f'Es una app privada: {e(owner_name)} tiene que habilitar tu cuenta de Spotify para que puedas entrar.', f'This is a private app: {e(owner_name)} has to enable your Spotify account before you can sign in.')}</p>
</section>""")


def not_allowed(owner_name: str) -> str:
    return page(t("Cuenta no habilitada", "Account not enabled"), f"""
<div class="landing-top">{lang_toggle()}</div>
<section class="landing">
  <img class="logo" src="/static/icon-192.png?v={ICON_V}" alt="">
  <h1>{t('Casi…', 'Almost…')}</h1>
  <p>{t(f'Tu cuenta de Spotify todavía no está habilitada en esta app. Pedile a {e(owner_name)} que te agregue (necesita el mail de tu cuenta de Spotify) y volvé a intentar.', f'Your Spotify account isn’t enabled in this app yet. Ask {e(owner_name)} to add you (they need your Spotify account email) and try again.')}</p>
  <a class="btn wide" href="/login">{t('Probar de nuevo', 'Try again')}</a>
</section>""")


def _fmt_report(name: str) -> str:
    try:
        d = datetime.strptime(name, "wrapped_%Y-%m-%d.html")
        return d.strftime("%m/%d/%Y") if lang() == "en" else d.strftime("%d/%m/%Y")
    except ValueError:
        return name


def dashboard(ctx: dict) -> str:
    p = ctx["profile"]
    avatar = f"<img class='av' src='{e(p['image'])}' alt=''>" if p.get("image") else ""
    alert = ""
    if p.get("needs_login"):
        alert = ("<p class='note bad'>" + t("Spotify pidió que vuelvas a autorizar la app. ",
                                            "Spotify asked you to authorize the app again. ")
                 + f"<a href='/login'>{t('Volvé a entrar con Spotify', 'Sign in with Spotify again')}</a>.</p>")
    latest, see = t("Último", "Latest"), t("Ver", "Open")
    reports = "".join(f"<li><a href='/reports/{e(r)}'>{t('Wrapped del', 'Wrapped from')} {_fmt_report(r)}"
                      f"<span class='{'new' if i == 0 else ''}'>{latest if i == 0 else see}</span></a></li>"
                      for i, r in enumerate(ctx["reports"]))
    n = len(ctx["reports"])
    saved = t(f"{n} guardado{'s' if n != 1 else ''}", f"{n} saved")
    reports_html = (f"<div class='history'><div class='history-head'><h3>{t('Tus Wrapped anteriores', 'Your past Wrapped')}</h3>"
                    f"<span class='muted small'>{saved}</span></div>"
                    f"<ul class='reports{' fade' if n > 5 else ''}' id='reports'>{reports}</ul></div>") if n else ""
    left = ctx["calls_left"]
    limit = ("" if left is None else
             "<p class='muted small' style='margin-top:10px'>"
             + t(f"Te quedan {left} usos de IA por hoy.", f"You have {left} AI uses left today.") + "</p>")
    spend = (f" · <span style='white-space:nowrap'>{t('Gasto total en Claude', 'Total Claude spend')}: US$ {ctx['total_spend']:.2f}</span>"
             if ctx.get("total_spend") is not None else "")
    checked = "checked" if p.get("weekly_email") else ""
    chips = "".join(f"<button class='chip' type='button'>{e(c)}</button>" for c in weekly_suggestions())
    tracks = t("temas", "tracks")
    options = "".join(f"<option value='{k}' {'selected' if k == 25 else ''}>{k} {tracks} · ~{fmt_duration(k * AVG_TRACK_MIN)}</option>"
                      for k in (10, 15, 20, 25, 30, 40, 50))
    name = e(p.get('display_name') or t('vos', 'there'))
    body = f"""
<header class="bar"><img class="logo" src="/static/icon-192.png?v={ICON_V}" alt=""><b>Spotify + Claude</b>{lang_toggle()}{avatar}
<a href="/logout" class="out">{t('Salir', 'Log out')}</a></header>
<section class="hello"><h1>{t('Hola', 'Hi')}, {name}</h1>
<p class="muted small">{t('Tus datos son solo tuyos', 'Your data is only yours')}{spend}</p></section>
{alert}
<section class="card feature">
  <h2>{t('Tu Wrapped', 'Your Wrapped')}</h2>
  <p class="muted">{t('Estadísticas, gráficos y la lectura de Claude sobre lo que escuchás. Tarda un minuto.', 'Stats, charts and Claude’s take on what you listen to. Takes about a minute.')}</p>
  <button class="btn wide" id="wrapped">{t('Generar mi Wrapped', 'Generate my Wrapped')}</button>
  {reports_html}
</section>
<section class="card">
  <h2>{t('Nueva playlist', 'New playlist')}</h2>
  <p class="muted">{t('Un mood, una actividad, una época, una persona, una peli… lo que se te ocurra.', 'A mood, an activity, an era, a person, a movie… anything you can think of.')}</p>
  <textarea id="request" placeholder="{t('¿Qué querés escuchar?', 'What do you want to listen to?')}"></textarea>
  <div class="chips">{chips}</div>
  <p class="chips-note">{t('Ideas nuevas cada lunes', 'New ideas every Monday')}</p>
  <div class="row"><select id="n" aria-label="{t('Cantidad de temas', 'Number of tracks')}">{options}</select>
    <label><input type="checkbox" id="taste" checked> {t('Basarme en lo que escucho', 'Use my listening taste')}</label></div>
  <button class="btn wide" id="playlist">{t('Crear playlist', 'Create playlist')}</button>
  {limit}
</section>
<section class="card">
  <h2>{t('Wrapped por mail', 'Wrapped by email')}</h2>
  <p class="muted">{t('Todos los domingos a las 10 te llega tu Wrapped de la semana, con PDF y versión interactiva.', 'Every Sunday at 10 AM (Argentina time) you get your weekly Wrapped, with a PDF and an interactive version.')}</p>
  <input type="email" id="email" placeholder="{t('tu@mail.com', 'you@email.com')}" value="{e(p.get('email') or '')}">
  <div class="row" style="margin:12px 0 14px"><label><input type="checkbox" id="weekly" {checked}> {t('Quiero recibirlo', 'Send it to me')}</label></div>
  <button class="btn ghost" id="save">{t('Guardar', 'Save')}</button>
</section>
<footer class="muted small">{t('Agregala a tu pantalla de inicio desde el menú del navegador para usarla como una app.', 'Add it to your home screen from the browser menu to use it like an app.')}</footer>
<section class="sheet" id="sheet" hidden>
  <div class="head"><h2 id="sheet-title">{t('Trabajando…', 'Working…')}</h2><span class="spin" id="spin"></span></div>
  <pre id="log"></pre>
  <div class="row" id="actions" style="margin:0"></div>
</section>"""
    return page("Spotify + Claude", body, js())


def js() -> str:
    texts = {"done": t("¡Listo!", "Done!"), "close": t("Cerrar", "Close"), "failed": t("No se pudo", "Something went wrong"),
             "error": t("Error", "Error"), "relogin": t("Entrar de nuevo con Spotify", "Sign in with Spotify again"),
             "wrapped": t("Generando tu Wrapped", "Generating your Wrapped"),
             "playlist": t("Creando tu playlist", "Creating your playlist"),
             "saved": t("Guardado", "Saved"), "notSaved": t("No se pudo guardar", "Couldn't save")}
    return "const T=" + json.dumps(texts, ensure_ascii=False) + ";\n" + JS


JS = r"""
const $ = id => document.getElementById(id);
const H = {'Content-Type':'application/json','X-Requested-With':'fetch'};
function toast(t){const d=document.createElement('div');d.className='toast';d.textContent=t;document.body.append(d);setTimeout(()=>d.remove(),2500)}
function busy(on){['wrapped','playlist'].forEach(id=>$(id).disabled=on)}
function actions(list){$('actions').innerHTML='';list.forEach(([label,href,ghost,onclick])=>{
  const a=document.createElement(href?'a':'button');a.className='btn'+(ghost?' ghost':'');a.textContent=label;
  if(href){a.href=href;if(href.startsWith('http'))a.target='_blank'} if(onclick)a.onclick=onclick;$('actions').append(a)})}
async function start(url, body, title){
  busy(true);$('sheet').hidden=false;$('sheet-title').textContent=title;$('log').textContent='';$('spin').hidden=false;actions([]);
  let r=await fetch(url,{method:'POST',headers:H,body:JSON.stringify(body||{})});let j=await r.json();
  if(!r.ok){finish({status:'error',error:j.error,login:j.login});return}
  poll(j.task_id);
}
async function poll(id){
  const r=await fetch('/api/tasks/'+id);const j=await r.json();
  $('log').textContent=j.log||'';$('log').scrollTop=$('log').scrollHeight;
  if(j.status==='running'||j.status==='queued'){setTimeout(()=>poll(id),1500);return}
  finish(j);
}
function closeSheet(){ $("sheet").hidden=true; busy(false); }
function finish(j){
  $('spin').hidden=true;
  if(j.status==='done'){$('sheet-title').textContent=T.done;
    actions([[j.result.label,j.result.url,false],[T.close,null,true,()=>{closeSheet(); if(j.result.reload) location.reload()}]]);}
  else{$('sheet-title').textContent=T.failed;$('log').textContent+=(j.log?'\n':'')+(j.error||T.error);
    actions(j.login?[[T.relogin,'/login',false]]:[[T.close,null,true,closeSheet]]);}
}
$('wrapped').onclick=()=>start('/api/wrapped',{},T.wrapped);
$('playlist').onclick=()=>{const t=$('request').value.trim(); if(!t){$('request').focus();return}
  start('/api/playlist',{request:t,n:+$('n').value,use_taste:$('taste').checked},T.playlist)};
document.querySelectorAll('.chip').forEach(c=>c.onclick=()=>{$('request').value=c.textContent;$('request').focus()});
const rl=$('reports'); if(rl){const f=()=>rl.classList.toggle('fade',rl.scrollTop+rl.clientHeight<rl.scrollHeight-4);rl.onscroll=f;f()}
$('save').onclick=async()=>{const r=await fetch('/api/settings',{method:'POST',headers:H,
  body:JSON.stringify({email:$('email').value.trim(),weekly_email:$('weekly').checked})});
  const j=await r.json(); toast(r.ok?T.saved:(j.error||T.notSaved))};
"""
