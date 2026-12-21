"""HTML for the web app (user-facing text in Spanish). Plain strings, no template engine."""
import html
from datetime import datetime

from common import AVG_TRACK_MIN, fmt_duration

e = html.escape

CSS = """
:root{--bg:#17122b;--surface:#221c3a;--raised:#2d2650;--line:#3a3263;--text:#f4f0ff;--muted:#a79fc9;
--acc:#9887ef;--hot:#e24d8b;--ok:#0aac23;--bad:#eb6263;color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.5 Figtree,system-ui,sans-serif;-webkit-font-smoothing:antialiased}
main{max-width:720px;margin:auto;padding:22px 18px 60px}
h1,h2,h3{font-family:'Bricolage Grotesque',Figtree,sans-serif;margin:0}
h2{font-size:22px;font-weight:700}p{margin:0}
a{color:var(--acc)}
.muted{color:var(--muted)}.small{font-size:14px}
.top{display:flex;align-items:center;gap:12px;margin-bottom:22px}
.top img,.top .ph{width:44px;height:44px;border-radius:50%;object-fit:cover;background:var(--raised)}
.top div{flex:1;min-width:0}.top b{display:block;font-size:18px}
.card{background:var(--surface);border-radius:22px;padding:20px;margin-bottom:14px}
.card h2{margin-bottom:4px}.card>p.muted{margin-bottom:14px;font-size:15px}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;border:0;border-radius:999px;
padding:13px 22px;font:700 16px Figtree,sans-serif;cursor:pointer;text-decoration:none;background:var(--acc);color:var(--bg)}
.btn.wide{width:100%}.btn.ghost{background:var(--raised);color:var(--text)}
.btn:disabled{opacity:.5;cursor:default}
.btn:focus-visible,textarea:focus-visible,input:focus-visible,select:focus-visible{outline:2px solid var(--text);outline-offset:2px}
textarea,input[type=email],select{width:100%;background:var(--bg);color:var(--text);border:1px solid var(--line);
border-radius:14px;padding:12px 14px;font:16px Figtree,sans-serif}
textarea{min-height:92px;resize:vertical}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0 14px}
.chip{background:var(--raised);border:0;color:var(--text);border-radius:999px;padding:6px 12px;font:14px Figtree,sans-serif;cursor:pointer}
.row{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:16px}
.row label{display:flex;gap:8px;align-items:center}
.row select{width:auto}
input[type=checkbox]{width:20px;height:20px;accent-color:var(--acc)}
.reports{list-style:none;padding:0;margin:14px 0 0;display:flex;flex-direction:column;gap:6px}
.reports a{display:flex;justify-content:space-between;background:var(--bg);border-radius:12px;padding:10px 14px;text-decoration:none;color:var(--text)}
.reports span{color:var(--muted)}
.note{background:var(--raised);border-radius:14px;padding:12px 14px;margin-bottom:14px;font-size:15px}
.note.bad{border-left:4px solid var(--bad)}
.landing{min-height:85vh;display:flex;flex-direction:column;justify-content:center;gap:22px}
.landing h1{font-size:clamp(44px,12vw,76px);line-height:.95;font-weight:800;letter-spacing:-.03em}
.landing ul{padding-left:20px;margin:0;color:#d9d2f2}
.sheet{position:fixed;inset:auto 0 0 0;background:var(--surface);border-radius:22px 22px 0 0;padding:20px 18px 26px;
box-shadow:0 -10px 40px rgba(0,0,0,.45);max-height:75vh;display:flex;flex-direction:column;gap:12px}
.sheet[hidden]{display:none}
.sheet .head{display:flex;justify-content:space-between;align-items:center;gap:12px}
.sheet pre{margin:0;background:var(--bg);border-radius:14px;padding:12px;overflow:auto;flex:1;min-height:120px;
font:13px/1.5 ui-monospace,Consolas,monospace;color:#d9d2f2;white-space:pre-wrap}
.spin{width:18px;height:18px;border:3px solid var(--raised);border-top-color:var(--acc);border-radius:50%;animation:s 1s linear infinite}
@keyframes s{to{transform:rotate(360deg)}}
.toast{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);background:var(--text);color:var(--bg);
padding:10px 16px;border-radius:999px;font-weight:700}
footer{margin-top:26px;text-align:center}
@media(min-width:720px){.sheet{left:50%;transform:translateX(-50%);width:680px;bottom:20px;border-radius:22px}}
"""

HEAD = """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#17122b">
<link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" href="/static/icon-192.png">
<link rel="icon" href="/static/icon-192.png">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600..800&family=Figtree:wght@400;600;700&display=swap" rel="stylesheet">
<title>{title}</title><style>{css}</style></head><body>"""


def page(title: str, body: str, script: str = "") -> str:
    return (HEAD.format(title=e(title), css=CSS) + f"<main>{body}</main>"
            + (f"<script>{script}</script>" if script else "") + "</body></html>")


def landing(owner_name: str, message: str = "") -> str:
    note = f"<p class='note bad'>{e(message)}</p>" if message else ""
    return page("Spotify + Claude", f"""
<section class="landing">
  <h1>Tu música, leída por Claude</h1>
  <ul>
    <li>Tu Wrapped cuando quieras, con gráficos y un análisis de tu perfil</li>
    <li>Playlists armadas con IA a partir de lo que tenés ganas de escuchar</li>
    <li>Recomendaciones nuevas cada semana, directo en tu Spotify</li>
  </ul>
  {note}
  <a class="btn wide" href="/login">Entrar con Spotify</a>
  <p class="muted small">Es una app privada: {e(owner_name)} tiene que habilitar tu cuenta de Spotify para que puedas entrar.</p>
</section>""")


def not_allowed(owner_name: str) -> str:
    return page("Cuenta no habilitada", f"""
<section class="landing">
  <h1>Casi…</h1>
  <p>Tu cuenta de Spotify todavía no está habilitada en esta app. Pedile a {e(owner_name)} que te agregue
  (necesita el mail de tu cuenta de Spotify) y volvé a intentar.</p>
  <a class="btn wide" href="/login">Probar de nuevo</a>
</section>""")


def _fmt_report(name: str) -> str:
    try:
        d = datetime.strptime(name, "wrapped_%Y-%m-%d.html")
        return d.strftime("%d/%m/%Y")
    except ValueError:
        return name


def dashboard(ctx: dict) -> str:
    p = ctx["profile"]
    avatar = (f"<img src='{e(p['image'])}' alt=''>" if p.get("image") else "<span class='ph'></span>")
    alert = ""
    if p.get("needs_login"):
        alert = ("<p class='note bad'>Spotify pidió que vuelvas a autorizar la app. "
                 "<a href='/login'>Volvé a entrar con Spotify</a>.</p>")
    reports = "".join(f"<li><a href='/reports/{e(r)}'>Wrapped del {_fmt_report(r)}<span>Ver →</span></a></li>"
                      for r in ctx["reports"][:8])
    reports_html = f"<ul class='reports'>{reports}</ul>" if reports else ""
    limit = ("" if ctx["calls_left"] is None else
             f"<p class='muted small' style='margin-top:10px'>Te quedan {ctx['calls_left']} usos de IA por hoy.</p>")
    spend = (f" · Gasto total en Claude: US$ {ctx['total_spend']:.2f}" if ctx.get("total_spend") is not None else "")
    checked = "checked" if p.get("weekly_email") else ""
    chips = "".join(f"<button class='chip' type='button'>{e(c)}</button>" for c in
                    ["tarde de lluvia, tranquilo pero no triste", "para entrenar, energía alta",
                     "rock nacional de los 80", "para manejar de noche"])
    options = "".join(f"<option value='{n}' {'selected' if n == 25 else ''}>{n} temas · ~{fmt_duration(n * AVG_TRACK_MIN)}</option>"
                      for n in (10, 15, 20, 25, 30, 40, 50))
    body = f"""
<header class="top">{avatar}<div><b>Hola, {e(p.get('display_name') or 'vos')}</b>
<span class="muted small">Tus datos son solo tuyos{spend}</span></div><a href="/logout" class="small">Salir</a></header>
{alert}
<section class="card">
  <h2>Tu Wrapped</h2>
  <p class="muted">Estadísticas, gráficos y la lectura de Claude sobre lo que escuchás. Tarda un minuto.</p>
  <button class="btn wide" id="wrapped">Generar mi Wrapped</button>
  {reports_html}
</section>
<section class="card">
  <h2>Nueva playlist</h2>
  <p class="muted">Un mood, una actividad, una época, una persona, una peli… lo que se te ocurra.</p>
  <textarea id="request" placeholder="¿Qué querés escuchar?"></textarea>
  <div class="chips">{chips}</div>
  <div class="row"><select id="n">{options}</select>
    <label><input type="checkbox" id="taste" checked> Basarme en lo que escucho</label></div>
  <button class="btn wide" id="playlist">Crear playlist</button>
  {limit}
</section>
<section class="card">
  <h2>Wrapped por mail</h2>
  <p class="muted">Todos los domingos a las 10 te llega tu Wrapped de la semana, con PDF y versión interactiva.</p>
  <input type="email" id="email" placeholder="tu@mail.com" value="{e(p.get('email') or '')}">
  <div class="row" style="margin:12px 0 14px"><label><input type="checkbox" id="weekly" {checked}> Quiero recibirlo</label></div>
  <button class="btn ghost" id="save">Guardar</button>
</section>
<footer class="muted small">Agregala a tu pantalla de inicio desde el menú del navegador para usarla como una app.</footer>
<section class="sheet" id="sheet" hidden>
  <div class="head"><h2 id="sheet-title">Trabajando…</h2><span class="spin" id="spin"></span></div>
  <pre id="log"></pre>
  <div class="row" id="actions" style="margin:0"></div>
</section>"""
    return page("Spotify + Claude", body, JS)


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
  if(j.status==='done'){$('sheet-title').textContent='¡Listo!';
    actions([[j.result.label,j.result.url,false],['Cerrar',null,true,()=>{closeSheet(); if(j.result.reload) location.reload()}]]);}
  else{$('sheet-title').textContent='No se pudo';$('log').textContent+=(j.log?'\n':'')+(j.error||'Error');
    actions(j.login?[['Entrar de nuevo con Spotify','/login',false]]:[["Cerrar",null,true,closeSheet]]);}
}
$('wrapped').onclick=()=>start('/api/wrapped',{},'Generando tu Wrapped');
$('playlist').onclick=()=>{const t=$('request').value.trim(); if(!t){$('request').focus();return}
  start('/api/playlist',{request:t,n:+$('n').value,use_taste:$('taste').checked},'Creando tu playlist')};
document.querySelectorAll('.chip').forEach(c=>c.onclick=()=>{$('request').value=c.textContent;$('request').focus()});
$('save').onclick=async()=>{const r=await fetch('/api/settings',{method:'POST',headers:H,
  body:JSON.stringify({email:$('email').value.trim(),weekly_email:$('weekly').checked})});
  const j=await r.json(); toast(r.ok?'Guardado':(j.error||'No se pudo guardar'))};
"""
