# Production Deployment Guide — CampusRecover AI

Complete step-by-step guide to deploy the **AI-Powered Campus Lost-and-Found and Intelligent Item Recovery System** to production using:

- **GitHub** (source control)
- **MySQL 8.x** (managed production database — Railway MySQL, Aiven, or TiDB Cloud)
- **Railway** or **Render** (Flask backend API via Gunicorn + persistent volume/disk for uploaded images)
- **Vercel** (React + Vite frontend SPA)

> **Security Rule:** Never commit `.env` files, database passwords, `SECRET_KEY`, `JWT_SECRET_KEY`, or SMTP credentials to GitHub. All secrets are configured via hosting environment variables.

---

## Pre-Deployment Checklist

- [x] `gunicorn` included in [backend/requirements.txt](backend/requirements.txt)
- [x] Production WSGI entrypoint in [backend/wsgi.py](backend/wsgi.py)
- [x] Process manifest in [backend/Procfile](backend/Procfile) & [backend/runtime.txt](backend/runtime.txt)
- [x] Strict `ProductionConfig` in [backend/config.py](backend/config.py) (requires `SECRET_KEY`, `JWT_SECRET_KEY`, MySQL `DATABASE_URL`, and explicit `CORS_ORIGINS`/`FRONTEND_URL`; rejects SQLite and wildcard `*` CORS in production)
- [x] MySQL URL auto-normalization (`mysql://` → `mysql+pymysql://`), connection pooling (`pool_pre_ping`, `pool_recycle`), and optional TLS/SSL (`DATABASE_SSL`, `DATABASE_SSL_CA`)
- [x] Reverse proxy support (`ProxyFix`) and security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Strict-Transport-Security`)
- [x] Frontend `VITE_API_BASE_URL` normalization in [frontend/src/api/client.js](frontend/src/api/client.js)
- [x] Vercel SPA routing & security headers in [frontend/vercel.json](frontend/vercel.json)
- [x] Production-safe admin bootstrap script in [backend/database/create_admin.py](backend/database/create_admin.py) (no hardcoded passwords)
- [x] Demo quick-fill buttons on `/login` automatically stripped from production builds
- [x] `.gitignore` excludes `.env`, `*.db`, `*.sqlite`, `backend/uploads/*`, `node_modules/`, and `frontend/dist/`

---

## Generate Production Secret Keys

Run this locally **twice** to generate two **distinct** strong random keys (64+ characters):

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Save them privately (password manager) to paste into Railway/Render as `SECRET_KEY` and `JWT_SECRET_KEY`.

---

## Step 1: Push Project to GitHub

1. Create a new repository on [GitHub](https://github.com/new) (e.g., `campus-lost-found-ai`).
2. Verify no secrets or local DB/uploads are staged:
   ```powershell
   git status
   ```
   Ensure `.env`, `backend/campus_lost_found.db`, `backend/uploads/*`, and `frontend/node_modules/` do **not** appear.
3. Initialize and push:
   ```powershell
   git init
   git add .
   git commit -m "Prepare CampusRecover AI for production deployment"
   git branch -M main
   git remote add origin https://github.com/<YOUR_USERNAME>/campus-lost-found-ai.git
   git push -u origin main
   ```

---

## Step 2: Deploy Backend + MySQL on Railway (Recommended)

Railway supports **both** a managed **MySQL 8** database **and** a **Persistent Volume** for uploaded images in one project.

### 2.1 Create Railway Project & MySQL Service
1. Go to [railway.app](https://railway.app) → **New Project** → **Deploy from GitHub repo** → select `campus-lost-found-ai`.
2. In the same project canvas, click **+ New** → **Database** → **Add MySQL**.
3. Wait for MySQL to finish provisioning. Click the **MySQL** service → **Variables** tab and note the reference variable `${{MySQL.MYSQL_URL}}` (or copy the connection URI).

### 2.2 Configure the Flask Backend Service
1. Click the GitHub backend service → **Settings**:
   - **Root Directory:** `backend`
   - **Start Command:** (automatically loaded from `backend/railway.json` / `Procfile`)
     ```
     gunicorn --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 120 --access-logfile - --error-logfile - wsgi:app
     ```
   - **Healthcheck Path:** `/api/health`
2. Attach a **Persistent Volume** for uploaded item photographs:
   - Click the backend service → **Volumes** (or right-click canvas → **Volume**) → **Add Volume**.
   - **Mount Path:** `/data/uploads`
   - This ensures user-uploaded photos survive restarts and redeployments!
3. Open **Variables** tab and add:

| Variable | Value |
| :--- | :--- |
| `FLASK_ENV` | `production` |
| `FLASK_DEBUG` | `false` |
| `USE_SQLITE` | `false` |
| `TRUST_PROXY` | `true` |
| `SECRET_KEY` | `<your-first-generated-secret>` |
| `JWT_SECRET_KEY` | `<your-second-generated-secret>` |
| `DATABASE_URL` | `${{MySQL.MYSQL_URL}}` *(auto-normalized to `mysql+pymysql://`)* |
| `STORAGE_BACKEND` | `persistent_disk` |
| `UPLOAD_FOLDER` | `/data/uploads` |
| `MAX_CONTENT_LENGTH_MB` | `5` |
| `ALLOWED_EMAIL_DOMAINS` | `college.edu,campus.edu,edu.in,ac.in` |
| `FRONTEND_URL` | `https://<your-app>.vercel.app` *(update after Step 4)* |
| `CORS_ORIGINS` | `https://<your-app>.vercel.app` *(comma-separated for multiple domains)* |
| `AUTO_CREATE_TABLES` | `true` |

*(Optional SMTP variables: `MAIL_ENABLED=true`, `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS=true`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_DEFAULT_SENDER`.)*

4. Click **Deploy**.
5. Copy the generated public backend URL under **Settings → Networking → Generate Domain**, e.g.:
   ```
   https://campus-lost-found-api.up.railway.app
   ```
6. Verify `/api/health`:
   ```bash
   curl https://campus-lost-found-api.up.railway.app/api/health
   ```
   Confirm the JSON response includes:
   - `"status": "ok"`
   - `"environment": "production"`
   - `"database_mode": "mysql"`
   - `"storage_backend": "persistent_disk"`
   - `"upload_dir_writable": true`

### 2.3 Initialize MySQL Schema & First Main Admin
Tables are created automatically when `AUTO_CREATE_TABLES=true`. If you prefer applying the exact DDL manually via MySQL client:
```bash
mysql -h <MYSQL_HOST> -P <MYSQL_PORT> -u <MYSQL_USER> -p < backend/database/schema.sql
```
Then create the default departments, categories, and your first **Main Admin** account using the Railway CLI or service shell (no hardcoded passwords):
```bash
ADMIN_FULL_NAME="Main Administrator" ADMIN_EMAIL="admin@college.edu" ADMIN_PASSWORD="<STRONG_PASSWORD>" python database/create_admin.py
```

---

## Step 3: Alternative — Deploy Backend on Render

This repository includes a ready-to-use [render.yaml](render.yaml) Blueprint.

> **Important:** Render provides PostgreSQL natively, **not** managed MySQL. For MySQL on Render, provision a managed MySQL 8 database from **Aiven**, **Railway MySQL**, **TiDB Cloud**, or **DigitalOcean Managed MySQL**, and paste its connection string into `DATABASE_URL`.

### Option A: One-Click Blueprint (`render.yaml`)
1. Go to [dashboard.render.com](https://dashboard.render.com) → **New +** → **Blueprint**.
2. Connect your GitHub repo `campus-lost-found-ai`.
3. Render reads [render.yaml](render.yaml), configures:
   - Python runtime, Root Directory `backend`
   - Build: `pip install -r requirements.txt`
   - Start: `gunicorn --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 120 --access-logfile - --error-logfile - wsgi:app`
   - Health check: `/api/health`
   - **Persistent Disk** mounted at `/var/data/uploads` (1 GB — requires a paid Starter plan; free tier has ephemeral storage!)
   - Auto-generated `SECRET_KEY` and `JWT_SECRET_KEY`
4. Fill in the prompted `sync: false` variables:
   - `DATABASE_URL` → `mysql+pymysql://<DB_USER>:<DB_PASSWORD>@<DB_HOST>:<PORT>/<DB_NAME>`
   - `DATABASE_SSL` → `true` *(required by most managed cloud MySQL providers like Aiven/TiDB)*
   - `FRONTEND_URL` → `https://<your-app>.vercel.app`
   - `CORS_ORIGINS` → `https://<your-app>.vercel.app`
5. Click **Apply** and wait for deployment.
6. Verify `https://<your-render-service>.onrender.com/api/health`.
7. Open the Render **Shell** tab and create your first Main Admin:
   ```bash
   python database/create_admin.py
   ```

### Option B: Manual Web Service
Use the exact same Root Directory (`backend`), Build Command, Start Command, Disk Mount (`/var/data/uploads`), and Environment Variables table from Step 2.2.

---

## Step 4: Deploy Frontend on Vercel

1. Go to [vercel.com](https://vercel.com) → **Add New…** → **Project** → import `campus-lost-found-ai`.
2. Configure **Build Settings**:
   - **Framework Preset:** `Vite`
   - **Root Directory:** `frontend`
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
3. Under **Environment Variables**, add:

| Variable | Value |
| :--- | :--- |
| `VITE_API_BASE_URL` | `https://campus-lost-found-api.up.railway.app/api` *(your Railway or Render URL + `/api`)* |
| `VITE_ENABLE_DEMO_LOGIN` | `false` |

4. Click **Deploy**.
   - [frontend/vercel.json](frontend/vercel.json) automatically configures SPA fallback rewrites so direct navigation/refresh on `/dashboard`, `/ai-matches`, `/admin`, `/items/found/1`, etc. works cleanly without 404 errors.
5. Copy your final Vercel domain (e.g. `https://campus-lost-found-ai.vercel.app`).
6. **Return to Railway / Render** and update **both**:
   - `FRONTEND_URL=https://campus-lost-found-ai.vercel.app`
   - `CORS_ORIGINS=https://campus-lost-found-ai.vercel.app`
   *(If you add a custom domain later, include both comma-separated with no trailing slashes: `https://campus.edu,https://campus-lost-found-ai.vercel.app`.)*
7. Redeploy the backend so the new CORS origin takes effect.

---

## Step 5: Persistent Image Storage Verification

By default on cloud containers, local folders are **ephemeral** and wiped on every restart/redeploy.

1. **Recommended (already wired):** Mount a **Railway Volume** (`/data/uploads`) or **Render Persistent Disk** (`/var/data/uploads`) and set `UPLOAD_FOLDER` to that exact mount path.
2. **Verify persistence:**
   - Call `GET /api/health` and confirm `"upload_dir_writable": true` and `"storage_backend": "persistent_disk"`.
   - Upload a test item photograph via `/report-lost`.
   - Trigger a backend restart/redeploy.
   - Reload the item page and confirm the uploaded image still renders from `/api/uploads/<filename>`.
3. **Scaling to multiple replicas (optional future upgrade):** If you ever scale horizontally beyond 1 backend instance, swap `save_validated_image()` and `remove_uploaded_file()` in [backend/services/image_utils.py](backend/services/image_utils.py) to upload to **Cloudinary** or **AWS S3 / Cloudflare R2** and store the returned HTTPS URL (the frontend's `resolveImageUrl()` already supports full `https://` URLs out of the box!).

---

## Step 6: Optional — Deep Learning MobileNetV2 + OpenCV

By default, cloud deploys run on `requirements.txt` with lightweight **scikit-learn TF-IDF + Cosine + RapidFuzz + CV histogram/spatial/edge descriptors** so the server fits comfortably inside low-memory containers (512 MB–1 GB RAM).

If you want full **TensorFlow MobileNetV2** embeddings in production:
1. Ensure runtime is **Python 3.11 or 3.12** (configured in [backend/runtime.txt](backend/runtime.txt)).
2. Allocate at least **2 GB RAM** on Railway/Render.
3. Uncomment `tensorflow` and `opencv-python-headless` in [backend/requirements.txt](backend/requirements.txt).
4. Redeploy — `ai_matcher.py` automatically detects TensorFlow and switches `image_engine` to `"mobilenetv2"`.

---

## Troubleshooting

| Symptom | Cause & Fix |
| :--- | :--- |
| Backend crashes on startup with `Invalid production configuration` | Check Railway/Render logs — one of `SECRET_KEY`, `JWT_SECRET_KEY`, `DATABASE_URL`, or `CORS_ORIGINS` is missing, too short (<32 chars), or points to SQLite. |
| Browser shows **CORS error** | Ensure `CORS_ORIGINS` matches your **exact** Vercel URL (including `https://`, **no trailing slash**). Redeploy backend after updating env vars. |
| Images disappear after redeploy | Confirm a Railway Volume / Render Persistent Disk is mounted and `UPLOAD_FOLDER` matches the exact mount path (`/data/uploads` or `/var/data/uploads`). |
| Refreshing `/ai-matches` on Vercel returns 404 | Confirm [frontend/vercel.json](frontend/vercel.json) is committed inside the `frontend/` directory and Root Directory on Vercel is set to `frontend`. |
| MySQL `SSL required` or `caching_sha2_password` error | Ensure `cryptography` is installed (included in `requirements.txt`) and set `DATABASE_SSL=true` (plus `DATABASE_SSL_CA` if your provider gives a CA cert). |
| `401 Unauthorized` on every request after restart | Ensure `JWT_SECRET_KEY` is persisted in environment variables (not ephemeral/re-generated on restart). |
| Login shows no quick-fill demo buttons | Expected in production! Quick-fill demo credentials are intentionally disabled when `VITE_ENABLE_DEMO_LOGIN` is not `true`. |

---

## Final Production Smoke Test

After deployment, verify:
1. `GET https://<backend>/api/health` → `status: "ok"`, `database_mode: "mysql"`, `upload_dir_writable: true`
2. Register a student account with a valid college email on `https://<frontend>/register`
3. Log in as Main Admin created via `create_admin.py`
4. Report a lost item and a matching found item with photographs
5. Confirm AI match appears on `/ai-matches` with real component breakdown scores
6. Submit a claim, request evidence as admin, submit evidence as student, approve & mark returned
7. Confirm `/admin` KPIs and CSV export update from live MySQL records
8. Restart backend container and verify uploaded item photos and records persist
