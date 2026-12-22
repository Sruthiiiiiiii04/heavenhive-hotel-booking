"""Automated pytest suite for Heavenhive - Blissful Abodes."""

import os
import tempfile
from datetime import date, timedelta

import pytest

from app import create_app
from config import TestConfig


@pytest.fixture
def app():
    fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)

    class LocalTestConfig(TestConfig):
        SQLITE_DB_PATH = db_path
        ADMIN_USERNAME = "admin"
        ADMIN_PASSWORD = "TestPassword123!"

    flask_app = create_app(LocalTestConfig)
    yield flask_app

    if os.path.exists(db_path):
        try:
            os.remove(db_path)
        except OSError:
            pass


@pytest.fixture
def client(app):
    return app.test_client()


def test_homepage_and_rooms(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"HEAVENHIVE" in resp.data
    assert b"Your Perfect Stay" in resp.data

    rooms_resp = client.get("/rooms")
    assert rooms_resp.status_code == 200
    assert b"Deluxe Sanctuary Room" in rooms_resp.data
    assert b"Heavenhive Luxury Suite" in rooms_resp.data


def test_room_details_and_availability_api(client):
    resp = client.get("/rooms/1")
    assert resp.status_code == 200
    assert b"Deluxe Sanctuary Room" in resp.data

    ci = (date.today() + timedelta(days=5)).isoformat()
    co = (date.today() + timedelta(days=8)).isoformat()
    api_resp = client.get(f"/api/check-availability?room_id=1&check_in={ci}&check_out={co}")
    data = api_resp.get_json()
    assert api_resp.status_code == 200
    assert data["ok"] is True
    assert data["available"] is True
    assert data["nights"] == 3
    assert data["total_amount"] == 13500.0


def test_booking_creation_double_booking_and_cancellation(client):
    ci = (date.today() + timedelta(days=10)).isoformat()
    co = (date.today() + timedelta(days=12)).isoformat()

    # Create first booking
    resp = client.post(
        "/booking",
        data={
            "full_name": "Aarav Sharma",
            "email": "aarav@example.com",
            "phone": "+91 9876543210",
            "room_id": "1",
            "check_in": ci,
            "check_out": co,
            "adults": "2",
            "children": "0",
            "special_requests": "Quiet floor please",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Thank You, Aarav Sharma!" in resp.data

    # Attempt overlapping double booking on the same room and dates
    conflict = client.post(
        "/booking",
        data={
            "full_name": "Priya Nair",
            "email": "priya@example.com",
            "phone": "+91 9123456789",
            "room_id": "1",
            "check_in": ci,
            "check_out": co,
            "adults": "2",
            "children": "0",
        },
    )
    assert conflict.status_code == 409
    assert b"already reserved" in conflict.data

    # Verify booking appears in DB via availability API returning available=False
    api_resp = client.get(f"/api/check-availability?room_id=1&check_in={ci}&check_out={co}")
    assert api_resp.get_json()["available"] is False


def test_booking_lookup_and_cancel(app, client):
    ci = (date.today() + timedelta(days=20)).isoformat()
    co = (date.today() + timedelta(days=22)).isoformat()
    booking, err = app.extensions["db"].create_booking(
        room_id=2,
        full_name="Meera Patel",
        email="meera@example.com",
        phone="9876543210",
        check_in=ci,
        check_out=co,
        adults=2,
    )
    assert err is None
    bid = booking["booking_id"]

    # Wrong email should not disclose booking
    miss = client.post(
        "/my-bookings",
        data={"action": "lookup", "booking_id": bid, "email": "wrong@example.com"},
    )
    assert b"No booking found" in miss.data

    # Correct email finds booking
    hit = client.post(
        "/my-bookings",
        data={"action": "lookup", "booking_id": bid, "email": "meera@example.com"},
    )
    assert bid.encode() in hit.data

    # Cancel booking
    cancel = client.post(
        "/my-bookings",
        data={"action": "cancel", "booking_id": bid, "email": "meera@example.com"},
    )
    assert b"has been cancelled" in cancel.data
    assert app.extensions["db"].get_booking_details(bid)["booking_status"] == "Cancelled"


def test_invalid_booking_input(client):
    resp = client.post(
        "/booking",
        data={
            "full_name": "A",
            "email": "not-an-email",
            "phone": "12",
            "room_id": "1",
            "check_in": date.today().isoformat(),
            "check_out": date.today().isoformat(),
            "adults": "1",
        },
    )
    assert resp.status_code == 400


def test_admin_auth_and_room_management(client):
    # Protected route redirects when unauthenticated
    anon = client.get("/admin/dashboard")
    assert anon.status_code == 302

    # Invalid login rejected
    bad = client.post(
        "/admin/login",
        data={"username": "admin", "password": "wrong"},
    )
    assert b"Invalid username or password" in bad.data

    # Valid login succeeds
    ok = client.post(
        "/admin/login",
        data={"username": "admin", "password": "TestPassword123!"},
        follow_redirects=True,
    )
    assert ok.status_code == 200
    assert b"Heavenhive Admin Dashboard" in ok.data

    # Add a room
    add_resp = client.post(
        "/admin/rooms/add",
        data={
            "room_name": "Royal Courtyard Villa",
            "room_type": "Luxury Suite",
            "price_per_night": "18500",
            "capacity": "4",
            "bed_details": "2 King Beds",
            "size_sqft": "1100",
            "description": "A serene private villa with courtyard access.",
            "facilities": "Private Pool, Butler Service, Wi-Fi",
            "status": "Available",
            "image_url": "/static/images/luxury.png",
        },
        follow_redirects=True,
    )
    assert add_resp.status_code == 200
    assert b"Royal Courtyard Villa" in add_resp.data


def test_offer_validation_and_razorpay_signature_verification(app, client):
    import hashlib
    import hmac

    # Offer API returns seeded WELCOME10 promo
    offer_resp = client.get("/api/validate-offer?code=WELCOME10")
    assert offer_resp.status_code == 200
    assert offer_resp.get_json()["discount_percent"] == 10.0

    # Invalid offer returns 404
    bad_offer = client.get("/api/validate-offer?code=NOPE")
    assert bad_offer.status_code == 404

    # Configure test secret (not a real credential)
    app.config["RAZORPAY_KEY_SECRET"] = "unit_test_secret"
    app.extensions["db"].create_payment_record(
        razorpay_order_id="order_test_123",
        amount=9000.0,
        booking_id="HH-TEST-001",
    )

    # Wrong signature rejected
    bad_sig = client.post(
        "/api/verify-razorpay-payment",
        json={
            "razorpay_order_id": "order_test_123",
            "razorpay_payment_id": "pay_test_456",
            "razorpay_signature": "invalid",
        },
    )
    assert bad_sig.status_code == 400

    # Valid HMAC signature accepted
    valid_sig = hmac.new(
        b"unit_test_secret",
        b"order_test_123|pay_test_456",
        hashlib.sha256,
    ).hexdigest()
    ok_resp = client.post(
        "/api/verify-razorpay-payment",
        json={
            "razorpay_order_id": "order_test_123",
            "razorpay_payment_id": "pay_test_456",
            "razorpay_signature": valid_sig,
            "method": "upi",
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.get_json()["ok"] is True

    # Duplicate verification rejected (prevents double processing)
    dup_resp = client.post(
        "/api/verify-razorpay-payment",
        json={
            "razorpay_order_id": "order_test_123",
            "razorpay_payment_id": "pay_test_456",
            "razorpay_signature": valid_sig,
        },
    )
    assert dup_resp.status_code == 409
