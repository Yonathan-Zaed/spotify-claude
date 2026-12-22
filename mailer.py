"""Sends email from your Gmail account (using an app password). Email content is in Spanish."""
import html
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path

from i18n import t


def send_mail(subject: str, text: str, html_body: str | None = None, attachments: list[Path] = (),
              to: str | None = None):
    """Sends an email. Without `to` it goes to the app owner (MAIL_TO, or MAIL_FROM)."""
    sender = os.environ["MAIL_FROM"]
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"Spotify + Claude <{sender}>"
    msg["To"] = to or os.getenv("MAIL_TO", sender)
    msg.set_content(text)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    for path in attachments:
        msg.add_attachment(Path(path).read_bytes(), maintype="application", subtype="pdf",
                           filename=Path(path).name)
    host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    port = int(os.getenv("SMTP_PORT", "465"))
    with smtplib.SMTP_SSL(host, port, timeout=30) as s:
        s.login(sender, os.environ["MAIL_APP_PASSWORD"])
        s.send_message(msg)
    print(f"Mail enviado a {msg['To']}: {subject}")


def wrapped_mail(info: dict) -> tuple[str, str, str]:
    """Builds subject, plain text and HTML of the weekly email from the Wrapped summary."""
    e = html.escape
    ai = info.get("ai") or {}
    title = ai.get("title") or t("Tu Wrapped de la semana", "Your weekly Wrapped")
    summary = ai.get("summary") or ""
    subject = f"{t('Tu Wrapped', 'Your Wrapped')}: {title}"
    artist_lbl, track_lbl = t("Artista del mes", "Artist of the month"), t("Tema del mes", "Track of the month")
    pdf_note = t("El reporte completo también va adjunto en PDF.", "The full report is also attached as a PDF.")
    lines = [title, "", summary, "",
             f"{artist_lbl}: {info.get('artist') or '—'}",
             f"{track_lbl}: {info.get('track') or '—'}"]
    if info.get("report_url"):
        lines.append(f"{t('Versión interactiva', 'Interactive version')}: {info['report_url']}")
    if info.get("playlist_url"):
        lines.append(f"{t('Descubrimientos de Claude', 'Claude’s discoveries')}: {info['playlist_url']}")
    lines += ["", pdf_note]

    def button(url, label, primary):
        colors = "background:#5cc6f2;background-image:linear-gradient(135deg,#4d8cf4,#5fd8f5);color:#101e2d" if primary else "background:#233953;color:#f0f7ff"
        return (f"<a href='{e(url)}' style='{colors};display:inline-block;margin:0 8px 10px 0;padding:12px 20px;"
                f"border-radius:999px;text-decoration:none;font-weight:700'>{label}</a>")

    buttons = ""
    if info.get("report_url"):
        buttons += button(info["report_url"], t("Ver versión interactiva", "See interactive version"), True)
    if info.get("playlist_url"):
        buttons += button(info["playlist_url"], t("Escuchar los descubrimientos", "Listen to the discoveries"),
                          not info.get("report_url"))
    buttons = f"<p style='margin:24px 0 14px'>{buttons}</p>" if buttons else ""
    body = f"""<div style="background:#101e2d;padding:28px 0;font-family:Segoe UI,Helvetica,Arial,sans-serif">
<div style="max-width:560px;margin:auto;background:#1a2a3c;border-radius:20px;padding:28px;color:#f0f7ff">
<p style="color:#9cb2cc;margin:0 0 6px">{t("Tu Wrapped de la semana", "Your weekly Wrapped")}</p>
<h1 style="margin:0 0 12px;font-size:26px;line-height:1.15">{e(title)}</h1>
<p style="color:#d0e1f4;font-size:16px;line-height:1.5;margin:0 0 20px">{e(summary)}</p>
<table style="width:100%;border-collapse:collapse;color:#f0f7ff;font-size:15px">
<tr><td style="color:#9cb2cc;padding:6px 0">{artist_lbl}</td><td style="text-align:right;font-weight:700">{e(info.get('artist') or '—')}</td></tr>
<tr><td style="color:#9cb2cc;padding:6px 0">{track_lbl}</td><td style="text-align:right;font-weight:700">{e(info.get('track') or '—')}</td></tr>
</table>
{buttons}
<p style="color:#9cb2cc;font-size:14px;margin:0">{pdf_note}</p>
</div></div>"""
    return subject, "\n".join(lines), body
