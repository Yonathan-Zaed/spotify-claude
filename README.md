# Spotify + Claude

Python tools on top of the Spotify Web API and the Claude API: AI-built mood playlists, an
on-demand "Wrapped" report with charts, a multi-user web app where friends log in with their own
Spotify account, a desktop app, an MCP server, and a weekly Wrapped emailed as PDF from Azure.
The interface (web, report and emails) is available in English and Spanish, switchable per user.

![Spotify + Claude: web app, Wrapped report, shareable summary card and AI playlist builder](docs/screenshots/banner.png)

| Component | What it does |
|---|---|
| `mood_playlist.py` | Describe a mood, activity or topic and Claude builds a playlist in your account, using your taste as a reference |
| `wrapped.py` + `report.py` | On-demand Wrapped: listening stats + Claude's analysis, rendered as an HTML report with SVG charts |
| `feedback.py` | Learns from past recommendations: never repeats them, uses the ones you saved/replayed (liked) or removed from the playlist (disliked), plus your most played tracks from your own history |
| `usage.py` | Claude usage per user for the owner: `/usage` page in the web app and a monthly email on the 1st (sent by the history job; `python job.py usage` resends last month's) |
| `app.pyw` | Desktop app (Tkinter) with one button per tool, plus a running total of Claude spend |
| `mcp_server.py` | MCP server to control your Spotify from Claude Desktop or Claude Code |
| `webapp.py` + `web_ui.py` | Multi-user web app (FastAPI): Spotify login, Wrapped, playlists, weekly-email settings; installable on the phone home screen |
| `storage.py` | Per-user storage (`users/<spotify_id>/`) on Azure Blob Storage or a local folder |
| `job.py`, `pdf.py`, `mailer.py` | Container entry point: history for every user every 3 h, weekly Wrapped as PDF by email, and the web server |
| `common.py` | Shared code: auth, Claude structured outputs, search, playlists, local state |

## Screenshots

*Demo data: a fictional listener, with generated cover art.*

### Web app

<table>
  <tr>
    <td width="33%"><img src="docs/screenshots/web-landing.png" alt="Landing page with Spotify sign-in"></td>
    <td width="33%"><img src="docs/screenshots/web-dashboard.png" alt="Dashboard: generate a Wrapped, past reports, new playlist"></td>
    <td width="33%"><img src="docs/screenshots/web-playlist.png" alt="Playlist built by Claude from a mood, with live progress"></td>
  </tr>
  <tr>
    <td align="center">Sign in with Spotify</td>
    <td align="center">Dashboard</td>
    <td align="center">AI playlist from a mood</td>
  </tr>
</table>

### Wrapped report

![Wrapped overview: artist and track of the month, Claude's take, key stats](docs/screenshots/wrapped-overview.png)

![Month-by-month artist ranking, sound profile, genres and signature track](docs/screenshots/wrapped-ranking-profile.png)

![Listening clock and plays by day of the week](docs/screenshots/wrapped-listening.png)

![Recommendations with weekly hit rate learned from feedback](docs/screenshots/wrapped-recommendations.png)

<table>
  <tr>
    <td width="33%"><img src="docs/screenshots/wrapped-mobile.png" alt="Wrapped on a phone"></td>
    <td width="33%"><img src="docs/screenshots/wrapped-share-card.png" alt="9:16 summary card to share on social media"></td>
    <td width="33%"><img src="docs/screenshots/web-usage.png" alt="Owner-only Claude usage and spend per user"></td>
  </tr>
  <tr>
    <td align="center">On the phone</td>
    <td align="center">Shareable story card</td>
    <td align="center">Claude usage per user (owner)</td>
  </tr>
</table>

### Weekly email

<img src="docs/screenshots/weekly-email.png" alt="Weekly Wrapped email with links to the interactive report and the discoveries playlist" width="560">

## Architecture (cloud)

```
GitHub ──Actions──▶ Docker image (ghcr.io)
                          │
Azure Container Apps Jobs ◀┘
  ├─ history  (every 3 h)   ─┐
  └─ wrapped  (weekly)      ─┼──▶ Blob Storage: token, history, usage
                             └──▶ Gmail SMTP ──▶ PDF report
```

Deployment guide: **[AZURE.md](AZURE.md)**.

## 1. Create the Spotify app

1. Go to <https://developer.spotify.com/dashboard> (Development Mode requires **Spotify Premium**).
2. **Create app** → under *Redirect URIs* enter exactly `http://127.0.0.1:8888/callback` (Spotify no longer accepts `localhost`) → check **Web API**.
3. Copy the **Client ID** and **Client Secret**.

## 2. Claude API key

Create one at <https://console.anthropic.com> (pay as you go; each playlist or Wrapped costs a few cents).

## 3. Install

```bash
cd spotify-claude
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then fill in the values
python common.py                 # log in to Spotify (opens the browser once)
```

## 4. Usage

### Desktop app (no terminal)

```bash
python create_shortcut.py        # once, with the .venv activated (Windows)
```

Creates a **Spotify + Claude** shortcut on the Desktop and in the Start menu. The app has two buttons
(Wrapped and playlist) and shows how much you've spent on Claude (details in `usage.csv`).

### Command line

```bash
python mood_playlist.py "domingo a la mañana, café y algo acústico"
python mood_playlist.py "para escalar, energía alta" -n 30
python mood_playlist.py "rock nacional de los 80" --no-taste --dry-run

python wrapped.py                # builds and opens wrapped_YYYY-MM-DD.html
python wrapped.py --no-claude    # stats only (free)
```

### MCP server

**Claude Code:**
```bash
claude mcp add spotify -- /path/to/spotify-claude/.venv/bin/python /path/to/spotify-claude/mcp_server.py
```

**Claude Desktop** (Settings → Developer → Edit Config):
```json
{
  "mcpServers": {
    "spotify-personal": {
      "command": "/path/to/spotify-claude/.venv/bin/python",
      "args": ["/path/to/spotify-claude/mcp_server.py"]
    }
  }
}
```

Tools: `now_playing`, `top`, `recently_played`, `search_tracks`, `my_playlists`, `create_playlist`, `add_to_playlist`, `playback`.

## Spotify Web API constraints (2026)

- Recommendations, audio features and related artists are no longer available to new apps, so Claude does the recommending.
- Search returns at most 10 results.
- `popularity` was removed; playlists are created with `POST /me/playlists` and filled via `/playlists/{id}/items` (Spotipy 2.26 already uses them).
- Development Mode apps allow the owner plus up to 4 more users (added under *User Management*).
- Refresh tokens expire after 6 months: run `python common.py` again (the cloud job emails a reminder).

## Design notes

- **Structured outputs:** Claude answers are constrained to a JSON schema; truncated responses are detected and retried.
- **Cost tracking:** every Claude call logs tokens and estimated cost to `usage.csv`.
- **Secrets:** never committed (`.gitignore`); in Azure they are Container Apps secrets.
- **Stateless containers:** each user's files are synced from/to Blob Storage around every task.
- **Multi-user isolation:** per-user folders, per-thread data paths (context variables), sessions signed with a secret, and a daily AI limit for non-owners.

## Ideas

- Move secrets to **Azure Key Vault** with a managed identity.
- **Azure Monitor** alert when a job execution fails.
