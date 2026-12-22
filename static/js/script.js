// Heavenhive - Blissful Abodes | Interactive Frontend Logic

document.addEventListener("DOMContentLoaded", () => {
  // Enforce check-out > check-in across date pickers
  const checkInInputs = document.querySelectorAll('input[name="check_in"]');
  checkInInputs.forEach((inEl) => {
    const form = inEl.closest("form");
    const outEl = form ? form.querySelector('input[name="check_out"]') : null;
    if (!outEl) return;

    const syncMinCheckout = () => {
      if (!inEl.value) return;
      const d = new Date(inEl.value + "T00:00:00");
      d.setDate(d.getDate() + 1);
      const minOut = d.toISOString().split("T")[0];
      outEl.min = minOut;
      if (outEl.value && outEl.value <= inEl.value) {
        outEl.value = minOut;
      }
    };

    inEl.addEventListener("change", () => {
      syncMinCheckout();
      updateBookingEstimate();
    });
    outEl.addEventListener("change", updateBookingEstimate);
    syncMinCheckout();
  });

  // Live price & availability calculator on Booking page
  const roomSelect = document.getElementById("booking-room-id");
  const bookingCheckIn = document.getElementById("booking-check-in");
  const bookingCheckOut = document.getElementById("booking-check-out");
  const summaryBox = document.getElementById("price-summary");

  async function updateBookingEstimate() {
    if (!roomSelect || !bookingCheckIn || !bookingCheckOut || !summaryBox) return;
    const roomId = roomSelect.value;
    const checkIn = bookingCheckIn.value;
    const checkOut = bookingCheckOut.value;
    if (!roomId || !checkIn || !checkOut) return;

    try {
      const resp = await fetch(
        `/api/check-availability?room_id=${encodeURIComponent(roomId)}&check_in=${encodeURIComponent(checkIn)}&check_out=${encodeURIComponent(checkOut)}`
      );
      const data = await resp.json();
      const nightsEl = document.getElementById("summary-nights");
      const rateEl = document.getElementById("summary-rate");
      const totalEl = document.getElementById("summary-total");
      const statusEl = document.getElementById("summary-availability");

      if (!data.ok) {
        if (statusEl) {
          statusEl.className = "badge bg-danger";
          statusEl.textContent = data.error || "Invalid dates";
        }
        return;
      }

      if (nightsEl) nightsEl.textContent = `${data.nights} night${data.nights > 1 ? "s" : ""}`;
      if (rateEl) rateEl.textContent = `₹${Number(data.price_per_night).toLocaleString("en-IN")}`;
      if (totalEl) totalEl.textContent = `₹${Number(data.total_amount).toLocaleString("en-IN")}`;
      if (statusEl) {
        statusEl.className = data.available ? "badge bg-success" : "badge bg-danger";
        statusEl.textContent = data.available ? "Available for selected dates" : "Unavailable for selected dates";
      }
    } catch (err) {
      console.error("Availability check failed:", err);
    }
  }

  if (roomSelect) {
    roomSelect.addEventListener("change", updateBookingEstimate);
    updateBookingEstimate();
  }
});
