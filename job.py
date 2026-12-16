"""Punto de entrada para las tareas automáticas (Azure Container Apps Jobs).

    python job.py historial   -> guarda tus últimas reproducciones (cada pocas horas, sin Claude)
    python job.py wrapped     -> genera el Wrapped, lo pasa a PDF y te lo manda por mail (semanal)

En Azure, los archivos de estado (token de Spotify, historial, consumo) se guardan en un
contenedor de Blob Storage: se bajan al empezar y se suben al terminar.
También se puede probar en tu compu: `python job.py wrapped` (sin Blob Storage, usa la carpeta local).
"""
import os
import sys
import traceback
from datetime import datetime, timedelta

from common import DATA_DIR, SpotifyAuthNeeded, get_spotify

STATE_FILES = [".spotify_cache", ".estado.json", "historial.json", "uso.csv", ".aviso_token"]
CONTAINER = os.getenv("BLOB_CONTAINER", "datos")
REAUTH_HELP = (
    "Spotify hace vencer los permisos cada 6 meses y hay que volver a autorizar la app.\n\n"
    "1. En tu compu, en la carpeta del proyecto y con el .venv activado:\n"
    "   python common.py --archivo token_azure.json\n"
    "2. Subí ese archivo al contenedor «datos» de tu Storage Account en Azure con el nombre .spotify_cache\n"
    "   (en el portal: Storage account → Contenedores → datos → Cargar, y reemplazá el anterior).\n"
)


# ---------- Blob Storage ----------

def _container():
    conn = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
    if not conn:
        return None
    from azure.storage.blob import BlobServiceClient
    c = BlobServiceClient.from_connection_string(conn).get_container_client(CONTAINER)
    if not c.exists():
        c.create_container()
    return c


def pull_state(c):
    from azure.core.exceptions import ResourceNotFoundError
    for name in STATE_FILES:
        try:
            (DATA_DIR / name).write_bytes(c.download_blob(name).readall())
        except ResourceNotFoundError:
            pass


def push_state(c):
    for name in STATE_FILES:
        f = DATA_DIR / name
        if f.exists():
            c.upload_blob(name, f.read_bytes(), overwrite=True)


# ---------- Tareas ----------

def notify_reauth(reason: str):
    """Manda el aviso de reautorización como mucho una vez por día."""
    flag = DATA_DIR / ".aviso_token"
    if flag.exists():
        try:
            if datetime.now() - datetime.fromisoformat(flag.read_text().strip()) < timedelta(hours=24):
                print("Aviso de token ya enviado en las últimas 24 h.")
                return
        except ValueError:
            pass
    from mailer import send_mail
    send_mail("Spotify + Claude: hay que volver a autorizar Spotify", f"{reason}\n\n{REAUTH_HELP}")
    flag.write_text(datetime.now().isoformat())


def run_historial():
    import wrapped
    wrapped.save_history(get_spotify(headless=True))


def run_wrapped():
    import wrapped
    from mailer import send_mail, wrapped_mail
    from pdf import html_to_pdf

    info = wrapped.generate(use_claude=True, playlist=True, sp=get_spotify(headless=True))
    pdf = html_to_pdf(info["path"])
    subject, text, body = wrapped_mail(info)
    send_mail(subject, text, body, [pdf])


def main(task: str) -> int:
    c = _container()
    if c:
        pull_state(c)
    code = 0
    try:
        {"historial": run_historial, "wrapped": run_wrapped}[task]()
        (DATA_DIR / ".aviso_token").unlink(missing_ok=True)  # el token anda: se puede volver a avisar
    except SpotifyAuthNeeded as ex:
        print(f"Falta autorizar Spotify: {ex}")
        notify_reauth(str(ex))
        code = 2
    except Exception:
        err = traceback.format_exc()
        print(err)
        if task == "wrapped":  # el historial reintenta solo en unas horas; el Wrapped avisa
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
    if len(sys.argv) != 2 or sys.argv[1] not in ("historial", "wrapped"):
        sys.exit("Uso: python job.py historial|wrapped")
    sys.exit(main(sys.argv[1]))
