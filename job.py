"""Entry point for the scheduled tasks (Azure Container Apps Jobs).

    python job.py history   -> stores your latest plays (every few hours, no Claude)
    python job.py wrapped   -> builds the Wrapped, converts it to PDF and emails it (weekly)

In Azure, the state files (Spotify token, history, usage) live in a Blob Storage container:
they are downloaded at the start and uploaded at the end.
It also runs locally: `python job.py wrapped` (without Blob Storage it uses the local folder).
"""
import os
import sys
import traceback
from datetime import datetime, timedelta, timezone

from common import DATA_DIR, LEGACY_FILES, SpotifyAuthNeeded, get_spotify, migrate_legacy_files

STATE_FILES = [".spotify_cache", ".state.json", "history.json", "usage.csv", ".reauth_notice"]
CONTAINER = os.getenv("BLOB_CONTAINER", "data")
LEGACY_CONTAINER = "datos"  # name used by older deployments
REPORT_LINK_DAYS = 30  # how long the link to the interactive report stays valid
TASK_ALIASES = {"history": "history", "historial": "history", "wrapped": "wrapped"}  # "historial" = old name
# Email text stays in Spanish: it's what the user reads


def reauth_help(container: str) -> str:
    return (
        "Spotify hace vencer los permisos cada 6 meses y hay que volver a autorizar la app.\n\n"
        "1. En tu compu, en la carpeta del proyecto y con el .venv activado:\n"
        "   python common.py --file token_azure.json\n"
        f"2. Subí ese archivo al contenedor «{container}» de tu Storage Account en Azure con el nombre .spotify_cache\n"
        f"   (en el portal: Storage account → Contenedores → {container} → Cargar, y reemplazá el anterior).\n"
    )


# ---------- Blob Storage ----------

def _container():
    conn = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
    if not conn:
        return None
    from azure.storage.blob import BlobServiceClient
    service = BlobServiceClient.from_connection_string(conn)
    c = service.get_container_client(CONTAINER)
    if not c.exists():
        legacy = service.get_container_client(LEGACY_CONTAINER)
        if "BLOB_CONTAINER" not in os.environ and legacy.exists():
            return legacy
        c.create_container()
    return c


def pull_state(c):
    from azure.core.exceptions import ResourceNotFoundError
    for name in STATE_FILES + list(LEGACY_FILES):
        try:
            (DATA_DIR / name).write_bytes(c.download_blob(name).readall())
        except ResourceNotFoundError:
            pass
    migrate_legacy_files()  # older deployments stored the files under Spanish names


def push_state(c):
    for name in STATE_FILES:
        f = DATA_DIR / name
        if f.exists():
            c.upload_blob(name, f.read_bytes(), overwrite=True)


def publish_report(c, path) -> str | None:
    """Uploads the HTML report to Blob Storage (reports/ folder, kept as an archive) and returns a
    read-only link that expires in REPORT_LINK_DAYS days. The container stays private."""
    from azure.storage.blob import BlobSasPermissions, ContentSettings, generate_blob_sas
    name = f"reports/{path.name}"
    c.upload_blob(name, path.read_bytes(), overwrite=True,
                  content_settings=ContentSettings(content_type="text/html; charset=utf-8"))
    sas = generate_blob_sas(
        account_name=c.account_name, container_name=c.container_name, blob_name=name,
        account_key=c.credential.account_key, permission=BlobSasPermissions(read=True),
        expiry=datetime.now(timezone.utc) + timedelta(days=REPORT_LINK_DAYS))
    return f"{c.url}/{name}?{sas}"


# ---------- Tasks ----------

def notify_reauth(reason: str, container: str = CONTAINER):
    """Emails the re-authorization instructions at most once a day."""
    flag = DATA_DIR / ".reauth_notice"
    if flag.exists():
        try:
            if datetime.now() - datetime.fromisoformat(flag.read_text().strip()) < timedelta(hours=24):
                print("Re-auth notice already sent in the last 24 h.")
                return
        except ValueError:
            pass
    from mailer import send_mail
    send_mail("Spotify + Claude: hay que volver a autorizar Spotify", f"{reason}\n\n{reauth_help(container)}")
    flag.write_text(datetime.now().isoformat())


def run_history(c=None):
    import wrapped
    wrapped.save_history(get_spotify(headless=True))


def run_wrapped(c=None):
    import wrapped
    from mailer import send_mail, wrapped_mail
    from pdf import html_to_pdf

    info = wrapped.generate(use_claude=True, playlist=True, sp=get_spotify(headless=True))
    pdf = html_to_pdf(info["path"])
    if c:
        try:
            info["report_url"] = publish_report(c, info["path"])
        except Exception:
            traceback.print_exc()  # the email still goes out with the PDF
    subject, text, body = wrapped_mail(info)
    send_mail(subject, text, body, [pdf])


def main(task: str) -> int:
    task = TASK_ALIASES[task]
    c = _container()
    if c:
        pull_state(c)
    code = 0
    try:
        {"history": run_history, "wrapped": run_wrapped}[task](c)
        (DATA_DIR / ".reauth_notice").unlink(missing_ok=True)  # token works again: allow future notices
    except SpotifyAuthNeeded as ex:
        print(f"Spotify needs to be re-authorized: {ex}")
        notify_reauth(str(ex), c.container_name if c else CONTAINER)
        code = 2
    except Exception:
        err = traceback.format_exc()
        print(err)
        if task == "wrapped":  # history retries on its own in a few hours; the Wrapped sends an alert
            try:
                from mailer import send_mail
                send_mail("Spotify + Claude: falló el Wrapped de esta semana", err)
            except Exception:
                traceback.print_exc()
        code = 1
    finally:
        if c:
            push_state(c)
    return code


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in TASK_ALIASES:
        sys.exit("Usage: python job.py history|wrapped")
    sys.exit(main(sys.argv[1]))
