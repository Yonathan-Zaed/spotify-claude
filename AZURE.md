# Deploying on Azure

What you get:

- **A web app** where you and up to 4 friends log in with Spotify: each person gets their own Wrapped, history, playlists and weekly email (Step 5).

- **Every 3 hours:** your latest plays are appended to the listening history (no Claude, free).
- **Every Sunday at 10:00 (Argentina time):** the Wrapped is generated and emailed to you as PDF, with a button to the interactive HTML version (a private 30-day link; every report is also archived in the `reports/` folder of the storage container).
- **If something fails:** you get an email. Spotify expires app permissions every 6 months; when that happens you get an email with the steps to renew them.

```
GitHub (code) ──Actions──▶ Docker image (ghcr.io)
                                 │
Azure Container Apps Jobs ◀──────┘
  ├─ spotify-web  (web app, scales to zero) ─┐
  ├─ job-history  (every 3 h, all users)    ─┼──▶ Blob Storage: users/<spotify_id>/...
  └─ job-wrapped  (weekly, opted-in users)  ─┘          │
                                                 Gmail SMTP ──▶ each user's email
```

Estimated cost: the jobs fit in the Container Apps monthly free grant, the GitHub Container Registry
is free for public images, Blob Storage costs cents, and Claude is ~US$0.30/month for 4 Wrapped reports.

---

## Step 0 · Test locally first

Make sure the PDF and the email work before touching Azure.

1. **Gmail app password.** Requires 2-Step Verification.
   Go to <https://myaccount.google.com/apppasswords>, create one called `Spotify Claude` and copy the 16 letters.
2. Add to your `.env`:
   ```
   MAIL_FROM=you@gmail.com
   MAIL_APP_PASSWORD=abcdabcdabcdabcd
   ```
3. With the `.venv` activated:
   ```
   pip install -r requirements-cloud.txt
   playwright install chromium
   python job.py wrapped
   ```
   You should receive the email with the PDF attached.

---

## Step 1 · Spotify token for Azure

Log in separately for the cloud so it doesn't clash with your local token:

```
python common.py --file token_azure.json
```

This creates `token_azure.json`. **Never share it or commit it** (`.gitignore` already excludes it).

---

## Step 2 · Push the code to GitHub

1. Create a **public** repository at <https://github.com/new> named `spotify-claude`, without a README.
2. In the project folder:
   ```
   git init
   git add .
   git commit -m "Initial commit"
   git branch -M main
   git remote add origin https://github.com/YOUR_USER/spotify-claude.git
   git push -u origin main
   ```
   Before committing, run `git status` and check that `.env`, `.spotify_cache` and `token_azure.json` are **not** listed.
3. On GitHub, **Actions** tab: the Docker image builds automatically (~4 minutes).
4. Then go to your profile → **Packages** → `spotify-claude` → **Package settings** → **Change visibility** → **Public**.
   The image only contains code, no secrets.

---

## Step 3 · Create the Azure resources

Open **Cloud Shell** from the Azure portal (the `>_` icon) and choose **Bash**.

### 3.1 · Variables

Fill in the uppercase values and paste:

```bash
RG=rg-spotify-claude
LOC=brazilsouth
ST=stspotify$RANDOM
IMG=ghcr.io/your-github-user/spotify-claude:latest   # lowercase

SPOTIFY_ID='YOUR_CLIENT_ID'
SPOTIFY_SECRET='YOUR_CLIENT_SECRET'
ANTHROPIC_KEY='sk-ant-...'
MAIL='you@gmail.com'
MAIL_PASS='abcdabcdabcdabcd'   # the 16 letters WITHOUT spaces
```

> Cloud Shell variables are lost when the session closes: paste this block again if needed.

### 3.2 · Resource group and storage

```bash
az provider register -n Microsoft.App --wait
az provider register -n Microsoft.OperationalInsights --wait

az group create -n $RG -l $LOC

az storage account create -n $ST -g $RG -l $LOC --sku Standard_LRS \
  --min-tls-version TLS1_2 --allow-blob-public-access false
CONN=$(az storage account show-connection-string -n $ST -g $RG -o tsv)
az storage container create -n data --connection-string "$CONN"
```

### 3.3 · Upload the Spotify token

In Cloud Shell: **Manage files → Upload** → choose `token_azure.json`. Then:

```bash
az storage blob upload --container-name data --name .spotify_cache \
  --file token_azure.json --connection-string "$CONN" --overwrite
rm token_azure.json
```

### 3.4 · Container Apps environment

```bash
az containerapp env create -n env-spotify -g $RG -l $LOC
```

### 3.5 · The two scheduled jobs

Schedules are in **UTC** (Argentina is UTC−3, no daylight saving).

```bash
SECRETS=("spotify-id=$SPOTIFY_ID" "spotify-secret=$SPOTIFY_SECRET" "storage=$CONN"
         "mail-pass=$MAIL_PASS" "anthropic=$ANTHROPIC_KEY")
ENVS=("SPOTIFY_CLIENT_ID=secretref:spotify-id" "SPOTIFY_CLIENT_SECRET=secretref:spotify-secret"
      "AZURE_STORAGE_CONNECTION_STRING=secretref:storage" "MAIL_FROM=$MAIL"
      "MAIL_APP_PASSWORD=secretref:mail-pass" "ANTHROPIC_API_KEY=secretref:anthropic")

# History: every 3 hours
az containerapp job create -n job-history -g $RG --environment env-spotify \
  --trigger-type Schedule --cron-expression "0 */3 * * *" \
  --replica-timeout 600 --replica-retry-limit 1 --parallelism 1 --replica-completion-count 1 \
  --image $IMG --cpu 0.5 --memory 1Gi --args history \
  --secrets "${SECRETS[@]}" --env-vars "${ENVS[@]}"

# Wrapped: Sundays 13:00 UTC = 10:00 in Argentina
az containerapp job create -n job-wrapped -g $RG --environment env-spotify \
  --trigger-type Schedule --cron-expression "0 13 * * 0" \
  --replica-timeout 1200 --replica-retry-limit 0 --parallelism 1 --replica-completion-count 1 \
  --image $IMG --cpu 1 --memory 2Gi --args wrapped \
  --secrets "${SECRETS[@]}" --env-vars "${ENVS[@]}"
```

To change the day or time: `az containerapp job update -n job-wrapped -g $RG --cron-expression "MIN HOUR * * DAY"`
(day: 0 = Sunday, 1 = Monday, …).

---

## Step 4 · Test without waiting

```bash
az containerapp job start -n job-wrapped -g $RG
```

The email arrives in a few minutes. To see what happened: portal → **job-wrapped** → **Execution history** → **Console logs**.

---

## Step 5 · Web app (multi-user)

Each person logs in with their own Spotify account; their data lives in `users/<spotify_id>/`
in the storage container. Claude usage is billed to you: friends get `DAILY_LIMIT` AI uses per day
(default 5), the owner has no limit.

### 5.1 · Create the web app

In Cloud Shell, with the variables and the `SECRETS`/`ENVS` arrays from 3.1 and 3.5 defined:

```bash
SESSION_SECRET=$(openssl rand -hex 32)

az containerapp create -n spotify-web -g $RG --environment env-spotify \
  --image $IMG --args web --cpu 1 --memory 2Gi \
  --ingress external --target-port 8000 --min-replicas 0 --max-replicas 1 \
  --secrets "${SECRETS[@]}" "session=$SESSION_SECRET" \
  --env-vars "${ENVS[@]}" "SESSION_SECRET=secretref:session" "MULTIUSER=1" "OWNER_NAME=YourName"

URL=https://$(az containerapp show -n spotify-web -g $RG --query properties.configuration.ingress.fqdn -o tsv)
az containerapp update -n spotify-web -g $RG \
  --set-env-vars "WEB_BASE_URL=$URL" "SPOTIFY_REDIRECT_URI=$URL/callback"
echo $URL
```

`--max-replicas 1` keeps a single instance (tasks run in memory); `--min-replicas 0` makes it
free when idle, at the cost of a slower first load after a while without visits.

### 5.2 · Register the login URL in Spotify

Spotify dashboard → your app → **Settings** → **Redirect URIs** → add `<URL>/callback`
(keep `http://127.0.0.1:8888/callback` for the local tools) → **Save**.

### 5.3 · Switch the jobs to multi-user

```bash
for J in job-history job-wrapped; do
  az containerapp job update -n $J -g $RG --image $IMG --set-env-vars "MULTIUSER=1" "WEB_BASE_URL=$URL"
done
az containerapp job start -n job-history -g $RG   # also moves single-user data to its owner (see below)
```

### 5.4 · Invite friends

Spotify Development Mode allows the owner plus 4 users: dashboard → your app → **User Management** →
add their name and the email of their Spotify account. Then share the URL. They can set their email
in the app to receive the weekly Wrapped and add the page to their home screen.

### Upgrading from the single-user setup

The first job run in multi-user mode moves the files at the root of the container (token, history,
state, usage) into `users/<your_spotify_id>/`, marks you as the owner and keeps your email settings.
Run `job-history` once (5.3) before logging in to the web app. If you pinned the discoveries playlist
with `DISCOVERIES_PLAYLIST_ID`, add the same variable to `spotify-web` so the owner's web runs use it too.

---

## Maintenance

| Situation | What to do |
|---|---|
| You changed the code | `git push`. When Actions finishes: `az containerapp job update -n job-wrapped -g $RG --image $IMG` (same for `job-history`), and `az containerapp update -n spotify-web -g $RG --image $IMG` |
| Someone got the "re-authorize Spotify" email | They just log in again on the web app |
| You got the "re-authorize Spotify" email (~every 6 months) | Repeat Step 1 and 3.3 |
| Pin the discoveries playlist (so local runs and Azure share it) | `az containerapp job update -n job-wrapped -g $RG --set-env-vars DISCOVERIES_PLAYLIST_ID=<id>` |
| You rotated the Claude API key | `az containerapp job secret set -n job-wrapped -g $RG --secrets anthropic=NEW_KEY` |
| You want an old interactive report | Portal → Storage account → Containers → `reports/` → open the HTML file |
| You want to see your Claude spend | Download `usage.csv` from the `data` container in the portal |
| You want to pause it | `az containerapp job delete -n job-wrapped -g $RG` (recreate it with block 3.5) |
| You want to delete everything | `az group delete -n $RG` |
