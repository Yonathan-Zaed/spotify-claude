"""Claude usage (tokens and estimated spend) per user, for the app owner.

Reads every user's usage.csv (one row per Claude call: date, task, model, input/output tokens, USD)
and builds monthly summaries for the owner's web page (/usage) and the monthly email.
"""
from collections import defaultdict
from datetime import date, datetime
from zoneinfo import ZoneInfo

from i18n import t
from storage import load_profile

TZ = ZoneInfo("America/Argentina/Buenos_Aires")


def _rows(store, uid: str) -> list:
    """Parsed usage rows of one user: (month 'YYYY-MM', task, input tokens, output tokens, usd)."""
    raw = (store.read(uid, "usage.csv") or b"").decode("utf-8", "replace")
    out = []
    for line in raw.splitlines()[1:]:
        parts = line.split(",")
        if len(parts) < 6:
            continue
        try:
            out.append((parts[0][:7], parts[1], int(parts[3]), int(parts[4]), float(parts[5])))
        except ValueError:
            continue
    return out


def collect(store) -> list:
    """Every user with their name and usage rows."""
    users = []
    for uid in store.list_users():
        profile = load_profile(store, uid)
        users.append({"uid": uid, "name": profile.get("display_name") or uid, "owner": bool(profile.get("owner")),
                      "rows": _rows(store, uid)})
    return users


def current_month() -> str:
    return f"{datetime.now(TZ):%Y-%m}"


def previous_month(month: str) -> str:
    y, m = map(int, month.split("-"))
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def month_label(month: str) -> str:
    names = t("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
              "January February March April May June July August September October November December").split()
    y, m = map(int, month.split("-"))
    return f"{names[m - 1]} {y}"


def summary(users: list, month: str) -> dict:
    """Per-user totals for one month (sorted by spend), the month's total and the previous month's."""
    per_user = []
    for u in users:
        rows = [r for r in u["rows"] if r[0] == month]
        tasks = defaultdict(int)
        for r in rows:
            tasks[r[1]] += 1
        per_user.append({"name": u["name"], "uid": u["uid"], "owner": u["owner"], "calls": len(rows),
                         "wrapped": tasks["wrapped"], "playlist": tasks["playlist"],
                         "tin": sum(r[2] for r in rows), "tout": sum(r[3] for r in rows),
                         "usd": sum(r[4] for r in rows)})
    per_user.sort(key=lambda x: (-x["usd"], x["name"].lower()))
    keys = ("calls", "wrapped", "playlist", "tin", "tout", "usd")
    total = {k: sum(u[k] for u in per_user) for k in keys}
    prev = previous_month(month)
    prev_usd = sum(r[4] for u in users for r in u["rows"] if r[0] == prev)
    return {"month": month, "users": per_user, "total": total, "prev_usd": prev_usd}


def months_with_data(users: list) -> list:
    """Months that have any usage, newest first (always includes the current month)."""
    months = {r[0] for u in users for r in u["rows"]} | {current_month()}
    return sorted(months, reverse=True)


def monthly_totals(users: list, last: int = 6) -> list:
    """(month, usd) for the last `last` months up to the current one, oldest first."""
    months, m = [], current_month()
    for _ in range(last):
        months.append(m)
        m = previous_month(m)
    spend = defaultdict(float)
    for u in users:
        for r in u["rows"]:
            spend[r[0]] += r[4]
    return [(m, spend[m]) for m in reversed(months)]


def fmt_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} M"
    if n >= 1_000:
        return f"{n / 1_000:.1f} k"
    return str(n)


def change_text(now: float, before: float) -> str:
    """'+23% vs. last month', or '' when there is nothing to compare."""
    if before <= 0:
        return ""
    pct = round(100 * (now - before) / before)
    sign = "+" if pct > 0 else ""
    return t(f"{sign}{pct}% vs. el mes anterior", f"{sign}{pct}% vs. the previous month")


def report_due(store, today: date | None = None) -> str | None:
    """The month to report on, when the monthly email is due and was not sent yet (from the 1st on)."""
    today = today or datetime.now(TZ).date()
    month = previous_month(f"{today:%Y-%m}")
    return None if store.read(None, f"usage_reports/{month}.sent") else month


def mark_sent(store, month: str):
    store.write(None, f"usage_reports/{month}.sent", f"{datetime.now(TZ):%Y-%m-%d %H:%M}".encode())


def import_local(path: str) -> None:
    """One-time: adds the Claude calls recorded on this computer (local usage.csv) to the owner's
    usage in the cloud. Safe to run twice: rows already there are skipped."""
    from pathlib import Path
    from storage import get_store, merge_usage
    data = Path(path).read_bytes()
    rows = [r for r in data.decode("utf-8", "replace").splitlines()[1:] if r.strip()]
    usd = sum(float(r.split(",")[-1]) for r in rows)
    print(f"{path}: {len(rows)} llamadas, US$ {usd:.2f}")
    store = get_store()
    owner = next((u for u in store.list_users() if load_profile(store, u).get("owner")), None)
    if not owner:
        raise SystemExit("No encontré al dueño de la app en el Storage.")
    added = merge_usage(store, owner, data)
    print(f"Listo: {added} llamadas nuevas sumadas a tu consumo en la nube ({len(rows) - added} ya estaban).")


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "--import":
        import_local(sys.argv[2])
    else:
        sys.exit("Usage: python usage.py --import usage.csv")
