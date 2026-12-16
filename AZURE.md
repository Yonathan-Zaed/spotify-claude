# Wrapped automático en Azure

Qué vas a tener al terminar:

- **Cada 3 horas:** se guardan tus últimas reproducciones en el historial (no usa Claude, es gratis).
- **Todos los domingos a las 11:30 (hora argentina):** se genera el Wrapped, se convierte a PDF y te llega por mail.
- **Si algo falla:** te llega un mail avisando. Spotify hace vencer los permisos cada 6 meses; cuando pase, te llega un mail con los pasos para renovarlos.

```
GitHub (tu código) ──Actions──▶ imagen Docker (ghcr.io)
                                      │
Azure Container Apps Jobs ◀───────────┘
  ├─ job-historial  (cada 3 h)  ─┐
  └─ job-wrapped    (domingos)  ─┼──▶ Blob Storage: token, historial, consumo
                                 └──▶ Gmail ──▶ tu mail con el PDF
```

---

## Paso 0 · Probalo primero en tu compu

Así te asegurás de que el PDF y el mail funcionan antes de tocar Azure.

1. **Contraseña de aplicación de Gmail.** Necesitás tener la verificación en dos pasos activada.
   Entrá a <https://myaccount.google.com/apppasswords>, creá una llamada `Spotify Claude` y copiá las 16 letras.
2. Agregá esto a tu `.env`:
   ```
   MAIL_FROM=tumail@gmail.com
   MAIL_APP_PASSWORD=abcdabcdabcdabcd
   ```
3. Con el `.venv` activado:
   ```
   pip install -r requirements-cloud.txt
   playwright install chromium
   python job.py wrapped
   ```
   Te tiene que llegar el mail con el PDF adjunto.

---

## Paso 1 · Token de Spotify para Azure

Hacé un login aparte para la nube, así no se pisa con el de tu compu:

```
python common.py --archivo token_azure.json
```

Queda el archivo `token_azure.json` en la carpeta. **No lo compartas ni lo subas a GitHub**: el `.gitignore` ya lo excluye.

---

## Paso 2 · Subir el código a GitHub

1. Creá un repositorio **público** en <https://github.com/new> llamado `spotify-claude`, sin README.
2. En la carpeta del proyecto:
   ```
   git init
   git add .
   git commit -m "Spotify + Claude"
   git branch -M main
   git remote add origin https://github.com/TU_USUARIO/spotify-claude.git
   git push -u origin main
   ```
   Antes del commit, corré `git status` y fijate que **no** aparezcan `.env`, `.spotify_cache` ni `token_azure.json`.
3. En GitHub, pestaña **Actions**: se arma la imagen Docker sola, en unos 3 minutos.
4. Cuando termine, andá a tu perfil → **Packages** → `spotify-claude` → **Package settings** → **Change visibility** → **Public**.
   La imagen solo tiene el código, sin claves.

---

## Paso 3 · Crear todo en Azure

Abrí **Cloud Shell** desde el portal de Azure (el ícono `>_` de arriba) y elegí **Bash**.

### 3.1 · Variables

Completá lo que está en mayúsculas y pegalo:

```bash
RG=rg-spotify-claude
LOC=brazilsouth
ST=stspotify$RANDOM
IMG=ghcr.io/tu-usuario-de-github/spotify-claude:latest   # en minúsculas

SPOTIFY_ID='TU_CLIENT_ID'
SPOTIFY_SECRET='TU_CLIENT_SECRET'
ANTHROPIC_KEY='sk-ant-...'
MAIL='tumail@gmail.com'
MAIL_PASS='abcdabcdabcdabcd'   # las 16 letras SIN espacios
```

> Si se cierra Cloud Shell, las variables se pierden: volvé a pegar este bloque.

### 3.2 · Grupo de recursos y almacenamiento

```bash
az provider register -n Microsoft.App --wait
az provider register -n Microsoft.OperationalInsights --wait

az group create -n $RG -l $LOC

az storage account create -n $ST -g $RG -l $LOC --sku Standard_LRS \
  --min-tls-version TLS1_2 --allow-blob-public-access false
CONN=$(az storage account show-connection-string -n $ST -g $RG -o tsv)
az storage container create -n datos --connection-string "$CONN"
```

### 3.3 · Subir el token de Spotify

En Cloud Shell: **Manage files → Upload** → elegí `token_azure.json`. Después:

```bash
az storage blob upload --container-name datos --name .spotify_cache \
  --file token_azure.json --connection-string "$CONN" --overwrite
rm token_azure.json
```

### 3.4 · Entorno de Container Apps

```bash
az containerapp env create -n env-spotify -g $RG -l $LOC
```

### 3.5 · Las dos tareas programadas

Los horarios van en **UTC** (Argentina es UTC−3).

```bash
SECRETS=("spotify-id=$SPOTIFY_ID" "spotify-secret=$SPOTIFY_SECRET" "storage=$CONN"
         "mail-pass=$MAIL_PASS" "anthropic=$ANTHROPIC_KEY")
ENVS=("SPOTIFY_CLIENT_ID=secretref:spotify-id" "SPOTIFY_CLIENT_SECRET=secretref:spotify-secret"
      "AZURE_STORAGE_CONNECTION_STRING=secretref:storage" "MAIL_FROM=$MAIL"
      "MAIL_APP_PASSWORD=secretref:mail-pass" "ANTHROPIC_API_KEY=secretref:anthropic")

# Historial: cada 3 horas
az containerapp job create -n job-historial -g $RG --environment env-spotify \
  --trigger-type Schedule --cron-expression "0 */3 * * *" \
  --replica-timeout 600 --replica-retry-limit 1 --parallelism 1 --replica-completion-count 1 \
  --image $IMG --cpu 0.5 --memory 1Gi --args historial \
  --secrets "${SECRETS[@]}" --env-vars "${ENVS[@]}"

# Wrapped: domingos 14:30 UTC = 11:30 en Argentina
az containerapp job create -n job-wrapped -g $RG --environment env-spotify \
  --trigger-type Schedule --cron-expression "30 14 * * 0" \
  --replica-timeout 1200 --replica-retry-limit 0 --parallelism 1 --replica-completion-count 1 \
  --image $IMG --cpu 1 --memory 2Gi --args wrapped \
  --secrets "${SECRETS[@]}" --env-vars "${ENVS[@]}"
```

Para cambiar el día o la hora: `az containerapp job update -n job-wrapped -g $RG --cron-expression "MIN HORA * * DÍA"`
(día: 0 = domingo, 1 = lunes, …).

---

## Paso 4 · Probar sin esperar al domingo

```bash
az containerapp job start -n job-wrapped -g $RG
```

En unos minutos te llega el mail. Para ver qué pasó: portal → **job-wrapped** → **Execution history** → **Console logs**.

---

## Mantenimiento

| Situación | Qué hacer |
|---|---|
| Cambiaste el código | `git push`. Cuando termine Actions: `az containerapp job update -n job-wrapped -g $RG --image $IMG` (y lo mismo con `job-historial`) |
| Te llegó el mail de "volver a autorizar Spotify" (cada ~6 meses) | Repetí el Paso 1 y el 3.3 |
| Cambiaste la API key de Claude | `az containerapp job secret set -n job-wrapped -g $RG --secrets anthropic=NUEVA_KEY` |
| Querés ver cuánto gastaste en Claude | Bajá `uso.csv` del contenedor `datos` desde el portal |
| Querés pausarlo | `az containerapp job delete -n job-wrapped -g $RG` (para volver, repetí el bloque 3.5) |
| Querés borrar todo | `az group delete -n $RG` |

## Próximo nivel (para el CV)

- Pasar los secretos a **Azure Key Vault** con una identidad administrada, en vez de guardarlos en el job.
- Una **alerta de Azure Monitor** si falla una ejecución.
- La **versión web** en App Service con autenticación integrada, para usar el creador de playlists desde el celu.
