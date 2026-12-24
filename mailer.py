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


def usage_mail(s: dict, page_url: str = "") -> tuple[str, str, str]:
    """Builds subject, plain text and HTML of the owner's monthly Claude usage email."""
    from usage import change_text, fmt_tokens, month_label
    e = html.escape
    tot, month = s["total"], month_label(s["month"])
    change = change_text(tot["usd"], s["prev_usd"])
    subject = t(f"Spotify + Claude: consumo de {month} (US$ {tot['usd']:.2f})",
                f"Spotify + Claude: {month} usage (US$ {tot['usd']:.2f})")
    cols = (t("Usuario", "User"), "Wrapped", t("Playlists", "Playlists"), "Tokens", t("Gasto", "Spend"))
    users = [u for u in s["users"] if u["calls"]]
    idle = [u["name"] for u in s["users"] if not u["calls"]]

    lines = [t(f"Consumo de Claude en {month}", f"Claude usage in {month}"), "",
             f"Total: US$ {tot['usd']:.2f}" + (f" ({change})" if change else ""),
             f"Tokens: {fmt_tokens(tot['tin'])} {t('de entrada', 'in')} + {fmt_tokens(tot['tout'])} {t('de salida', 'out')}",
             t(f"Usos: {tot['wrapped']} Wrapped y {tot['playlist']} playlists", f"Uses: {tot['wrapped']} Wrapped and {tot['playlist']} playlists").replace(" 1 playlists", " 1 playlist"), ""]
    pl = lambda n: f"{n} playlist" + ("" if n == 1 else "s")
    lines += [f"- {u['name']}: US$ {u['usd']:.2f} · {u['wrapped']} Wrapped · {pl(u['playlist'])} · "
              f"{fmt_tokens(u['tin'] + u['tout'])} tokens" for u in users]
    if idle:
        lines += ["", t("Sin uso: ", "No usage: ") + ", ".join(idle)]
    if page_url:
        lines += ["", t(f"Resumen actualizado: {page_url}", f"Up-to-date summary: {page_url}")]

    td = "padding:9px 6px;border-bottom:1px solid #2e4967"
    head = "".join(f"<th style='{td};color:#9cb2cc;font-weight:600;text-align:{'left' if i == 0 else 'right'}'>{c}</th>"
                   for i, c in enumerate(cols))
    rows = "".join(
        f"<tr><td style='{td};font-weight:600'>{e(u['name'])}</td><td style='{td};text-align:right'>{u['wrapped']}</td>"
        f"<td style='{td};text-align:right'>{u['playlist']}</td><td style='{td};text-align:right'>{fmt_tokens(u['tin'] + u['tout'])}</td>"
        f"<td style='{td};text-align:right;font-weight:700'>US$ {u['usd']:.2f}</td></tr>" for u in users)
    idle_html = (f"<p style='color:#9cb2cc;font-size:14px;margin:12px 0 0'>{t('Sin uso este mes', 'No usage this month')}: "
                 f"{e(', '.join(idle))}</p>") if idle else ""
    button = (f"<p style='margin:24px 0 0'><a href='{e(page_url)}' style='background:#5cc6f2;background-image:linear-gradient(135deg,#4d8cf4,#5fd8f5);"
              f"color:#101e2d;display:inline-block;padding:12px 20px;border-radius:999px;text-decoration:none;font-weight:700'>"
              f"{t('Ver el resumen actualizado', 'See the up-to-date summary')}</a></p>") if page_url else ""
    body = f"""<div style="background:#101e2d;padding:28px 0;font-family:Segoe UI,Helvetica,Arial,sans-serif">
<div style="max-width:560px;margin:auto;background:#1a2a3c;border-radius:20px;padding:28px;color:#f0f7ff">
<p style="color:#9cb2cc;margin:0 0 6px">{t('Consumo de Claude', 'Claude usage')}, {e(month)}</p>
<h1 style="margin:0;font-size:40px;line-height:1.1">US$ {tot['usd']:.2f}</h1>
<p style="color:#9cb2cc;margin:6px 0 20px">{e(change) if change else '&nbsp;'}</p>
<table style="width:100%;border-collapse:collapse;font-size:15px;color:#f0f7ff;margin-bottom:6px">
<tr><td style="color:#9cb2cc;padding:5px 0">Tokens</td><td style="text-align:right;font-weight:700">{fmt_tokens(tot['tin'])} {t('entrada', 'in')} + {fmt_tokens(tot['tout'])} {t('salida', 'out')}</td></tr>
<tr><td style="color:#9cb2cc;padding:5px 0">{t('Usos', 'Uses')}</td><td style="text-align:right;font-weight:700">{tot['wrapped']} Wrapped · {pl(tot['playlist'])}</td></tr>
</table>
<h2 style="font-size:18px;margin:22px 0 4px">{t('Por usuario', 'By user')}</h2>
<table style="width:100%;border-collapse:collapse;font-size:14px;color:#f0f7ff"><tr>{head}</tr>{rows}</table>
{idle_html}{button}
<p style="color:#9cb2cc;font-size:13px;margin:22px 0 0">{t('Montos estimados con el precio por token de cada modelo.', 'Amounts estimated from each model’s price per token.')}</p>
</div></div>"""
    return subject, "\n".join(lines), body
