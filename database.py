"""Database layer for Heavenhive - Blissful Abodes.

Uses SQLite for local development with WAL mode and IMMEDIATE transactions
to prevent overlapping / concurrent double bookings.
"""

import json
import logging
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, date
from typing import Any, Dict, List, Optional, Tuple

from werkzeug.security import check_password_hash, generate_password_hash

logger = logging.getLogger(__name__)


SAMPLE_ROOMS = [
    {
        "room_name": "Deluxe Sanctuary Room",
        "room_type": "Deluxe Room",
        "description": (
            "A serene haven designed with warm ivory linens, handcrafted teak accents, "
            "and soft ambient lighting. Ideal for solo travelers or couples seeking "
            "refined comfort and restful nights."
        ),
        "price_per_night": 4500.0,
        "capacity": 2,
        "bed_details": "1 King Bed",
        "size_sqft": 340,
        "facilities": [
            "High-Speed Wi-Fi",
            "Rain Shower",
            "Smart TV",
            "Artisan Tea & Coffee Bar",
            "Air Conditioning",
            "24/7 Room Service",
        ],
        "image_urls": ["/static/images/deluxe.png"],
        "status": "Available",
        "is_featured": 1,
    },
    {
        "room_name": "Premium Garden Room",
        "room_type": "Premium Room",
        "description": (
            "Overlooking tranquil landscaped courtyards, the Premium Room pairs timeless "
            "champagne-gold details with a private reading nook and spacious marble bath "
            "for an elevated boutique stay."
        ),
        "price_per_night": 6800.0,
        "capacity": 3,
        "bed_details": "1 King Bed + Daybed",
        "size_sqft": 440,
        "facilities": [
            "High-Speed Wi-Fi",
            "Private Balcony",
            "Marble Bathroom",
            "Mini Bar",
            "Smart TV",
            "Complimentary Breakfast",
        ],
        "image_urls": ["/static/images/premium.png"],
        "status": "Available",
        "is_featured": 1,
    },
    {
        "room_name": "Executive Heritage Suite",
        "room_type": "Executive Suite",
        "description": (
            "Thoughtfully curated with a separate living lounge, bespoke dining corner, "
            "and deep soaking tub. Designed for discerning guests who appreciate quiet "
            "luxury and generous space."
        ),
        "price_per_night": 9800.0,
        "capacity": 4,
        "bed_details": "1 King Bed + Sofa Lounge",
        "size_sqft": 640,
        "facilities": [
            "Separate Living Room",
            "Deep Soaking Tub",
            "Executive Lounge Access",
            "Complimentary Breakfast",
            "High-Speed Wi-Fi",
            "Concierge Service",
        ],
        "image_urls": ["/static/images/executive.png"],
        "status": "Available",
        "is_featured": 1,
    },
    {
        "room_name": "Heavenhive Luxury Suite",
        "room_type": "Luxury Suite",
        "description": (
            "Our signature abode featuring panoramic windows, curated art pieces, a private "
            "terrace, and personalized butler hospitality. An unforgettable escape crafted "
            "for celebrations and restorative retreats."
        ),
        "price_per_night": 14500.0,
        "capacity": 4,
        "bed_details": "1 Super King Bed + Lounge",
        "size_sqft": 880,
        "facilities": [
            "Panoramic Private Terrace",
            "Butler Service",
            "Freestanding Bathtub",
            "Complimentary Airport Transfer",
            "All-Day Breakfast & High Tea",
            "Private Dining",
        ],
        "image_urls": ["/static/images/luxury.png"],
        "status": "Available",
        "is_featured": 1,
    },
]


class Database:
    """Database repository supporting SQLite (local) and PostgreSQL (DATABASE_URL).

    On Vercel's read-only serverless filesystem, set DATABASE_URL to a persistent
    PostgreSQL database (e.g. Neon, Supabase, or Vercel Postgres). If DATABASE_URL
    is not set on Vercel, SQLite falls back to /tmp/heavenhive.db (ephemeral).
    """

    def __init__(self, db_path: str, database_url: str = ""):
        self.database_url = (database_url or "").strip()
        if self.database_url.startswith("postgres://"):
            self.database_url = self.database_url.replace("postgres://", "postgresql://", 1)
        self.is_postgres = bool(self.database_url)
        self.db_path = db_path

        if not self.is_postgres:
            db_dir = os.path.dirname(db_path)
            if db_dir:
                try:
                    os.makedirs(db_dir, exist_ok=True)
                except OSError as exc:
                    # Fallback for read-only serverless filesystems such as Vercel (/var/task)
                    logger.warning(
                        "Cannot create directory %s (%s). Falling back to /tmp/heavenhive.db",
                        db_dir,
                        exc,
                    )
                    self.db_path = os.path.join("/tmp", os.path.basename(db_path) or "heavenhive.db")

    def _ph(self) -> str:
        """Parameter placeholder for the active DB driver."""
        return "%s" if self.is_postgres else "?"

    def _adapt_sql(self, query: str) -> str:
        """Convert SQLite '?' placeholders to PostgreSQL '%s' when needed."""
        return query.replace("?", "%s") if self.is_postgres else query

    def _connect(self):
        if self.is_postgres:
            import psycopg2  # noqa: PLC0415
            import psycopg2.extras  # noqa: PLC0415

            conn = psycopg2.connect(self.database_url, cursor_factory=psycopg2.extras.RealDictCursor)
            conn.autocommit = True
            return conn
        conn = sqlite3.connect(self.db_path, timeout=15.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def _execute(self, conn, query: str, params=()):
        sql = self._adapt_sql(query)
        if self.is_postgres:
            cur = conn.cursor()
            cur.execute(sql, params)
            return cur
        return conn.execute(sql, params)

    @contextmanager
    def connection(self):
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    @staticmethod
    def _deserialize_room(row: Any) -> Dict[str, Any]:
        room = dict(row)
        try:
            room["facilities"] = json.loads(room.get("facilities") or "[]")
        except (TypeError, ValueError):
            room["facilities"] = []
        try:
            room["image_urls"] = json.loads(room.get("image_urls") or "[]")
        except (TypeError, ValueError):
            room["image_urls"] = []
        return room

    def init_db(self, admin_username: str = "admin", admin_password: str = "Heavenhive@2026") -> None:
        """Create schema and seed initial demo rooms and default admin account."""
        pk_auto = "SERIAL PRIMARY KEY" if self.is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
        with self.connection() as conn:
            self._execute(
                conn,
                f"""
                CREATE TABLE IF NOT EXISTS rooms (
                    room_id {pk_auto},
                    room_name TEXT NOT NULL,
                    room_type TEXT NOT NULL,
                    description TEXT NOT NULL,
                    price_per_night DOUBLE PRECISION NOT NULL CHECK(price_per_night > 0),
                    capacity INTEGER NOT NULL CHECK(capacity >= 1),
                    bed_details TEXT NOT NULL DEFAULT '1 King Bed',
                    size_sqft INTEGER NOT NULL DEFAULT 350,
                    facilities TEXT NOT NULL DEFAULT '[]',
                    image_urls TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'Available'
                        CHECK(status IN ('Available', 'Maintenance', 'Unavailable')),
                    is_featured INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """,
            )
            self._execute(
                conn,
                f"""
                CREATE TABLE IF NOT EXISTS guests (
                    guest_id {pk_auto},
                    full_name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    phone TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """,
            )
            self._execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS bookings (
                    booking_id TEXT PRIMARY KEY,
                    guest_id INTEGER NOT NULL,
                    room_id INTEGER NOT NULL,
                    check_in TEXT NOT NULL,
                    check_out TEXT NOT NULL,
                    number_of_adults INTEGER NOT NULL CHECK(number_of_adults >= 1),
                    number_of_children INTEGER NOT NULL DEFAULT 0 CHECK(number_of_children >= 0),
                    special_requests TEXT DEFAULT '',
                    price_per_night DOUBLE PRECISION NOT NULL,
                    nights INTEGER NOT NULL CHECK(nights >= 1),
                    total_amount DOUBLE PRECISION NOT NULL CHECK(total_amount >= 0),
                    booking_status TEXT NOT NULL DEFAULT 'Confirmed'
                        CHECK(booking_status IN ('Confirmed', 'Pending', 'Cancelled', 'Completed')),
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (guest_id) REFERENCES guests(guest_id) ON DELETE RESTRICT,
                    FOREIGN KEY (room_id) REFERENCES rooms(room_id) ON DELETE RESTRICT
                )
                """,
            )
            self._execute(
                conn,
                f"""
                CREATE TABLE IF NOT EXISTS admins (
                    admin_id {pk_auto},
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """,
            )
            self._execute(
                conn,
                """
                CREATE INDEX IF NOT EXISTS idx_bookings_room_dates
                ON bookings(room_id, check_in, check_out, booking_status)
                """,
            )
            self._execute(
                conn,
                """
                CREATE INDEX IF NOT EXISTS idx_guests_email
                ON guests(email)
                """,
            )

            # Seed sample rooms only when table is empty
            count_row = self._execute(conn, "SELECT COUNT(*) AS cnt FROM rooms").fetchone()
            count = count_row["cnt"] if isinstance(count_row, dict) else count_row[0]
            if count == 0:
                now = datetime.utcnow().isoformat()
                for r in SAMPLE_ROOMS:
                    self._execute(
                        conn,
                        """
                        INSERT INTO rooms (
                            room_name, room_type, description, price_per_night,
                            capacity, bed_details, size_sqft, facilities,
                            image_urls, status, is_featured, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            r["room_name"],
                            r["room_type"],
                            r["description"],
                            r["price_per_night"],
                            r["capacity"],
                            r["bed_details"],
                            r["size_sqft"],
                            json.dumps(r["facilities"]),
                            json.dumps(r["image_urls"]),
                            r["status"],
                            r["is_featured"],
                            now,
                        ),
                    )
                logger.info("Seeded %d sample rooms.", len(SAMPLE_ROOMS))

            # Seed default admin only when table is empty
            admin_row = self._execute(conn, "SELECT COUNT(*) AS cnt FROM admins").fetchone()
            admin_count = admin_row["cnt"] if isinstance(admin_row, dict) else admin_row[0]
            if admin_count == 0:
                self._execute(
                    conn,
                    "INSERT INTO admins (username, password_hash, created_at) VALUES (?, ?, ?)",
                    (
                        admin_username,
                        generate_password_hash(admin_password),
                        datetime.utcnow().isoformat(),
                    ),
                )
                logger.info("Seeded default admin account: %s", admin_username)

            # Offers table (promotional / first-time guest discounts)
            self._execute(
                conn,
                f"""
                CREATE TABLE IF NOT EXISTS offers (
                    offer_id {pk_auto},
                    code TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    discount_percent DOUBLE PRECISION NOT NULL CHECK(discount_percent >= 0 AND discount_percent <= 80),
                    min_amount DOUBLE PRECISION NOT NULL DEFAULT 0,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                )
                """,
            )
            offer_count = self._scalar(conn, "SELECT COUNT(*) FROM offers") or 0
            if int(offer_count) == 0:
                self._execute(
                    conn,
                    """
                    INSERT INTO offers (code, title, discount_percent, min_amount, active, created_at)
                    VALUES (?, ?, ?, ?, 1, ?)
                    """,
                    ("WELCOME10", "First-Time Guest Welcome Offer (10% Off)", 10.0, 2000.0, datetime.utcnow().isoformat()),
                )

            # Payments table (never stores raw card numbers, CVV, or UPI PINs)
            self._execute(
                conn,
                f"""
                CREATE TABLE IF NOT EXISTS payments (
                    payment_row_id {pk_auto},
                    booking_id TEXT,
                    razorpay_order_id TEXT NOT NULL UNIQUE,
                    razorpay_payment_id TEXT,
                    amount DOUBLE PRECISION NOT NULL CHECK(amount >= 0),
                    currency TEXT NOT NULL DEFAULT 'INR',
                    method TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'Created'
                        CHECK(status IN ('Created', 'Pending', 'Verified', 'Failed', 'Refunded')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """,
            )

    def _scalar(self, conn, query: str, params=()):
        """Execute a query returning a single scalar value on SQLite or PostgreSQL."""
        row = self._execute(conn, query, params).fetchone()
        if row is None:
            return None
        if isinstance(row, dict):
            return next(iter(row.values()))
        return row[0]

    # ------------------------------------------------------------------ #
    # Admin methods
    # ------------------------------------------------------------------ #
    def verify_admin(self, username: str, password: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = self._execute(
                conn,
                "SELECT admin_id, username, password_hash FROM admins WHERE username = ?",
                (username.strip(),),
            ).fetchone()
            if row and check_password_hash(row["password_hash"], password):
                return {"admin_id": row["admin_id"], "username": row["username"]}
            return None

    # ------------------------------------------------------------------ #
    # Room methods
    # ------------------------------------------------------------------ #
    def get_rooms(
        self,
        featured_only: bool = False,
        room_type: Optional[str] = None,
        status: Optional[str] = None,
        min_capacity: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        query = "SELECT * FROM rooms WHERE 1=1"
        params: List[Any] = []
        if featured_only:
            query += " AND is_featured = 1"
        if room_type:
            query += " AND room_type = ?"
            params.append(room_type)
        if status:
            query += " AND status = ?"
            params.append(status)
        if min_capacity is not None:
            query += " AND capacity >= ?"
            params.append(int(min_capacity))
        query += " ORDER BY price_per_night ASC"

        with self.connection() as conn:
            rows = self._execute(conn, query, params).fetchall()
            return [self._deserialize_room(r) for r in rows]

    def get_room_by_id(self, room_id: int) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = self._execute(conn, "SELECT * FROM rooms WHERE room_id = ?", (room_id,)).fetchone()
            return self._deserialize_room(row) if row else None

    def get_available_rooms(
        self,
        check_in: str,
        check_out: str,
        guests: int = 1,
        room_type: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Return rooms with no overlapping non-cancelled bookings for the dates."""
        query = """
            SELECT r.* FROM rooms r
            WHERE r.status = 'Available'
              AND r.capacity >= ?
              AND NOT EXISTS (
                  SELECT 1 FROM bookings b
                  WHERE b.room_id = r.room_id
                    AND b.booking_status IN ('Confirmed', 'Pending')
                    AND b.check_in < ?
                    AND b.check_out > ?
              )
        """
        params: List[Any] = [int(guests), check_out, check_in]
        if room_type:
            query += " AND r.room_type = ?"
            params.append(room_type)
        query += " ORDER BY r.price_per_night ASC"

        with self.connection() as conn:
            rows = self._execute(conn, query, params).fetchall()
            return [self._deserialize_room(r) for r in rows]

    def is_room_available(self, room_id: int, check_in: str, check_out: str) -> bool:
        with self.connection() as conn:
            room = self._execute(
                conn, "SELECT status FROM rooms WHERE room_id = ?", (room_id,)
            ).fetchone()
            if not room or room["status"] != "Available":
                return False
            conflict = self._scalar(
                conn,
                """
                SELECT COUNT(*) FROM bookings
                WHERE room_id = ?
                  AND booking_status IN ('Confirmed', 'Pending')
                  AND check_in < ?
                  AND check_out > ?
                """,
                (room_id, check_out, check_in),
            )
            return int(conflict or 0) == 0

    def add_room(self, data: Dict[str, Any]) -> int:
        now = datetime.utcnow().isoformat()
        returning = " RETURNING room_id" if self.is_postgres else ""
        with self.connection() as conn:
            cur = self._execute(
                conn,
                f"""
                INSERT INTO rooms (
                    room_name, room_type, description, price_per_night,
                    capacity, bed_details, size_sqft, facilities,
                    image_urls, status, is_featured, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?){returning}
                """,
                (
                    data["room_name"],
                    data["room_type"],
                    data["description"],
                    float(data["price_per_night"]),
                    int(data["capacity"]),
                    data.get("bed_details", "1 King Bed"),
                    int(data.get("size_sqft", 350)),
                    json.dumps(data.get("facilities", [])),
                    json.dumps(data.get("image_urls", ["/static/images/deluxe.png"])),
                    data.get("status", "Available"),
                    int(bool(data.get("is_featured", False))),
                    now,
                ),
            )
            if self.is_postgres:
                row = cur.fetchone()
                return int(row["room_id"])
            return int(cur.lastrowid)

    def update_room(self, room_id: int, data: Dict[str, Any]) -> bool:
        with self.connection() as conn:
            cur = self._execute(
                conn,
                """
                UPDATE rooms SET
                    room_name = ?,
                    room_type = ?,
                    description = ?,
                    price_per_night = ?,
                    capacity = ?,
                    bed_details = ?,
                    size_sqft = ?,
                    facilities = ?,
                    image_urls = ?,
                    status = ?,
                    is_featured = ?
                WHERE room_id = ?
                """,
                (
                    data["room_name"],
                    data["room_type"],
                    data["description"],
                    float(data["price_per_night"]),
                    int(data["capacity"]),
                    data.get("bed_details", "1 King Bed"),
                    int(data.get("size_sqft", 350)),
                    json.dumps(data.get("facilities", [])),
                    json.dumps(data.get("image_urls", ["/static/images/deluxe.png"])),
                    data.get("status", "Available"),
                    int(bool(data.get("is_featured", False))),
                    int(room_id),
                ),
            )
            return cur.rowcount > 0

    def delete_room(self, room_id: int) -> Tuple[bool, str]:
        with self.connection() as conn:
            active = int(
                self._scalar(
                    conn,
                    """
                    SELECT COUNT(*) FROM bookings
                    WHERE room_id = ? AND booking_status IN ('Confirmed', 'Pending')
                    """,
                    (room_id,),
                )
                or 0
            )
            if active > 0:
                return False, "Cannot delete a room that has active reservations."
            any_bookings = int(
                self._scalar(
                    conn, "SELECT COUNT(*) FROM bookings WHERE room_id = ?", (room_id,)
                )
                or 0
            )
            if any_bookings > 0:
                self._execute(
                    conn,
                    "UPDATE rooms SET status = 'Unavailable' WHERE room_id = ?",
                    (room_id,),
                )
                return True, "Room has historical bookings, so it was marked Unavailable instead of deleted."
            cur = self._execute(conn, "DELETE FROM rooms WHERE room_id = ?", (room_id,))
            return (cur.rowcount > 0), "Room deleted successfully."

    # ------------------------------------------------------------------ #
    # Booking methods (atomic double-booking prevention)
    # ------------------------------------------------------------------ #
    def create_booking(
        self,
        room_id: int,
        full_name: str,
        email: str,
        phone: str,
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        special_requests: str = "",
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """Atomically validate, price, and insert a reservation."""
        email_norm = email.strip().lower()
        d_in = date.fromisoformat(check_in)
        d_out = date.fromisoformat(check_out)
        nights = (d_out - d_in).days
        if nights < 1:
            return None, "Check-out date must be after check-in date."

        with self.connection() as conn:
            try:
                if self.is_postgres:
                    conn.autocommit = False
                    self._execute(conn, "BEGIN;")
                    room = self._execute(
                        conn,
                        "SELECT * FROM rooms WHERE room_id = ? FOR UPDATE",
                        (int(room_id),),
                    ).fetchone()
                else:
                    self._execute(conn, "BEGIN IMMEDIATE;")
                    room = self._execute(
                        conn, "SELECT * FROM rooms WHERE room_id = ?", (int(room_id),)
                    ).fetchone()

                if not room:
                    self._execute(conn, "ROLLBACK;")
                    return None, "Selected room was not found."
                if room["status"] != "Available":
                    self._execute(conn, "ROLLBACK;")
                    return None, "This room is currently unavailable for booking."
                if adults + children > room["capacity"]:
                    self._execute(conn, "ROLLBACK;")
                    return None, f"Selected room accommodates up to {room['capacity']} guests."

                # Check overlapping bookings inside the write lock
                conflict = int(
                    self._scalar(
                        conn,
                        """
                        SELECT COUNT(*) FROM bookings
                        WHERE room_id = ?
                          AND booking_status IN ('Confirmed', 'Pending')
                          AND check_in < ?
                          AND check_out > ?
                        """,
                        (int(room_id), check_out, check_in),
                    )
                    or 0
                )
                if conflict > 0:
                    self._execute(conn, "ROLLBACK;")
                    return None, "Sorry, this room is already reserved for the selected dates."

                # Upsert guest by email
                now = datetime.utcnow().isoformat()
                guest_row = self._execute(
                    conn, "SELECT guest_id FROM guests WHERE email = ?", (email_norm,)
                ).fetchone()
                if guest_row:
                    guest_id = guest_row["guest_id"]
                    self._execute(
                        conn,
                        "UPDATE guests SET full_name = ?, phone = ? WHERE guest_id = ?",
                        (full_name.strip(), phone.strip(), guest_id),
                    )
                else:
                    returning = " RETURNING guest_id" if self.is_postgres else ""
                    cur = self._execute(
                        conn,
                        f"INSERT INTO guests (full_name, email, phone, created_at) VALUES (?, ?, ?, ?){returning}",
                        (full_name.strip(), email_norm, phone.strip(), now),
                    )
                    guest_id = cur.fetchone()["guest_id"] if self.is_postgres else cur.lastrowid

                # Server-side price calculation (never trust client totals)
                price_per_night = float(room["price_per_night"])
                total_amount = round(price_per_night * nights, 2)
                booking_id = f"HH-{datetime.utcnow().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"

                self._execute(
                    conn,
                    """
                    INSERT INTO bookings (
                        booking_id, guest_id, room_id, check_in, check_out,
                        number_of_adults, number_of_children, special_requests,
                        price_per_night, nights, total_amount, booking_status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Confirmed', ?)
                    """,
                    (
                        booking_id,
                        guest_id,
                        int(room_id),
                        check_in,
                        check_out,
                        int(adults),
                        int(children),
                        special_requests.strip(),
                        price_per_night,
                        nights,
                        total_amount,
                        now,
                    ),
                )
                self._execute(conn, "COMMIT;")
                if self.is_postgres:
                    conn.autocommit = True

                booking = self.get_booking_details(booking_id)
                return booking, None
            except Exception as exc:
                try:
                    self._execute(conn, "ROLLBACK;")
                except Exception:
                    pass
                logger.exception("Error creating booking: %s", exc)
                return None, "An unexpected error occurred while creating your reservation."

    def get_booking_details(self, booking_id: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = self._execute(
                conn,
                """
                SELECT b.*, g.full_name, g.email, g.phone,
                       r.room_name, r.room_type, r.image_urls, r.bed_details
                FROM bookings b
                JOIN guests g ON b.guest_id = g.guest_id
                JOIN rooms r ON b.room_id = r.room_id
                WHERE b.booking_id = ?
                """,
                (booking_id.strip().upper(),),
            ).fetchone()
            if not row:
                return None
            data = dict(row)
            try:
                data["image_urls"] = json.loads(data.get("image_urls") or "[]")
            except (TypeError, ValueError):
                data["image_urls"] = []
            return data

    def find_booking_for_guest(self, booking_id: str, email: str) -> Optional[Dict[str, Any]]:
        """Look up a reservation requiring both Booking ID and registered email."""
        with self.connection() as conn:
            row = self._execute(
                conn,
                """
                SELECT b.*, g.full_name, g.email, g.phone,
                       r.room_name, r.room_type, r.image_urls, r.bed_details
                FROM bookings b
                JOIN guests g ON b.guest_id = g.guest_id
                JOIN rooms r ON b.room_id = r.room_id
                WHERE UPPER(b.booking_id) = ? AND LOWER(g.email) = ?
                """,
                (booking_id.strip().upper(), email.strip().lower()),
            ).fetchone()
            if not row:
                return None
            data = dict(row)
            try:
                data["image_urls"] = json.loads(data.get("image_urls") or "[]")
            except (TypeError, ValueError):
                data["image_urls"] = []
            return data

    def cancel_booking_by_guest(self, booking_id: str, email: str) -> Tuple[bool, str]:
        booking = self.find_booking_for_guest(booking_id, email)
        if not booking:
            return False, "No matching booking found for that Booking ID and email."
        if booking["booking_status"] == "Cancelled":
            return False, "This reservation is already cancelled."
        if booking["booking_status"] == "Completed":
            return False, "Completed stays cannot be cancelled."
        with self.connection() as conn:
            self._execute(
                conn,
                "UPDATE bookings SET booking_status = 'Cancelled' WHERE booking_id = ?",
                (booking["booking_id"],),
            )
        return True, f"Reservation {booking['booking_id']} has been cancelled."

    def list_bookings(self, status_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        query = """
            SELECT b.*, g.full_name, g.email, g.phone,
                   r.room_name, r.room_type
            FROM bookings b
            JOIN guests g ON b.guest_id = g.guest_id
            JOIN rooms r ON b.room_id = r.room_id
        """
        params: List[Any] = []
        if status_filter:
            query += " WHERE b.booking_status = ?"
            params.append(status_filter)
        query += " ORDER BY b.created_at DESC"
        with self.connection() as conn:
            rows = self._execute(conn, query, params).fetchall()
            return [dict(r) for r in rows]

    def update_booking_status(self, booking_id: str, new_status: str) -> Tuple[bool, str]:
        if new_status not in ("Confirmed", "Pending", "Cancelled", "Completed"):
            return False, "Invalid booking status."
        with self.connection() as conn:
            cur = self._execute(
                conn,
                "UPDATE bookings SET booking_status = ? WHERE booking_id = ?",
                (new_status, booking_id.strip().upper()),
            )
            if cur.rowcount == 0:
                return False, "Booking not found."
            return True, f"Booking {booking_id} updated to {new_status}."

    def get_dashboard_stats(self) -> Dict[str, Any]:
        with self.connection() as conn:
            total_rooms = int(self._scalar(conn, "SELECT COUNT(*) FROM rooms") or 0)
            total_bookings = int(self._scalar(conn, "SELECT COUNT(*) FROM bookings") or 0)
            confirmed = int(
                self._scalar(conn, "SELECT COUNT(*) FROM bookings WHERE booking_status = 'Confirmed'") or 0
            )
            pending = int(
                self._scalar(conn, "SELECT COUNT(*) FROM bookings WHERE booking_status = 'Pending'") or 0
            )
            cancelled = int(
                self._scalar(conn, "SELECT COUNT(*) FROM bookings WHERE booking_status = 'Cancelled'") or 0
            )
            revenue = self._scalar(
                conn,
                "SELECT COALESCE(SUM(total_amount), 0) FROM bookings WHERE booking_status IN ('Confirmed', 'Completed')",
            )
            return {
                "total_rooms": total_rooms,
                "total_bookings": total_bookings,
                "confirmed_bookings": confirmed,
                "pending_bookings": pending,
                "cancelled_bookings": cancelled,
                "total_revenue": float(revenue or 0),
            }

    # ------------------------------------------------------------------ #
    # Offers & Payment methods (Razorpay)
    # ------------------------------------------------------------------ #
    def get_offer_by_code(self, code: str) -> Optional[Dict[str, Any]]:
        if not code:
            return None
        with self.connection() as conn:
            row = self._execute(
                conn,
                "SELECT * FROM offers WHERE UPPER(code) = ? AND active = 1",
                (code.strip().upper(),),
            ).fetchone()
            return dict(row) if row else None

    def list_offers(self) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = self._execute(conn, "SELECT * FROM offers ORDER BY offer_id DESC").fetchall()
            return [dict(r) for r in rows]

    def create_payment_record(
        self,
        razorpay_order_id: str,
        amount: float,
        booking_id: Optional[str] = None,
        currency: str = "INR",
    ) -> None:
        now = datetime.utcnow().isoformat()
        with self.connection() as conn:
            self._execute(
                conn,
                """
                INSERT INTO payments (
                    booking_id, razorpay_order_id, amount, currency, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'Created', ?, ?)
                """,
                (booking_id, razorpay_order_id, float(amount), currency, now, now),
            )

    def get_payment_by_order_id(self, order_id: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = self._execute(
                conn,
                "SELECT * FROM payments WHERE razorpay_order_id = ?",
                (order_id.strip(),),
            ).fetchone()
            return dict(row) if row else None

    def mark_payment_verified(
        self, order_id: str, payment_id: str, method: str = ""
    ) -> Tuple[bool, str]:
        """Mark a payment Verified exactly once (prevents duplicate processing)."""
        now = datetime.utcnow().isoformat()
        with self.connection() as conn:
            existing = self._execute(
                conn,
                "SELECT status FROM payments WHERE razorpay_order_id = ?",
                (order_id.strip(),),
            ).fetchone()
            if not existing:
                return False, "Payment order not found."
            if existing["status"] == "Verified":
                return False, "Payment has already been verified."
            self._execute(
                conn,
                """
                UPDATE payments
                SET razorpay_payment_id = ?, method = ?, status = 'Verified', updated_at = ?
                WHERE razorpay_order_id = ?
                """,
                (payment_id.strip(), method.strip(), now, order_id.strip()),
            )
            return True, "Payment verified successfully."
