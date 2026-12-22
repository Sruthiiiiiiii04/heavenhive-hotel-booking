"""Heavenhive - Blissful Abodes | Main Flask Application."""

import hashlib
import hmac
import logging
import os
import re
from datetime import date, timedelta
from functools import wraps
from typing import Optional, Tuple

from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_wtf.csrf import CSRFProtect

from aws_services import AWSNotificationService
from config import Config
from database import Database

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[0-9+\-\s()]{7,20}$")


def validate_dates(check_in_str: str, check_out_str: str) -> Tuple[Optional[date], Optional[date], Optional[str]]:
    """Validate check-in and check-out ISO date strings."""
    if not check_in_str or not check_out_str:
        return None, None, "Please select both check-in and check-out dates."
    try:
        d_in = date.fromisoformat(check_in_str)
        d_out = date.fromisoformat(check_out_str)
    except ValueError:
        return None, None, "Please provide valid dates in YYYY-MM-DD format."
    if d_in < date.today():
        return None, None, "Check-in date cannot be in the past."
    if d_out <= d_in:
        return None, None, "Check-out date must be after check-in date."
    if (d_out - d_in).days > 60:
        return None, None, "Maximum stay per online reservation is 60 nights."
    return d_in, d_out, None


def create_app(config_class=Config) -> Flask:
    """Application factory for Heavenhive."""
    app = Flask(__name__)
    app.config.from_object(config_class)

    CSRFProtect(app)

    db = Database(
        app.config["SQLITE_DB_PATH"],
        database_url=app.config.get("DATABASE_URL", ""),
    )
    db.init_db(
        admin_username=app.config["ADMIN_USERNAME"],
        admin_password=app.config["ADMIN_PASSWORD"],
    )
    app.extensions["db"] = db

    notifier = AWSNotificationService(
        enabled=app.config.get("AWS_MODE", False),
        region=app.config.get("AWS_REGION", "us-east-1"),
        topic_arn=app.config.get("SNS_TOPIC_ARN", ""),
    )
    app.extensions["notifier"] = notifier

    @app.context_processor
    def inject_brand():
        return {
            "brand_name": app.config["BRAND_NAME"],
            "brand_tagline": app.config["BRAND_TAGLINE"],
            "brand_subtitle": app.config["BRAND_SUBTITLE"],
            "today_iso": date.today().isoformat(),
            "tomorrow_iso": (date.today() + timedelta(days=1)).isoformat(),
            "is_admin": bool(session.get("admin_logged_in")),
            "aws_mode": bool(app.config.get("AWS_MODE", False)),
        }

    def admin_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("admin_logged_in"):
                flash("Please sign in to access the administrator dashboard.", "warning")
                return redirect(url_for("admin_login"))
            return view(*args, **kwargs)
        return wrapped

    # ------------------------------------------------------------------ #
    # Customer Routes
    # ------------------------------------------------------------------ #
    @app.route("/")
    def index():
        featured_rooms = db.get_rooms(featured_only=True, status="Available")
        all_types = sorted({r["room_type"] for r in db.get_rooms()})
        return render_template(
            "index.html",
            featured_rooms=featured_rooms,
            room_types=all_types,
        )

    @app.route("/rooms")
    def rooms():
        check_in = request.args.get("check_in", "").strip()
        check_out = request.args.get("check_out", "").strip()
        room_type = request.args.get("room_type", "").strip()
        guests_raw = request.args.get("guests", "1").strip()

        try:
            guests = max(1, int(guests_raw))
        except ValueError:
            guests = 1

        search_active = bool(check_in or check_out)
        date_error = None
        if search_active:
            _, _, date_error = validate_dates(check_in, check_out)
            if date_error:
                flash(date_error, "danger")
                room_list = db.get_rooms(room_type=room_type or None)
                search_active = False
            else:
                room_list = db.get_available_rooms(
                    check_in=check_in,
                    check_out=check_out,
                    guests=guests,
                    room_type=room_type or None,
                )
        else:
            room_list = db.get_rooms(
                room_type=room_type or None,
                min_capacity=guests if guests > 1 else None,
            )

        all_types = sorted({r["room_type"] for r in db.get_rooms()})
        return render_template(
            "rooms.html",
            rooms=room_list,
            room_types=all_types,
            selected_type=room_type,
            check_in=check_in,
            check_out=check_out,
            guests=guests,
            search_active=search_active,
        )

    @app.route("/rooms/<int:room_id>")
    def room_details(room_id: int):
        room = db.get_room_by_id(room_id)
        if not room:
            flash("The requested room could not be found.", "warning")
            return redirect(url_for("rooms"))

        check_in = request.args.get("check_in", date.today().isoformat())
        check_out = request.args.get("check_out", (date.today() + timedelta(days=1)).isoformat())
        available = None
        if request.args.get("check_in") and request.args.get("check_out"):
            _, _, err = validate_dates(check_in, check_out)
            if err:
                flash(err, "danger")
            else:
                available = db.is_room_available(room_id, check_in, check_out)

        return render_template(
            "room_details.html",
            room=room,
            check_in=check_in,
            check_out=check_out,
            available=available,
        )

    @app.route("/api/check-availability")
    def api_check_availability():
        room_id_raw = request.args.get("room_id", "")
        check_in = request.args.get("check_in", "")
        check_out = request.args.get("check_out", "")
        try:
            room_id = int(room_id_raw)
        except ValueError:
            return jsonify({"ok": False, "error": "Invalid room ID."}), 400

        d_in, d_out, err = validate_dates(check_in, check_out)
        if err:
            return jsonify({"ok": False, "error": err}), 400

        room = db.get_room_by_id(room_id)
        if not room:
            return jsonify({"ok": False, "error": "Room not found."}), 404

        available = db.is_room_available(room_id, check_in, check_out)
        nights = (d_out - d_in).days
        total = round(float(room["price_per_night"]) * nights, 2)
        return jsonify(
            {
                "ok": True,
                "available": available,
                "nights": nights,
                "price_per_night": float(room["price_per_night"]),
                "total_amount": total,
                "capacity": room["capacity"],
            }
        )

    @app.route("/booking", methods=["GET", "POST"])
    def booking():
        available_rooms = db.get_rooms(status="Available")
        selected_room_id = request.values.get("room_id", "")
        check_in = request.values.get("check_in", date.today().isoformat())
        check_out = request.values.get("check_out", (date.today() + timedelta(days=1)).isoformat())

        if request.method == "POST":
            full_name = request.form.get("full_name", "").strip()
            email = request.form.get("email", "").strip()
            phone = request.form.get("phone", "").strip()
            room_id_raw = request.form.get("room_id", "").strip()
            check_in = request.form.get("check_in", "").strip()
            check_out = request.form.get("check_out", "").strip()
            special_requests = request.form.get("special_requests", "").strip()

            errors = []
            if len(full_name) < 2:
                errors.append("Please enter your full name.")
            if not EMAIL_RE.match(email):
                errors.append("Please enter a valid email address.")
            if not PHONE_RE.match(phone):
                errors.append("Please enter a valid phone number.")

            try:
                room_id = int(room_id_raw)
            except ValueError:
                room_id = 0
                errors.append("Please select a valid room.")

            try:
                adults = int(request.form.get("adults", "1"))
                children = int(request.form.get("children", "0"))
                if adults < 1 or children < 0:
                    errors.append("Guest count must include at least 1 adult.")
            except ValueError:
                adults, children = 1, 0
                errors.append("Invalid guest count.")

            _, _, date_err = validate_dates(check_in, check_out)
            if date_err:
                errors.append(date_err)

            if errors:
                for e in errors:
                    flash(e, "danger")
                return render_template(
                    "booking.html",
                    rooms=available_rooms,
                    selected_room_id=room_id_raw,
                    check_in=check_in,
                    check_out=check_out,
                    form_data=request.form,
                ), 400

            created, err = db.create_booking(
                room_id=room_id,
                full_name=full_name,
                email=email,
                phone=phone,
                check_in=check_in,
                check_out=check_out,
                adults=adults,
                children=children,
                special_requests=special_requests,
            )
            if err:
                flash(err, "danger")
                return render_template(
                    "booking.html",
                    rooms=available_rooms,
                    selected_room_id=room_id_raw,
                    check_in=check_in,
                    check_out=check_out,
                    form_data=request.form,
                ), 409

            notifier.publish_event(
                subject=f"Heavenhive Booking Confirmed: {created['booking_id']}",
                message=(
                    f"Guest: {created['full_name']} ({created['email']})\n"
                    f"Room: {created['room_name']}\n"
                    f"Dates: {created['check_in']} to {created['check_out']}\n"
                    f"Total: INR {created['total_amount']:.2f}"
                ),
            )
            session["last_booking_id"] = created["booking_id"]
            flash("Your reservation at Heavenhive is confirmed!", "success")
            return redirect(url_for("confirmation", booking_id=created["booking_id"]))

        return render_template(
            "booking.html",
            rooms=available_rooms,
            selected_room_id=selected_room_id,
            check_in=check_in,
            check_out=check_out,
            form_data={},
        )

    @app.route("/confirmation/<booking_id>")
    def confirmation(booking_id: str):
        booking_data = db.get_booking_details(booking_id)
        if not booking_data:
            flash("Booking confirmation not found.", "warning")
            return redirect(url_for("index"))
        return render_template("confirmation.html", booking=booking_data)

    @app.route("/my-bookings", methods=["GET", "POST"])
    def my_bookings():
        booking_data = None
        searched = False
        booking_id = ""
        email = ""

        if request.method == "POST":
            action = request.form.get("action", "lookup")
            booking_id = request.form.get("booking_id", "").strip()
            email = request.form.get("email", "").strip()
            searched = True

            if not booking_id or not EMAIL_RE.match(email):
                flash("Please enter both a valid Booking ID and your registered email.", "danger")
            elif action == "cancel":
                ok, msg = db.cancel_booking_by_guest(booking_id, email)
                flash(msg, "success" if ok else "danger")
                if ok:
                    notifier.publish_event(
                        subject=f"Heavenhive Booking Cancelled: {booking_id}",
                        message=f"Reservation {booking_id} ({email}) has been cancelled by guest.",
                    )
                booking_data = db.find_booking_for_guest(booking_id, email)
            else:
                booking_data = db.find_booking_for_guest(booking_id, email)
                if not booking_data:
                    flash("No booking found matching that Booking ID and email address.", "warning")

        return render_template(
            "my_bookings.html",
            booking=booking_data,
            searched=searched,
            booking_id=booking_id,
            email=email,
        )

    # ------------------------------------------------------------------ #
    # Admin Routes
    # ------------------------------------------------------------------ #
    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if session.get("admin_logged_in"):
            return redirect(url_for("admin_dashboard"))

        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            admin = db.verify_admin(username, password)
            if admin:
                session.clear()
                session.permanent = True
                session["admin_logged_in"] = True
                session["admin_username"] = admin["username"]
                flash("Welcome back to Heavenhive Admin.", "success")
                return redirect(url_for("admin_dashboard"))
            flash("Invalid username or password.", "danger")

        return render_template("admin_login.html")

    @app.route("/admin/logout", methods=["POST"])
    def admin_logout():
        session.clear()
        flash("You have been logged out securely.", "info")
        return redirect(url_for("admin_login"))

    @app.route("/admin/dashboard")
    @admin_required
    def admin_dashboard():
        status_filter = request.args.get("status", "").strip()
        stats = db.get_dashboard_stats()
        rooms_list = db.get_rooms()
        bookings_list = db.list_bookings(status_filter=status_filter or None)
        return render_template(
            "admin_dashboard.html",
            stats=stats,
            rooms=rooms_list,
            bookings=bookings_list,
            status_filter=status_filter,
        )

    @app.route("/admin/rooms/add", methods=["POST"])
    @admin_required
    def admin_add_room():
        try:
            facilities = [f.strip() for f in request.form.get("facilities", "").split(",") if f.strip()]
            image_url = request.form.get("image_url", "/static/images/deluxe.png").strip() or "/static/images/deluxe.png"
            data = {
                "room_name": request.form.get("room_name", "").strip(),
                "room_type": request.form.get("room_type", "Deluxe Room").strip(),
                "description": request.form.get("description", "").strip(),
                "price_per_night": float(request.form.get("price_per_night", "0")),
                "capacity": int(request.form.get("capacity", "2")),
                "bed_details": request.form.get("bed_details", "1 King Bed").strip(),
                "size_sqft": int(request.form.get("size_sqft", "350")),
                "facilities": facilities,
                "image_urls": [image_url],
                "status": request.form.get("status", "Available"),
                "is_featured": bool(request.form.get("is_featured")),
            }
            if not data["room_name"] or not data["description"] or data["price_per_night"] <= 0:
                flash("Please provide a valid room name, description, and positive price.", "danger")
                return redirect(url_for("admin_dashboard"))
            db.add_room(data)
            flash(f"Room '{data['room_name']}' added successfully.", "success")
        except (ValueError, TypeError):
            flash("Invalid room details submitted. Please check numeric fields.", "danger")
        return redirect(url_for("admin_dashboard"))

    @app.route("/admin/rooms/<int:room_id>/edit", methods=["POST"])
    @admin_required
    def admin_edit_room(room_id: int):
        try:
            facilities = [f.strip() for f in request.form.get("facilities", "").split(",") if f.strip()]
            image_url = request.form.get("image_url", "/static/images/deluxe.png").strip() or "/static/images/deluxe.png"
            data = {
                "room_name": request.form.get("room_name", "").strip(),
                "room_type": request.form.get("room_type", "Deluxe Room").strip(),
                "description": request.form.get("description", "").strip(),
                "price_per_night": float(request.form.get("price_per_night", "0")),
                "capacity": int(request.form.get("capacity", "2")),
                "bed_details": request.form.get("bed_details", "1 King Bed").strip(),
                "size_sqft": int(request.form.get("size_sqft", "350")),
                "facilities": facilities,
                "image_urls": [image_url],
                "status": request.form.get("status", "Available"),
                "is_featured": bool(request.form.get("is_featured")),
            }
            if not data["room_name"] or data["price_per_night"] <= 0:
                flash("Room name and positive price are required.", "danger")
                return redirect(url_for("admin_dashboard"))
            if db.update_room(room_id, data):
                flash(f"Room '{data['room_name']}' updated.", "success")
            else:
                flash("Room not found.", "warning")
        except (ValueError, TypeError):
            flash("Invalid values provided while updating the room.", "danger")
        return redirect(url_for("admin_dashboard"))

    @app.route("/admin/rooms/<int:room_id>/delete", methods=["POST"])
    @admin_required
    def admin_delete_room(room_id: int):
        ok, msg = db.delete_room(room_id)
        flash(msg, "success" if ok else "danger")
        return redirect(url_for("admin_dashboard"))

    @app.route("/admin/bookings/<booking_id>/status", methods=["POST"])
    @admin_required
    def admin_update_booking_status(booking_id: str):
        new_status = request.form.get("status", "").strip()
        ok, msg = db.update_booking_status(booking_id, new_status)
        flash(msg, "success" if ok else "danger")
        return redirect(url_for("admin_dashboard"))

    # ------------------------------------------------------------------ #
    # Offers & Secure Razorpay Payment Endpoints
    # ------------------------------------------------------------------ #
    def calculate_price_breakdown(
        price_per_night: float,
        nights: int,
        num_rooms: int = 1,
        offer_code: str = "",
    ):
        subtotal = round(float(price_per_night) * int(nights) * max(1, int(num_rooms)), 2)
        discount = 0.0
        applied_offer = None
        if offer_code:
            offer = db.get_offer_by_code(offer_code)
            if offer and subtotal >= float(offer["min_amount"]):
                discount = round(subtotal * (float(offer["discount_percent"]) / 100.0), 2)
                applied_offer = offer["code"]
        taxable = max(0.0, subtotal - discount)
        tax_rate = float(app.config.get("TAX_RATE_PERCENT", 12.0))
        taxes = round(taxable * (tax_rate / 100.0), 2)
        total = round(taxable + taxes, 2)
        return {
            "subtotal": subtotal,
            "discount": discount,
            "applied_offer": applied_offer,
            "tax_rate": tax_rate,
            "taxes": taxes,
            "total": total,
        }

    @app.route("/api/validate-offer")
    def api_validate_offer():
        code = request.args.get("code", "").strip()
        offer = db.get_offer_by_code(code)
        if not offer:
            return jsonify({"ok": False, "error": "Invalid or inactive promo code."}), 404
        return jsonify(
            {
                "ok": True,
                "code": offer["code"],
                "title": offer["title"],
                "discount_percent": float(offer["discount_percent"]),
                "min_amount": float(offer["min_amount"]),
            }
        )

    @app.route("/api/create-razorpay-order", methods=["POST"])
    def api_create_razorpay_order():
        key_id = app.config.get("RAZORPAY_KEY_ID", "")
        key_secret = app.config.get("RAZORPAY_KEY_SECRET", "")
        if not key_id or not key_secret:
            return jsonify(
                {
                    "ok": False,
                    "error": "Razorpay keys are not configured. Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in .env / Render.",
                }
            ), 503

        payload = request.get_json(silent=True) or {}
        booking_id = str(payload.get("booking_id", "")).strip().upper()
        booking_data = db.get_booking_details(booking_id)
        if not booking_data:
            return jsonify({"ok": False, "error": "Booking not found."}), 404

        amount_paise = int(round(float(booking_data["total_amount"]) * 100))
        import razorpay  # noqa: PLC0415

        rz_client = razorpay.Client(auth=(key_id, key_secret))
        order = rz_client.order.create(
            {
                "amount": amount_paise,
                "currency": "INR",
                "receipt": booking_id,
                "notes": {"booking_id": booking_id},
            }
        )
        db.create_payment_record(
            razorpay_order_id=order["id"],
            amount=float(booking_data["total_amount"]),
            booking_id=booking_id,
        )
        return jsonify(
            {
                "ok": True,
                "order_id": order["id"],
                "amount": amount_paise,
                "currency": "INR",
                "key_id": key_id,
                "booking_id": booking_id,
            }
        )

    @app.route("/api/verify-razorpay-payment", methods=["POST"])
    def api_verify_razorpay_payment():
        key_secret = app.config.get("RAZORPAY_KEY_SECRET", "")
        if not key_secret:
            return jsonify({"ok": False, "error": "Payment gateway secret not configured."}), 503

        payload = request.get_json(silent=True) or {}
        order_id = str(payload.get("razorpay_order_id", "")).strip()
        payment_id = str(payload.get("razorpay_payment_id", "")).strip()
        signature = str(payload.get("razorpay_signature", "")).strip()
        method = str(payload.get("method", "")).strip()

        if not order_id or not payment_id or not signature:
            return jsonify({"ok": False, "error": "Missing payment verification fields."}), 400

        expected = hmac.new(
            key_secret.encode("utf-8"),
            f"{order_id}|{payment_id}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(expected, signature):
            return jsonify({"ok": False, "error": "Invalid payment signature."}), 400

        ok, msg = db.mark_payment_verified(order_id, payment_id, method=method)
        if not ok:
            return jsonify({"ok": False, "error": msg}), 409
        return jsonify({"ok": True, "message": msg})

    @app.route("/webhooks/razorpay", methods=["POST"])
    def razorpay_webhook():
        webhook_secret = app.config.get("RAZORPAY_WEBHOOK_SECRET", "")
        if not webhook_secret:
            return jsonify({"ok": False, "error": "Webhook secret not configured."}), 503

        sig = request.headers.get("X-Razorpay-Signature", "")
        raw_body = request.get_data()
        expected = hmac.new(
            webhook_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(expected, sig):
            return jsonify({"ok": False, "error": "Invalid webhook signature."}), 400

        logger.info("Verified Razorpay webhook event received.")
        return jsonify({"ok": True}), 200

    # ------------------------------------------------------------------ #
    # Error Handlers
    # ------------------------------------------------------------------ #
    @app.errorhandler(404)
    def not_found(_err):
        return render_template("base.html", error_title="404 — Page Not Found",
                               error_message="The sanctuary page you are looking for does not exist."), 404

    @app.errorhandler(500)
    def server_error(_err):
        return render_template("base.html", error_title="500 — Unexpected Error",
                               error_message="Something went wrong on our end. Please try again."), 500

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    host = os.environ.get("HOST", "0.0.0.0")
    app.run(host=host, port=port, debug=app.config["DEBUG"])
