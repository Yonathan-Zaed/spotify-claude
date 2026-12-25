"""Multi-user web app: each person logs in with their own Spotify account.

Run locally:   uvicorn webapp:app --reload      (needs SESSION_SECRET and a redirect URI
               registered in the Spotify dashboard, e.g. http://127.0.0.1:8000/callback)
In Azure:      python job.py web                (see AZURE.md)

Long tasks (Wrapped, playlists) run in a small thread pool; the page polls their status.
Claude usage is paid by the app owner, so non-owners get a daily limit (DAILY_LIMIT).
"""
import hashlib
import io
import json
import os
import re
import secrets
import sys
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import spotipy
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from spotipy.cache_handler import MemoryCacheHandler
from starlette.middleware.sessions import SessionMiddleware

import web_ui
from i18n import norm, t, use_lang
from common import SpotifyAuthNeeded, calls_today, get_spotify, spotify_oauth, total_spent
from storage import get_store, load_profile, save_profile, user_workspace

BASE_DIR = Path(__file__).resolve().parent
OWNER_NAME = os.getenv("OWNER_NAME", "el dueño de la app")
DAILY_LIMIT = int(os.getenv("DAILY_LIMIT", "5"))
WEB_BASE_URL = os.getenv("WEB_BASE_URL", "")
REPORT_NAME = re.compile(r"^wrapped_\d{4}-\d{2}-\d{2}\.html$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

store = get_store()
app = FastAPI(title="Spotify + Claude", docs_url=None, redoc_url=None)
app.add_middleware(SessionMiddleware, secret_key=os.environ["SESSION_SECRET"], same_site="lax",
                   https_only=WEB_BASE_URL.startswith("https"), max_age=60 * 60 * 24 * 30)
if (BASE_DIR / "static").is_dir():
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


# ---------- Per-task log capture (print() from each worker thread goes to its own task) ----------

class _ThreadRouter(io.TextIOBase):
    def __init__(self, original):
        self.original, self.local = original, threading.local()

    def write(self, s):
        buf = getattr(self.local, "buf", None)
        if buf is not None:
            buf.append(s)
        elif self.original:
            self.original.write(s)
        return len(s)

    def flush(self):
        if self.original:
            self.original.flush()


sys.stdout = _ThreadRouter(sys.stdout)

TASKS: dict[str, dict] = {}
_lock = threading.Lock()
_start_lock = threading.Lock()
_pool = ThreadPoolExecutor(max_workers=2)


def _submit(uid: str, kind: str, fn, task_lang: str = "es") -> str:
    task_id = uuid.uuid4().hex
    task = {"uid": uid, "kind": kind, "status": "queued", "log": [], "result": None, "error": None,
            "login": False, "created": time.time()}
    with _lock:
        for k in [k for k, t in TASKS.items() if time.time() - t["created"] > 3600]:
            del TASKS[k]
        TASKS[task_id] = task

    def run():
        sys.stdout.local.buf = task["log"]
        task["status"] = "running"
        with use_lang(task_lang):
            try:
                task["result"] = fn()
                task["status"] = "done"
            except SpotifyAuthNeeded:
                task.update(status="error", login=True,
                            error=t("Spotify pidió que vuelvas a iniciar sesión.", "Spotify asked you to sign in again."))
            except Exception as ex:
                print(traceback.format_exc(), file=sys.__stderr__)
                task.update(status="error", error=t("Algo falló: ", "Something failed: ") + str(ex))
            finally:
                sys.stdout.local.buf = None

    _pool.submit(run)
    return task_id


def _busy(uid: str) -> bool:
    return any(t["uid"] == uid and t["status"] in ("queued", "running") for t in TASKS.values())


# ---------- Helpers ----------

def _uid(request: Request) -> str | None:
    return request.session.get("uid")


def _lang(request: Request, profile: dict | None = None) -> str:
    """The user's chosen language: profile when logged in, else the session (default Spanish)."""
    if profile is None and _uid(request):
        profile = load_profile(store, _uid(request))
    return norm((profile or {}).get("lang") or request.session.get("lang"))


async def _json_body(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _api_guard(request: Request):
    """Logged in + header that a cross-site form can't send (basic CSRF protection)."""
    uid = _uid(request)
    with use_lang(request.session.get("lang")):
        if not uid:
            return None, JSONResponse({"error": t("Tenés que iniciar sesión.", "You need to sign in."), "login": True}, 401)
        if request.headers.get("x-requested-with") != "fetch":
            return None, JSONResponse({"error": t("Pedido inválido.", "Invalid request.")}, 400)
    return uid, None


def _limit_left(uid: str, profile: dict) -> int | None:
    if profile.get("owner"):
        return None
    usage = (store.read(uid, "usage.csv") or b"").decode()
    return max(0, DAILY_LIMIT - calls_today(usage))


def _all_spend() -> float:
    return sum(total_spent((store.read(u, "usage.csv") or b"").decode()) for u in store.list_users())


# ---------- Pages ----------

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    uid = _uid(request)
    if not uid:
        with use_lang(_lang(request)):
            return web_ui.landing(OWNER_NAME, request.session.pop("flash", ""))
    profile = load_profile(store, uid)
    reports = sorted((r for r in store.list(uid, "reports") if REPORT_NAME.match(r)), reverse=True)
    ctx = {"profile": profile, "reports": reports, "calls_left": _limit_left(uid, profile),
           "total_spend": _all_spend() if profile.get("owner") else None}
    with use_lang(_lang(request, profile)):
        return web_ui.dashboard(ctx)


@app.get("/login")
def login(request: Request, next: str = "/"):
    state = secrets.token_urlsafe(24)
    request.session["oauth_state"] = state
    request.session["next"] = next if re.fullmatch(r"/(?![/\\])[\w\-./?=&%]*", next) else "/"
    oauth = spotify_oauth(headless=True, cache_handler=MemoryCacheHandler())
    return RedirectResponse(oauth.get_authorize_url(state=state))


@app.get("/callback")
def callback(request: Request, code: str = "", state: str = "", error: str = ""):
    if error or not code or state != request.session.pop("oauth_state", None):
        with use_lang(request.session.get("lang")):
            request.session["flash"] = t("No se pudo iniciar sesión con Spotify. Probá de nuevo.",
                                         "Couldn't sign in with Spotify. Please try again.")
        return RedirectResponse("/")
    oauth = spotify_oauth(headless=True, cache_handler=MemoryCacheHandler())
    token = oauth.get_access_token(code, as_dict=True, check_cache=False)
    sp = spotipy.Spotify(auth=token["access_token"], requests_timeout=15)
    try:
        me = sp.current_user()
    except spotipy.SpotifyException as ex:
        if ex.http_status == 403:  # not in the app's allowlist (Development Mode)
            with use_lang(request.session.get("lang")):
                return HTMLResponse(web_ui.not_allowed(OWNER_NAME), 403)
        raise
    uid = me["id"]
    store.write(uid, ".spotify_cache", json.dumps(token).encode())
    profile = load_profile(store, uid)
    images = me.get("images") or []
    profile.update(display_name=me.get("display_name") or uid, needs_login=False,
                   image=images[0]["url"] if images else None)
    if not profile.get("lang") and request.session.get("lang"):
        profile["lang"] = norm(request.session["lang"])   # keep what they picked before signing in
    save_profile(store, uid, profile)
    request.session["uid"] = uid
    return RedirectResponse(request.session.pop("next", "/"))


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/")


@app.get("/reports/{name}", response_class=HTMLResponse)
def report(request: Request, name: str):
    uid = _uid(request)
    if not uid:
        return RedirectResponse(f"/login?next=/reports/{name}")
    data = store.read(uid, f"reports/{name}") if REPORT_NAME.match(name) else None
    if data is None:
        with use_lang(_lang(request)):
            return HTMLResponse(web_ui.page(t("No encontrado", "Not found"),
                                            f"<p>{t('Ese reporte no existe.', 'That report does not exist.')}</p>"), 404)
    with use_lang(_lang(request)):
        return HTMLResponse(_with_back_link(data.decode("utf-8")))


BACK_CSS = ("<style>.app-back{display:inline-flex;align-items:center;gap:6px;margin:0 0 16px;padding:8px 15px 8px 10px;"
            "border-radius:999px;background:#233953;color:#f0f7ff;font:600 14px Figtree,system-ui,sans-serif;"
            "text-decoration:none}.app-back:hover{background:#2e4967}"
            ".app-back:focus-visible{outline:2px solid #5cc6f2;outline-offset:2px}"
            ".app-back svg{width:16px;height:16px}@media print{.app-back{display:none}}</style>")
BACK_ICON = ("<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2.5' stroke-linecap='round' "
             "stroke-linejoin='round' aria-hidden='true'><path d='M15 18l-6-6 6-6'/></svg>")


def _with_back_link(page: str) -> str:
    """Adds a 'back to the app' button to a stored Wrapped (also older ones), only when served by the web app."""
    link = f"{BACK_CSS}<a class='app-back' href='/'>{BACK_ICON}{t('Volver', 'Back')}</a>"
    for tag in ("<main>", "<body>"):
        if tag in page:
            return page.replace(tag, tag + link, 1)
    return link + page


@app.get("/reports/{name}/share.png")
def report_share_png(request: Request, name: str):
    """The Wrapped's summary card as a PNG (rendered with Chromium, cached next to the report)."""
    uid = _uid(request)
    html = store.read(uid, f"reports/{name}") if uid and REPORT_NAME.match(name) else None
    if html is None:
        return Response(status_code=404)
    key = f"reports/{name[:-5]}.{hashlib.md5(html).hexdigest()[:8]}.png"   # new hash if the report is regenerated
    png = store.read(uid, key)
    if png is None:
        import pdf
        png = pdf.share_card_png(html.decode("utf-8"))
        store.write(uid, key, png, "image/png")
    return Response(png, media_type="image/png",
                    headers={"Content-Disposition": f'inline; filename="{name[:-5]}.png"',
                             "Cache-Control": "private, max-age=86400"})


@app.get("/usage", response_class=HTMLResponse)
def usage_page(request: Request, month: str = ""):
    """Owner-only summary of Claude tokens and spend per user."""
    import usage
    uid = _uid(request)
    if not uid:
        return RedirectResponse("/login?next=/usage")
    profile = load_profile(store, uid)
    with use_lang(_lang(request, profile)):
        if not profile.get("owner"):
            return HTMLResponse(web_ui.page(t("No encontrado", "Not found"),
                                            f"<p>{t('Esta página no existe.', 'This page does not exist.')}</p>"), 404)
        users = usage.collect(store)
        months = usage.months_with_data(users)
        if month not in months:
            month = usage.current_month()
        return web_ui.usage_page({"summary": usage.summary(users, month), "months": months,
                                  "totals": usage.monthly_totals(users)})


@app.get("/manifest.webmanifest")
def manifest():
    return JSONResponse({
        "name": "Spotify + Claude", "short_name": "Spotify+Claude", "start_url": "/", "display": "standalone",
        "background_color": "#101e2d", "theme_color": "#14304d", "lang": "es",
        "icons": [{"src": f"/static/icon-192.png?v={web_ui.ICON_V}", "sizes": "192x192", "type": "image/png"},
                  {"src": f"/static/icon-512.png?v={web_ui.ICON_V}", "sizes": "512x512", "type": "image/png"},
                  {"src": f"/static/icon-maskable-512.png?v={web_ui.ICON_V}", "sizes": "512x512", "type": "image/png",
                   "purpose": "maskable"}],
    }, media_type="application/manifest+json")


@app.get("/healthz")
def healthz():
    return Response("ok")


# ---------- API ----------

def _start(request: Request, kind: str, work):
    uid, err = _api_guard(request)
    if err:
        return err
    profile = load_profile(store, uid)
    task_lang = _lang(request, profile)
    with use_lang(task_lang), _start_lock:
        if _busy(uid):
            return JSONResponse({"error": t("Ya hay algo en marcha, esperá a que termine.",
                                            "Something is already running, wait for it to finish.")}, 409)
        left = _limit_left(uid, profile)
        if left is not None and left <= 0:
            return JSONResponse({"error": t(f"Llegaste al límite de {DAILY_LIMIT} usos de IA por hoy. Mañana se renueva.",
                                            f"You reached today's limit of {DAILY_LIMIT} AI uses. It resets tomorrow.")}, 429)
        return {"task_id": _submit(uid, kind, lambda: work(uid), task_lang)}


@app.post("/api/wrapped")
def api_wrapped(request: Request):
    def work(uid):
        import wrapped
        with user_workspace(store, uid):
            info = wrapped.generate(use_claude=True, playlist=True, sp=get_spotify(headless=True))
            name = info["path"].name
            store.write(uid, f"reports/{name}", info["path"].read_bytes(), "text/html; charset=utf-8")
        return {"label": t("Ver mi Wrapped", "See my Wrapped"), "url": f"/reports/{name}", "reload": True}
    return _start(request, "wrapped", work)


@app.post("/api/playlist")
async def api_playlist(request: Request):
    body = await _json_body(request)
    text = str(body.get("request", "")).strip()[:500]
    try:
        n = max(5, min(50, int(body.get("n") or 25)))
    except (TypeError, ValueError):
        n = 25
    use_taste = bool(body.get("use_taste", True))
    if not text:
        with use_lang(_lang(request)):
            return JSONResponse({"error": t("Escribí qué querés escuchar.", "Write what you want to listen to.")}, 400)

    def work(uid):
        import mood_playlist
        with user_workspace(store, uid):
            _, _, url = mood_playlist.build(text, n, use_taste=use_taste, sp=get_spotify(headless=True))
        if not url:
            raise RuntimeError(t("No encontré temas para esa playlist.", "I couldn't find tracks for that playlist."))
        return {"label": t("Abrir en Spotify", "Open in Spotify"), "url": url}
    return _start(request, "playlist", work)


@app.get("/api/tasks/{task_id}")
def api_task(request: Request, task_id: str):
    task = TASKS.get(task_id)
    if not task or task["uid"] != _uid(request):
        return JSONResponse({"error": "Not found"}, 404)
    return {"status": task["status"], "log": "".join(task["log"])[-6000:], "result": task["result"],
            "error": task["error"], "login": task["login"]}


@app.post("/api/settings")
async def api_settings(request: Request):
    uid, err = _api_guard(request)
    if err:
        return err
    body = await _json_body(request)
    email = str(body.get("email", "")).strip()[:200]
    weekly = bool(body.get("weekly_email"))
    profile = load_profile(store, uid)
    if weekly and not EMAIL.match(email):
        with use_lang(_lang(request, profile)):
            return JSONResponse({"error": t("Poné un mail válido para recibir el Wrapped.",
                                            "Enter a valid email to get the Wrapped.")}, 400)
    profile.update(email=email or None, weekly_email=weekly)
    save_profile(store, uid, profile)
    return {"ok": True}


@app.post("/api/lang")
async def api_lang(request: Request):
    """Language toggle. Works signed out too (kept in the session) and is saved to the profile when signed in."""
    if request.headers.get("x-requested-with") != "fetch":
        return JSONResponse({"error": "Invalid request."}, 400)
    body = await _json_body(request)
    value = norm(body.get("lang"))
    request.session["lang"] = value
    uid = _uid(request)
    if uid:
        profile = load_profile(store, uid)
        profile["lang"] = value
        save_profile(store, uid, profile)
    return {"ok": True, "lang": value}
