document.addEventListener("DOMContentLoaded", () => {
  // Sticky navbar shadow on scroll
  const navbar = document.querySelector(".navbar");
  if (navbar) {
    window.addEventListener("scroll", () => {
      navbar.classList.toggle("scrolled", window.scrollY > 12);
    }, { passive: true });
  }

  // Staggered scroll-reveal for specialist cards
  const cards = Array.from(document.querySelectorAll(".doc-card"));
  if ("IntersectionObserver" in window) {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            const idx = cards.indexOf(entry.target);
            setTimeout(() => {
              entry.target.classList.add("revealed");
            }, (idx % 3) * 85);
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.1 }
    );
    cards.forEach((card) => observer.observe(card));
  } else {
    cards.forEach((card) => card.classList.add("revealed"));
  }

  // Filter tabs with smooth fade-in transition
  const tabBtns = document.querySelectorAll(".tab-btn");
  function filterDoctors(category) {
    tabBtns.forEach((b) => b.classList.toggle("active", b.dataset.category === category));
    cards.forEach((card) => {
      const match = category === "all" || card.dataset.category === category;
      if (match) {
        card.classList.remove("hidden");
        requestAnimationFrame(() => {
          card.classList.remove("filtering-out");
          card.classList.add("revealed");
        });
      } else {
        card.classList.add("filtering-out");
        setTimeout(() => {
          if (card.classList.contains("filtering-out")) {
            card.classList.add("hidden");
          }
        }, 180);
      }
    });
  }

  tabBtns.forEach((btn) => {
    btn.addEventListener("click", () => filterDoctors(btn.dataset.category));
  });

  // Quick Appointment Finder
  const finderForm = document.getElementById("quick-finder-form");
  const finderDept = document.getElementById("finder-dept");
  const finderDate = document.getElementById("finder-date");
  const finderResult = document.getElementById("finder-result");

  if (finderForm) {
    finderForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const dept = finderDept.value;
      const dateVal = finderDate.value;

      if (!dateVal) {
        finderResult.textContent = "Please select a consultation date.";
        finderResult.classList.add("show");
        return;
      }

      // Filter the specialists grid below and scroll smoothly
      filterDoctors(dept === "All" ? "all" : dept);

      const doctors = (window.DOCTORS_DATA || []).filter(
        (d) => dept === "All" || d.specialization === dept
      );

      let availableCount = 0;
      const summaries = [];
      for (const doc of doctors) {
        try {
          const res = await fetch(
            `/api/available-slots?doctor_id=${encodeURIComponent(doc.id)}&date=${encodeURIComponent(dateVal)}`
          );
          const data = await res.json();
          if (data.available) {
            const openSlots = data.slots.filter((s) => !s.booked).length;
            if (openSlots > 0) {
              availableCount++;
              summaries.push(`<strong>${doc.name}</strong>: ${openSlots} slots open`);
            }
          }
        } catch (err) {
          // Ignore network errors silently
        }
      }

      if (availableCount > 0) {
        finderResult.innerHTML = `Available on <strong>${dateVal}</strong>:<br>${summaries.join("<br>")}`;
      } else {
        finderResult.innerHTML = `No open slots found for <strong>${dept}</strong> on <strong>${dateVal}</strong>. Try another date or department.`;
      }
      finderResult.classList.add("show");

      const gridEl = document.getElementById("specialists");
      if (gridEl) {
        gridEl.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  }

  // Poll Live OPD Token every 10 seconds
  const liveTokenText = document.getElementById("live-token-text");
  const navLiveToken = document.getElementById("nav-live-token");
  if (liveTokenText || navLiveToken) {
    setInterval(async () => {
      try {
        const res = await fetch("/api/live-token");
        const data = await res.json();
        if (data.live_token) {
          if (liveTokenText) liveTokenText.textContent = data.live_token;
          if (navLiveToken) navLiveToken.textContent = data.live_token;
        }
      } catch (err) {
        // Ignore transient network errors
      }
    }, 10000);
  }
});
