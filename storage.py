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
              "recommendations.json"]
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

@contextmanager
def user_workspace(store, uid: str):
    """Downloads the user's files to a temp folder, points paths() there, uploads them back."""
    tmp = Path(tempfile.mkdtemp(prefix="user_"))
    try:
        for name in USER_FILES:
            data = store.read(uid, name)
            if data is not None:
                (tmp / name).write_bytes(data)
        with paths_at(tmp) as p:
            yield p
        for name in USER_FILES:
            f = tmp / name
            if f.exists():
                store.write(uid, name, f.read_bytes())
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
