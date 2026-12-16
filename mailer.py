"""Sends email from your Gmail account (using an app password). Email content is in Spanish."""
import html
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path


def send_mail(subject: str, text: str, html_body: str | None = None, attachments: list[Path] = ()):
    sender = os.environ["MAIL_FROM"]
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"Spotify + Claude <{sender}>"
    msg["To"] = os.getenv("MAIL_TO", sender)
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
    title = ai.get("title") or "Tu Wrapped de la semana"
    summary = ai.get("summary") or ""
    subject = f"Tu Wrapped: {title}"
    lines = [title, "", summary, "",
             f"Artista del mes: {info.get('artist') or '—'}",
             f"Tema del mes: {info.get('track') or '—'}"]
    if info.get("playlist_url"):
        lines.append(f"Descubrimientos de Claude: {info['playlist_url']}")
    lines += ["", "El reporte completo va adjunto en PDF."]

    boton = (f"<p style='margin:24px 0'><a href='{e(info['playlist_url'])}' style='background:#9887ef;color:#17122b;"
             f"padding:12px 20px;border-radius:999px;text-decoration:none;font-weight:700'>"
             f"Escuchar los descubrimientos</a></p>") if info.get("playlist_url") else ""
    body = f"""<div style="background:#17122b;padding:28px 0;font-family:Segoe UI,Helvetica,Arial,sans-serif">
<div style="max-width:560px;margin:auto;background:#221c3a;border-radius:20px;padding:28px;color:#f4f0ff">
<p style="color:#a79fc9;margin:0 0 6px">Tu Wrapped de la semana</p>
<h1 style="margin:0 0 12px;font-size:26px;line-height:1.15">{e(title)}</h1>
<p style="color:#d9d2f2;font-size:16px;line-height:1.5;margin:0 0 20px">{e(summary)}</p>
<table style="width:100%;border-collapse:collapse;color:#f4f0ff;font-size:15px">
<tr><td style="color:#a79fc9;padding:6px 0">Artista del mes</td><td style="text-align:right;font-weight:700">{e(info.get('artist') or '—')}</td></tr>
<tr><td style="color:#a79fc9;padding:6px 0">Tema del mes</td><td style="text-align:right;font-weight:700">{e(info.get('track') or '—')}</td></tr>
</table>
{boton}
<p style="color:#a79fc9;font-size:14px;margin:0">El reporte completo, con todos los gráficos, va adjunto en PDF.</p>
</div></div>"""
    return subject, "\n".join(lines), body
