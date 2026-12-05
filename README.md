# Disaster Management & Emergency Resource Allocation System

A Flask web application using **CSV files** (`data/*.csv`) for permanent storage, Bootstrap 5 for the UI, `heapq` for emergency priority queueing, and Pandas/NumPy for calculations.

## Live Website

**Open Live App:** [Dashboard - Disaster Management System](https://web-production-9ccc0d8a.up.railway.app/)

- **Demo Username:** `admin`
- **Demo Password:** `admin123`

---

## Run Locally

```powershell
cd "d:\python project\disaster_management_system"
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000` and log in with:
- **Username:** `admin`
- **Password:** `admin123`

Run all automated tests:

```powershell
python test_csv_storage.py
python test_phase3_4.py
python test_requirements_feature.py
python test_inventory_restock.py
```

---

## Deploy to GitHub + Railway (Recommended)

> **Why Railway instead of Vercel?**
> Vercel runs serverless functions with a read-only filesystem (`/tmp` is temporary and resets on cold starts/deploys). Because this project stores all records in CSV files, **Railway** with a persistent Volume keeps your CSV data permanently saved across restarts and redeployments.

### Step 1: Push Project to GitHub

1. Install **Git for Windows** if not installed yet: https://git-scm.com/downloads
2. Create a new empty repository on GitHub (e.g. `disaster-management-system`).
3. Run in PowerShell inside `d:\python project\disaster_management_system`:

```powershell
git init
git add .
git commit -m "Initial commit: Disaster Management CSV system"
git branch -M main
git remote add origin https://github.com/<YOUR-USERNAME>/<YOUR-REPO>.git
git push -u origin main
```

### Step 2: Deploy on Railway

1. Go to https://railway.app and sign in with GitHub.
2. Click **New Project** -> **Deploy from GitHub repo** and select your repository.
   - Railway automatically detects `requirements.txt` and `Procfile` (`gunicorn --workers 1 --threads 4 --bind 0.0.0.0:$PORT app:app`).
   - Using **1 worker** keeps `csv_storage._WRITE_LOCK` thread-safe for concurrent CSV updates.
3. In your Railway service **Variables** tab, add:
   - `FLASK_SECRET_KEY` = a long random secret string
   - `CSV_DATA_DIR` = `/data`
4. In your Railway service **Volumes** tab, click **Add Volume** and mount it at:
   - **Mount Path:** `/data`
   *(This guarantees all CSV files in `/data` persist permanently across restarts and new deployments.)*
5. Click **Generate Domain** under **Settings -> Networking** to get your live public URL!

*(Optional note for Vercel: if you deploy on Vercel anyway, `csv_storage.py` automatically falls back to `/tmp/data` when `VERCEL` is set, so pages load without read-only crashes, but edits to CSV records will reset whenever the serverless instance recycles.)*
