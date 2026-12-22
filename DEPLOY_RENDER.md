# Deploying Heavenhive to Render (Free HTTPS URL)

This guide gives you a **public HTTPS URL** (for example, `https://heavenhive-hotel-booking.onrender.com`) using **GitHub** and **Render's free web service**.

> **Important Database Note (Honest Limitation):**
> Render's **free** tier uses an *ephemeral filesystem*. That means SQLite (`instance/heavenhive.db`) works great for **demos and project presentations**, but any bookings created after launch will reset whenever Render restarts, sleeps, or redeploys the service.
> For real, permanent bookings later, connect a persistent database such as **Render PostgreSQL**, **Supabase**, or **Amazon DynamoDB**.

---

## Step 1: Push Your Code to GitHub

1. Create a free account at **https://github.com** (if you don't already have one).
2. Click **New repository** and name it `heavenhive-hotel-booking` (keep it **Public** or **Private**). Do **not** initialize with a README.
3. Open **PowerShell** inside `c:\Users\mks93\Desktop\PROJECT\Heavenhive` and run:

```powershell
cd c:\Users\mks93\Desktop\PROJECT\Heavenhive
git init
git add .
git commit -m "Prepare Heavenhive for Render deployment"
git branch -M main
git remote add origin https://github.com/<YOUR_GITHUB_USERNAME>/heavenhive-hotel-booking.git
git push -u origin main
```

*(Never commit `.env`, passwords, or access tokens. `.gitignore` already protects them.)*

---

## Step 2: Deploy on Render (Free Tier)

1. Sign up or log in at **https://render.com** using your **GitHub account**.
2. Click **New +** → **Web Service**.
3. Select your `heavenhive-hotel-booking` repository.
4. Render will detect [render.yaml](render.yaml) (or enter these settings manually):
   - **Runtime:** `Python 3`
   - **Instance Type:** `Free`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 120`
5. Under **Environment Variables**, set:
   - `FLASK_ENV` = `production`
   - `SECRET_KEY` = *(click Generate or use a strong random string)*
   - `ADMIN_USERNAME` = `admin`
   - `ADMIN_PASSWORD` = **`<choose a strong private password>`** *(do NOT use the demo password `Heavenhive@2026`)*
   - `AWS_MODE` = `false`
6. Click **Create Web Service** and wait 2–4 minutes for the build to complete.

---

## Step 3: Verify Your Public URL

Once Render shows **Live**, open the generated `https://....onrender.com` URL in Chrome and check:
- Homepage loads with all sections.
- Rooms & Suites page lists all 4 room categories.
- Booking creation generates a `HH-...` Booking ID.
- My Bookings lookup and cancellation work.
- `/admin/login` works with your new `ADMIN_PASSWORD`.

*(Note: Free Render services sleep after 15 minutes of inactivity, so the first request after a pause may take ~30–60 seconds to wake up.)*
