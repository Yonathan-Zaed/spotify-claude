"""Entry point for the container: scheduled jobs and the web app.

    python job.py history   -> stores every user's latest plays (every few hours, no Claude)
    python job.py wrapped   -> weekly Wrapped for every user who opted in: HTML + PDF by email
    python job.py web       -> starts the web app (webapp.py) on port 8000

Data lives per user in storage.py (Azure Blob Storage in the cloud, a local folder otherwise).
"""
import os
import sys
import traceback
from datetime import datetime, timedelta

from common import SpotifyAuthNeeded, get_spotify, paths, paths_at
from i18n import t, use_lang
from storage import get_store, load_profile, migrate_owner, update_profile, user_workspace

REPORT_LINK_DAYS = 30  # validity of the private report link when the web app isn't configured
TASK_ALIASES = {"history": "history", "historial": "history", "wrapped": "wrapped", "usage": "usage", "web": "web"}
WEB_BASE_URL = os.getenv("WEB_BASE_URL", "").rstrip("/")


def user_id_from_token(folder) -> str:
    with paths_at(folder):
        return get_spotify(headless=True).current_user()["id"]


def report_url(store, uid: str, name: str) -> str | None:
    if WEB_BASE_URL:
        return f"{WEB_BASE_URL}/reports/{name}"
    return store.report_link(uid, f"reports/{name}", REPORT_LINK_DAYS)


def notify_reauth(profile: dict, reason: str):
    """Emails the user (at most once a day) that Spotify needs them to log in again."""
    if not profile.get("email"):
        return
    flag = paths().root / ".reauth_notice"
    if flag.exists():
        try:
            if datetime.now() - datetime.fromisoformat(flag.read_text().strip()) < timedelta(hours=24):
                return
        except ValueError:
            pass
    from mailer import send_mail
    with use_lang(profile.get("lang")):
        how = (t(f"Entrá a {WEB_BASE_URL} y volvé a iniciar sesión con Spotify.",
                 f"Go to {WEB_BASE_URL} and sign in with Spotify again.") if WEB_BASE_URL else
               "En tu compu, con el .venv activado, corré: python common.py --file token_azure.json "
               "y subí ese archivo al Storage como .spotify_cache.")
        send_mail(t("Spotify + Claude: hay que volver a autorizar Spotify", "Spotify + Claude: please authorize Spotify again"),
                  t("Spotify hace vencer los permisos cada 6 meses.", "Spotify expires the permissions every 6 months.")
                  + f"\n\n{reason}\n\n{how}", to=profile["email"])
    flag.write_text(datetime.now().isoformat())


# ---------- Tasks ----------

def run_history(store) -> int:
    import wrapped
    errors = 0
    for uid in store.list_users():
        with user_workspace(store, uid):
            try:
                wrapped.save_history(get_spotify(headless=True))
                paths().root.joinpath(".reauth_notice").unlink(missing_ok=True)
                update_profile(needs_login=False)
            except SpotifyAuthNeeded as ex:
                print(f"[{uid}] Spotify needs a new login: {ex}")
                notify_reauth(update_profile(needs_login=True), str(ex))
            except Exception:
                errors += 1
                print(f"[{uid}] history failed:\n{traceback.format_exc()}")
    return errors


def run_usage_report(store, force: bool = False) -> int:
    """Monthly email to the owner with Claude usage per user. Runs inside the 3-hourly history job:
    from the 1st of each month it sends last month's summary once. `python job.py usage` sends it again."""
    import usage
    from mailer import send_mail, usage_mail
    month = usage.report_due(store) or (usage.previous_month(usage.current_month()) if force else None)
    if not month:
        return 0
    users = usage.collect(store)
    summary = usage.summary(users, month)
    if summary["total"]["calls"] == 0 and not force:
        usage.mark_sent(store, month)   # nothing to report that month
        return 0
    owner = next((u for u in users if u["owner"]), None)
    owner_lang = load_profile(store, owner["uid"]).get("lang") if owner else None
    with use_lang(owner_lang):
        subject, text, body = usage_mail(summary, f"{WEB_BASE_URL}/usage?month={month}" if WEB_BASE_URL else "")
    send_mail(subject, text, body)   # goes to the owner (MAIL_TO)
    usage.mark_sent(store, month)
    return 0


def run_wrapped(store) -> int:
    import wrapped
    from mailer import send_mail, wrapped_mail
    from pdf import html_to_pdf

    errors = 0
    for uid in store.list_users():
        profile = load_profile(store, uid)
        if not (profile.get("weekly_email") and profile.get("email")):
            continue
        with user_workspace(store, uid), use_lang(profile.get("lang")):
            try:
                info = wrapped.generate(use_claude=True, playlist=True, sp=get_spotify(headless=True))
                name = info["path"].name
                store.write(uid, f"reports/{name}", info["path"].read_bytes(), "text/html; charset=utf-8")
                info["report_url"] = report_url(store, uid, name)
                pdf = html_to_pdf(info["path"])
                subject, text, body = wrapped_mail(info)
                send_mail(subject, text, body, [pdf], to=profile["email"])
            except SpotifyAuthNeeded as ex:
                notify_reauth(update_profile(needs_login=True), str(ex))
            except Exception:
                errors += 1
                err = traceback.format_exc()
                print(f"[{uid}] wrapped failed:\n{err}")
                try:  # the app owner gets the technical details
                    from mailer import send_mail
                    send_mail(f"Spotify + Claude: falló el Wrapped de {uid}", err)
                except Exception:
                    traceback.print_exc()
    return errors


def main(task: str) -> int:
    task = TASK_ALIASES[task]
    if task == "web":
        import uvicorn
        uvicorn.run("webapp:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")), proxy_headers=True,
                    forwarded_allow_ips="*")
        return 0
    store = get_store()
    try:
        migrate_owner(store, user_id_from_token)
    except Exception:
        traceback.print_exc()
    if task == "usage":
        return run_usage_report(store, force=True)
    errors = {"history": run_history, "wrapped": run_wrapped}[task](store)
    if task == "history":
        try:
            run_usage_report(store)
        except Exception:
            errors += 1
            print(f"Monthly usage email failed:\n{traceback.format_exc()}")
    return 1 if errors else 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in TASK_ALIASES:
        sys.exit("Usage: python job.py history|wrapped|usage|web")
    sys.exit(main(sys.argv[1]))
