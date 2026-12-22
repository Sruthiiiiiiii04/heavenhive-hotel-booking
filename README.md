# HEAVENHIVE – BLISSFUL ABODES

> *Find Your Perfect Escape.*

A premium boutique hotel booking web application built with **Python Flask**, **SQLite** (local development), **Bootstrap 5**, and optional **AWS integration** (Amazon DynamoDB, SNS, IAM, EC2).

---

## Project Structure

```text
Heavenhive/
├── app.py                  # Flask application factory & routes
├── config.py               # Environment-based configuration
├── database.py             # SQLite schema, seeding & atomic booking logic
├── aws_services.py         # Optional Amazon DynamoDB & SNS adapters
├── requirements.txt        # Python dependencies
├── .env.example            # Example environment variables
├── .gitignore
├── README.md
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── rooms.html
│   ├── room_details.html
│   ├── booking.html
│   ├── confirmation.html
│   ├── my_bookings.html
│   ├── admin_login.html
│   └── admin_dashboard.html
├── static/
│   ├── css/style.css
│   ├── js/script.js
│   └── images/
├── instance/
│   └── heavenhive.db       # Auto-created on first run
└── tests/
    └── test_app.py         # Automated pytest suite
```

---

## Quick Start (Windows PowerShell)

```powershell
cd c:\Users\mks93\Desktop\PROJECT\Heavenhive

# 1. Create and activate a virtual environment (recommended)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
python -m pip install -r requirements.txt

# 3. Configure environment variables (optional)
Copy-Item .env.example .env

# 4. Run the application
python app.py
```

Open your browser at: **http://127.0.0.1:5000**

---

## Default Admin Login

On first startup, Heavenhive seeds a hashed administrator account from your `.env` (or defaults if `.env` is not present):

- **URL:** `http://127.0.0.1:5000/admin/login`
- **Username:** `admin`
- **Password:** `Heavenhive@2026` *(override with `ADMIN_PASSWORD` in `.env`)*

> **Security Note:** Always change `SECRET_KEY` and `ADMIN_PASSWORD` before deploying to production.

---

## Running Automated Tests

```powershell
cd c:\Users\mks93\Desktop\PROJECT\Heavenhive
python -m pytest -v
```

---

## Optional AWS Integration (DynamoDB, SNS, IAM, EC2)

The app works **100% locally without AWS credentials**. When ready to deploy on AWS:

1. **DynamoDB Tables:** Create tables matching the partition keys in `aws_services.py`:
   - `heavenhive_rooms` (`room_id` - String)
   - `heavenhive_guests` (`guest_id` - String)
   - `heavenhive_bookings` (`booking_id` - String)
   - `heavenhive_admins` (`username` - String)
2. **Amazon SNS:** Create a standard SNS topic for booking confirmations and cancellations, and set `SNS_TOPIC_ARN` in `.env`.
3. **IAM Role (Least Privilege):** Attach an IAM Instance Profile to your EC2 instance granting only `dynamodb:*` on those tables and `sns:Publish` on your topic. **Never hardcode AWS keys.**
4. **EC2 + Gunicorn:**
   ```bash
   pip install -r requirements.txt
   export FLASK_ENV=production
   export SECRET_KEY="<strong-random-secret>"
   export AWS_MODE=true
   export AWS_REGION=us-east-1
   export SNS_TOPIC_ARN="arn:aws:sns:..."
   gunicorn -w 4 -b 0.0.0.0:8000 "app:create_app()"
   ```

> **Status:** AWS adapters are implemented in `aws_services.py` but have **not** been tested against a live AWS account in this workspace.

---

## Demo Data Notice

- Sample hotel rooms, prices (in INR), and customer reviews on the homepage are realistic **demo data** clearly labeled for project demonstration.
- No real payment gateway is implemented.
