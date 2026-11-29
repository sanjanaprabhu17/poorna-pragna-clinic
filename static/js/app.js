document.addEventListener("DOMContentLoaded", () => {
  // Enforce min=today on any date input marked with data-no-past
  const today = new Date().toISOString().split("T")[0];
  document.querySelectorAll("input[type='date'][data-no-past]").forEach((input) => {
    input.setAttribute("min", today);
  });

  // Dynamic slot loader on Booking Page
  const doctorSelect = document.getElementById("doctor_id");
  const dateInput = document.getElementById("appointment_date");
  const slotContainer = document.getElementById("slot-container");
  const slotHiddenInput = document.getElementById("time_slot");
  const slotStatus = document.getElementById("slot-status");

  async function loadSlots() {
    if (!doctorSelect || !dateInput || !slotContainer) return;
    const doctorId = doctorSelect.value;
    const apptDate = dateInput.value;
    slotHiddenInput.value = "";

    if (!doctorId || !apptDate) {
      slotContainer.innerHTML = "";
      slotStatus.textContent = "Select a doctor and date to view available time slots.";
      return;
    }

    slotStatus.textContent = "Checking doctor's schedule...";
    slotContainer.innerHTML = "";

    try {
      const res = await fetch(
        `/api/available-slots?doctor_id=${encodeURIComponent(doctorId)}&date=${encodeURIComponent(apptDate)}`
      );
      const data = await res.json();

      if (!data.available) {
        slotStatus.textContent = data.reason || "No slots available on this date.";
        slotStatus.style.color = "#b91c1c";
        return;
      }

      slotStatus.textContent = "Select an available time slot:";
      slotStatus.style.color = "#0f5c7a";

      data.slots.forEach((slot) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "slot-btn";
        btn.textContent = slot.time;
        if (slot.booked) {
          btn.disabled = true;
          btn.title = "Already booked";
        } else {
          btn.addEventListener("click", () => {
            slotContainer.querySelectorAll(".slot-btn").forEach((b) => b.classList.remove("selected"));
            btn.classList.add("selected");
            slotHiddenInput.value = slot.time;
          });
        }
        slotContainer.appendChild(btn);
      });
    } catch (err) {
      slotStatus.textContent = "Unable to load slots. Please try again.";
      slotStatus.style.color = "#b91c1c";
    }
  }

  if (doctorSelect && dateInput) {
    doctorSelect.addEventListener("change", loadSlots);
    dateInput.addEventListener("change", loadSlots);
    if (doctorSelect.value && dateInput.value) {
      loadSlots();
    }
  }
});
