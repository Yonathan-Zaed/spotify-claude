"""Per-user storage for the multi-user version (web app + cloud jobs).

Each Spotify user gets a folder `users/<spotify_id>/` with their token, history, state,
usage, profile (email settings) and `reports/`. Two backends with the same interface:

- BlobStore: Azure Blob Storage (when AZURE_STORAGE_CONNECTION_STRING is set)
- LocalStore: a local folder (DATA_DIR/users), handy for running the web app locally

Work happens in a temporary folder: `user_workspace()` downloads the user's files,
points `paths()` to them for the current thread, and uploads them back at the end.
"""
import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from common import DATA_DIR, LEGACY_FILES, migrate_legacy_files, paths, paths_at

USER_FILES = [".spotify_cache", ".state.json", "history.json", "usage.csv", "profile.json", ".reauth_notice",
              "recommendations.json", "archive.json"]
LEGACY_MARKER = "migrated_to_users.txt"


class LocalStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        (self.root / "users").mkdir(parents=True, exist_ok=True)

    def _dir(self, uid: str) -> Path:
        return self.root / "users" / uid

    def list_users(self) -> list[str]:
        return sorted(p.name for p in (self.root / "users").iterdir() if p.is_dir())

    def read(self, uid: str | None, name: str) -> bytes | None:
        f = (self._dir(uid) if uid else self.root) / name
        return f.read_bytes() if f.exists() else None

    def write(self, uid: str | None, name: str, data: bytes, content_type: str | None = None):
        f = (self._dir(uid) if uid else self.root) / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)

    def list(self, uid: str, prefix: str) -> list[str]:
        d = self._dir(uid) / prefix
        return sorted(p.name for p in d.iterdir()) if d.is_dir() else []

    def report_link(self, uid: str, name: str, days: int) -> str | None:
        return None


class BlobStore:
    LEGACY_CONTAINER = "datos"  # name used by the first single-user deployment

    def __init__(self, conn: str, container: str | None = None):
        from azure.storage.blob import BlobServiceClient
        service = BlobServiceClient.from_connection_string(conn)
        name = container or os.getenv("BLOB_CONTAINER", "data")
        c = service.get_container_client(name)
        if not c.exists():
            legacy = service.get_container_client(self.LEGACY_CONTAINER)
            if "BLOB_CONTAINER" not in os.environ and legacy.exists():
                c = legacy
            else:
                c.create_container()
        self.c = c

    @staticmethod
    def _name(uid: str | None, name: str) -> str:
        return f"users/{uid}/{name}" if uid else name

    def list_users(self) -> list[str]:
        return sorted(p.name.split("/")[1] for p in self.c.walk_blobs(name_starts_with="users/", delimiter="/"))

    def read(self, uid: str | None, name: str) -> bytes | None:
        from azure.core.exceptions import ResourceNotFoundError
        try:
            return self.c.download_blob(self._name(uid, name)).readall()
        except ResourceNotFoundError:
            return None

    def write(self, uid: str | None, name: str, data: bytes, content_type: str | None = None):
        from azure.storage.blob import ContentSettings
        settings = ContentSettings(content_type=content_type) if content_type else None
        self.c.upload_blob(self._name(uid, name), data, overwrite=True, content_settings=settings)

    def list(self, uid: str, prefix: str) -> list[str]:
        start = self._name(uid, prefix.rstrip("/") + "/")
        return sorted(b.name[len(start):] for b in self.c.list_blobs(name_starts_with=start))

    def report_link(self, uid: str, name: str, days: int) -> str | None:
        """Read-only link that expires in `days` (the container stays private)."""
        from azure.storage.blob import BlobSasPermissions, generate_blob_sas
        blob = self._name(uid, name)
        sas = generate_blob_sas(
            account_name=self.c.account_name, container_name=self.c.container_name, blob_name=blob,
            account_key=self.c.credential.account_key, permission=BlobSasPermissions(read=True),
            expiry=datetime.now(timezone.utc) + timedelta(days=days))
        return f"{self.c.url}/{blob}?{sas}"


def get_store():
    conn = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
    return BlobStore(conn) if conn else LocalStore(DATA_DIR)


# ---------- Working on one user ----------

def _usage_rows(data) -> list:
    return [r for r in (data or b"").decode("utf-8", "replace").splitlines()[1:] if r.strip()]


def merge_usage(store, uid: str, local: bytes, base: bytes | None = None) -> int:
    """Adds rows to the user's stored usage.csv without overwriting it. Returns rows added.

    With `base` (the file as it was downloaded), the rows appended since then are added as-is:
    two things can run for the same user at once (a web task and the 3-hourly job) and each
    uploads its own copy, so overwriting could drop billed calls. Without `base` (importing a
    file from another computer), rows the store already has are skipped."""
    stored, rows = _usage_rows(store.read(uid, "usage.csv")), _usage_rows(local)
    if base is not None:
        added = rows[len(_usage_rows(base)):]
    else:
        seen = set(stored)
        added = [r for r in rows if r not in seen and not seen.add(r)]
    if added:
        merged = sorted(stored + added, key=lambda r: r.split(",", 1)[0])   # stable: same-minute rows keep order
        header = "date,task,model,input_tokens,output_tokens,usd"
        store.write(uid, "usage.csv", ("\n".join([header] + merged) + "\n").encode())
    return len(added)


def _merge_file(name: str, base: bytes | None, local: bytes, stored: bytes | None) -> bytes:
    """What to upload for a file the task changed, given what is in the store now.

    Another process (web request, the other job) may have changed the same file meanwhile:
    profile keys changed by the task are applied on top of the stored profile, and history /
    recommendations keep the entries of both sides. Other files: the task's version wins."""
    if stored is None or stored == base:
        return local
    try:
        if name == "profile.json":
            before, mine, theirs = json.loads(base or b"{}"), json.loads(local), json.loads(stored)
            theirs.update({k: v for k, v in mine.items() if before.get(k) != v})
            return json.dumps(theirs, ensure_ascii=False, indent=2).encode()
        if name in ("history.json", "recommendations.json"):
            key = "played_at" if name == "history.json" else "uri"
            merged = {e[key]: e for e in json.loads(stored)}
            merged.update({e[key]: e for e in json.loads(local)})
            items = list(merged.values())
            if name == "history.json":
                items.sort(key=lambda e: e["played_at"])
            return json.dumps(items, ensure_ascii=False, indent=1).encode()
    except (ValueError, KeyError, TypeError):
        pass
    return local


@contextmanager
def user_workspace(store, uid: str):
    """Downloads the user's files to a temp folder, points paths() there, uploads them back.

    Only files the task changed are uploaded, merged with any change made meanwhile by
    someone else (see _merge_file). usage.csv only gets rows appended, and is saved even
    when the task fails halfway (a Claude call that was already made is billed)."""
    tmp = Path(tempfile.mkdtemp(prefix="user_"))
    try:
        base = {name: store.read(uid, name) for name in USER_FILES}
        for name, data in base.items():
            if data is not None:
                (tmp / name).write_bytes(data)
        try:
            with paths_at(tmp) as p:
                yield p
        finally:
            usage = tmp / "usage.csv"
            if usage.exists():
                merge_usage(store, uid, usage.read_bytes(), base=base["usage.csv"] or b"")
        for name in USER_FILES:
            f = tmp / name
            if name == "usage.csv" or not f.exists():
                continue
            local = f.read_bytes()
            if local == base[name]:
                continue          # unchanged: don't overwrite what others may have written
            store.write(uid, name, _merge_file(name, base[name], local, store.read(uid, name)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def load_profile(store, uid: str) -> dict:
    data = store.read(uid, "profile.json")
    return json.loads(data) if data else {}


def save_profile(store, uid: str, profile: dict):
    store.write(uid, "profile.json", json.dumps(profile, ensure_ascii=False, indent=2).encode())


def update_profile(**changes):
    """Updates profile.json of the current workspace (inside user_workspace)."""
    f = paths().profile
    profile = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    profile.update(changes)
    f.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    return profile


# ---------- Moving the single-user data to its owner ----------

def migrate_owner(store, get_user_id) -> str | None:
    """The first deployment kept one user's files at the root of the storage. This moves them to
    users/<spotify_id>/ (merging with anything already there) and marks that user as the owner.
    `get_user_id(token_dir)` returns the Spotify id for the token in that folder."""
    if store.read(None, LEGACY_MARKER) is not None or store.read(None, ".spotify_cache") is None:
        return None
    legacy = Path(tempfile.mkdtemp(prefix="legacy_"))
    try:
        for name in [".spotify_cache", ".state.json", "history.json", "usage.csv"] + list(LEGACY_FILES):
            data = store.read(None, name)
            if data is not None:
                (legacy / name).write_bytes(data)
        migrate_legacy_files(legacy)
        uid = get_user_id(legacy)
        with user_workspace(store, uid) as p:
            for name in [".spotify_cache", ".state.json", "usage.csv"]:
                src, dst = legacy / name, p.root / name
                if src.exists() and not dst.exists():
                    shutil.copy(src, dst)
            if (legacy / "history.json").exists():
                old = json.loads((legacy / "history.json").read_text(encoding="utf-8"))
                new = json.loads(p.history.read_text(encoding="utf-8")) if p.history.exists() else []
                merged = {h["played_at"]: {"played_at": h["played_at"], "track": h.get("track") or h.get("tema", "")}
                          for h in old + new}
                p.history.write_text(json.dumps(sorted(merged.values(), key=lambda h: h["played_at"]),
                                                ensure_ascii=False, indent=1), encoding="utf-8")
            email = os.getenv("MAIL_TO") or os.getenv("MAIL_FROM")
            profile = json.loads(p.profile.read_text(encoding="utf-8")) if p.profile.exists() else {}
            profile.setdefault("email", email)
            profile.setdefault("weekly_email", bool(email))
            profile["owner"] = True
            p.profile.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
        store.write(None, LEGACY_MARKER, f"{datetime.now().isoformat()} -> {uid}".encode())
        print(f"Datos del usuario original migrados a users/{uid}/")
        return uid
    finally:
        shutil.rmtree(legacy, ignore_errors=True)
