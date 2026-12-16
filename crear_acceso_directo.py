"""Crea el acceso directo "Spotify + Claude" en el Escritorio y en el menú Inicio (Windows).

Correrlo una sola vez, con el entorno virtual activado:
    python crear_acceso_directo.py
"""
import os
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
PYTHONW = Path(sys.executable).with_name("pythonw.exe")  # pythonw = sin ventana negra
APP = BASE / "app.pyw"
ICON = BASE / "app.ico"

PS = r"""
$shell = New-Object -ComObject WScript.Shell
foreach ($folder in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
    $lnk = $shell.CreateShortcut((Join-Path $folder 'Spotify + Claude.lnk'))
    $lnk.TargetPath = $env:SC_TARGET
    $lnk.Arguments = '"' + $env:SC_APP + '"'
    $lnk.WorkingDirectory = $env:SC_DIR
    if (Test-Path $env:SC_ICON) { $lnk.IconLocation = $env:SC_ICON }
    $lnk.Description = 'Wrapped y playlists con Claude'
    $lnk.Save()
    Write-Output ('Creado: ' + (Join-Path $folder 'Spotify + Claude.lnk'))
}
"""

if __name__ == "__main__":
    if os.name != "nt":
        sys.exit("Este script es para Windows. En Mac/Linux abrí la app con: python app.pyw")
    if ".venv" not in str(PYTHONW):
        sys.exit("Activá primero el entorno virtual (.venv\\Scripts\\activate) y volvé a correrlo.")
    if not PYTHONW.exists():
        sys.exit(f"No encontré {PYTHONW}")
    env = {**os.environ, "SC_TARGET": str(PYTHONW), "SC_APP": str(APP), "SC_DIR": str(BASE), "SC_ICON": str(ICON)}
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", PS],
                       env=env, capture_output=True, text=True)
    print(r.stdout or r.stderr)
    if r.returncode == 0:
        print("Listo: abrí «Spotify + Claude» desde el Escritorio o buscalo en el menú Inicio "
              "(clic derecho → Anclar a la barra de tareas).")
