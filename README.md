# Spotify + Claude

Tres herramientas en Python sobre tu cuenta de Spotify:

| Script | Qué hace |
|---|---|
| `mood_playlist.py` | Describís un mood y Claude arma una playlist en tu cuenta, usando tu gusto como referencia |
| `wrapped.py` | Wrapped a demanda: estadísticas + análisis de Claude en un reporte HTML |
| `mcp_server.py` | Servidor MCP para manejar tu Spotify desde Claude Desktop o Claude Code |

`common.py` tiene lo compartido (login, búsqueda y creación de playlists) y `report.py` arma el HTML y los gráficos del Wrapped.

## 1. Crear la app en Spotify

1. Entrá a <https://developer.spotify.com/dashboard> (necesitás **Spotify Premium** para el modo desarrollo).
2. **Create app** → en *Redirect URIs* poné exactamente `http://127.0.0.1:8888/callback` (Spotify ya no acepta `localhost`) → marcá **Web API**.
3. Copiá el **Client ID** y el **Client Secret**.

## 2. API key de Claude

Creala en <https://console.anthropic.com> (es pago por uso; cada playlist o wrapped cuesta centavos).

## 3. Instalar

```bash
cd spotify-claude
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # y completá los valores
python common.py                 # login: abre el navegador una sola vez
```

## 4. Usar

### Con la app (sin terminal)

```bash
python crear_acceso_directo.py   # una sola vez, con el .venv activado
```

Crea **Spotify + Claude** en el Escritorio y en el menú Inicio (clic derecho → *Anclar a la barra de tareas*).
La app tiene dos botones: *Generar mi Wrapped* y *Crear una playlist*, y muestra cuánto llevás gastado en Claude
(el detalle queda en `uso.csv`).

### Desde la terminal

```bash
python mood_playlist.py "domingo a la mañana, café y algo acústico"
python mood_playlist.py "para escalar, energía alta" -n 30
python mood_playlist.py "rock nacional de los 80" --sin-gusto --dry-run

python wrapped.py                # genera y abre wrapped_AAAA-MM-DD.html
python wrapped.py --sin-claude   # solo estadísticas (gratis)
```

### Servidor MCP

**Claude Code:**
```bash
claude mcp add spotify -- /ruta/a/spotify-claude/.venv/bin/python /ruta/a/spotify-claude/mcp_server.py
```

**Claude Desktop** (Settings → Developer → Edit Config):
```json
{
  "mcpServers": {
    "spotify-personal": {
      "command": "/ruta/a/spotify-claude/.venv/bin/python",
      "args": ["/ruta/a/spotify-claude/mcp_server.py"]
    }
  }
}
```

Herramientas: `now_playing`, `top`, `recently_played`, `search_tracks`, `my_playlists`, `create_playlist`, `add_to_playlist`, `playback`.

## Wrapped automático por mail en Azure

`job.py` guarda el historial cada pocas horas y manda el Wrapped en PDF todas las semanas
(`pdf.py` lo convierte, `mailer.py` lo envía). La guía paso a paso está en **[AZURE.md](AZURE.md)**.

## Límites de la API de Spotify (2026)

- Ya no existen recomendaciones, audio features ni "related artists" para apps nuevas → por eso las recomendaciones las hace Claude.
- La búsqueda devuelve como máximo 10 resultados.
- Se quitó `popularity`; se crean playlists con `POST /me/playlists` y se agregan temas con `/playlists/{id}/items` (Spotipy 2.26 ya lo usa).
- En modo desarrollo la app es para vos y hasta 4 usuarios más (se agregan en *User Management* del dashboard).
- Los permisos vencen cada 6 meses: hay que volver a correr `python common.py`.

## Ideas para seguir

- Llevar `mood_playlist` a una **Azure Function** con HTTP trigger y guardar los secretos en **Key Vault** (buena práctica para el AZ-104).
- Programar `wrapped.py` una vez por mes y guardar los HTML para ver cómo cambia tu gusto.
