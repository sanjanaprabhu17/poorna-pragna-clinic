(() => {
  const DOCTORS = window.DOCTORS_DATA || [];
  const LOGO_URL = window.CLINIC_LOGO_URL || "";
  const BOOK_URL_BASE = window.BOOK_URL_BASE || "/book";

  const stage = document.getElementById("stage");
  const tooltip = document.getElementById("hover-tooltip");
  const toastEl = document.getElementById("toast");
  const layoutBtnMain = document.getElementById("cta-layout");
  const switchOrbit = document.getElementById("sw-orbit");
  const switchGrid = document.getElementById("sw-grid");
  const searchInput = document.getElementById("search-input");
  const searchResults = document.getElementById("search-results");
  const miniBook = document.getElementById("mini-book");
  const focusClose = document.getElementById("focus-close");
  const focusPrev = document.getElementById("focus-prev");
  const focusNext = document.getElementById("focus-next");

  const fpKicker = document.getElementById("fp-kicker");
  const fpTitle = document.getElementById("fp-title");
  const fpQual = document.getElementById("fp-qual");
  const fpFee = document.getElementById("fp-fee");
  const fpDays = document.getElementById("fp-days");
  const fpHours = document.getElementById("fp-hours");
  const fpNote = document.getElementById("fp-note");
  const fpBookBtn = document.getElementById("fp-book-btn");
  const fpPeekBtn = document.getElementById("fp-peek-btn");

  let W = window.innerWidth;
  let H = window.innerHeight;
  let mx = 0.5;
  let my = 0.5;
  let cursorX = W / 2;
  let cursorY = H / 2;
  let phase = 0;
  let phaseV = 0;
  let mode = "orbit"; // 'orbit' | 'grid'
  let activeCategory = "All";
  let searchQuery = "";
  let focusedIndex = -1;
  let coverOpenedInFocus = false;
  let openTimer = null;
  let toastTimer = null;

  function showToast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.remove("show"), 2000);
  }

  function norm(str) {
    return (str || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  }

  function getBookDims() {
    const bw = W <= 760 ? Math.min(0.3 * W, 140) : Math.max(136, Math.min(0.128 * W, 220));
    const bh = bw * 1.327;
    return { bw, bh };
  }

  // Superellipse arc-length table (720 samples, exponent 0.5 per axis)
  let ringTable = [];
  function buildRingTable() {
    const rx = W <= 760 ? 0.5 * W : 0.42 * W;
    const ry = W <= 760 ? 0.42 * H : 0.43 * H;
    const cx = W * 0.5;
    const cy = H * 0.53;
    const N = 720;
    const pts = [];
    let total = 0;
    for (let i = 0; i <= N; i++) {
      const a = (i / N) * Math.PI * 2;
      const ca = Math.cos(a);
      const sa = Math.sin(a);
      const x = cx + Math.sign(ca) * Math.pow(Math.abs(ca), 0.5) * rx;
      const y = cy + Math.sign(sa) * Math.pow(Math.abs(sa), 0.5) * ry;
      if (i > 0) {
        const dx = x - pts[i - 1].x;
        const dy = y - pts[i - 1].y;
        total += Math.hypot(dx, dy);
      }
      pts.push({ x, y, dist: total });
    }
    ringTable = pts.map((p) => ({ x: p.x, y: p.y, u: p.dist / (total || 1) }));
  }

  function sampleRing(u) {
    const wrapped = ((u % 1) + 1) % 1;
    let lo = 0;
    let hi = ringTable.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (ringTable[mid].u < wrapped) lo = mid + 1;
      else hi = mid;
    }
    return ringTable[lo] || { x: W / 2, y: H / 2 };
  }

  buildRingTable();

  // Build 3D Doctor Book DOM nodes & spring states
  const PROPS = ["x", "y", "z", "rx", "ry", "rz", "s", "o", "open"];
  const STIFF = { x: 120, y: 120, z: 140, rx: 160, ry: 160, rz: 120, s: 170, o: 90, open: 110 };
  const DAMP = { x: 17, y: 17, z: 20, rx: 18, ry: 18, rz: 15, s: 21, o: 19, open: 20 };

  const books = DOCTORS.map((doc, i) => {
    const shadow = document.createElement("div");
    shadow.className = "book-shadow";
    stage.appendChild(shadow);

    const el = document.createElement("div");
    el.className = "book";
    el.innerHTML = `
      <div class="b3d">
        <div class="face back" style="background:${doc.spine};"></div>
        <div class="face spine" style="background-color:${doc.spine};"></div>
        <div class="face fore-edge"></div>
        <div class="face top-edge"></div>
        <div class="face bottom-edge"></div>
        <div class="face page1">
          <div>
            <div class="page1-cat">${doc.specialization}</div>
            <div class="page1-title">${doc.name}</div>
            <div class="page1-note">${doc.bio}</div>
          </div>
          <div class="page1-meta">
            <div><strong>${doc.qualification}</strong></div>
            <div>${doc.available_days} · ${doc.hours}</div>
          </div>
        </div>
        <div class="face front">
          <div class="cv" style="background-color:${doc.cover};">
            <div class="cv-sheen"></div>
            <div class="cv-top">
              <span class="cv-spec">${doc.specialization}</span>
              <span class="cv-fee">&#8377;${doc.consultation_fee}</span>
            </div>
            <div class="cv-emblem">
              <img src="${doc.photo_url || LOGO_URL}" alt="${doc.name}" />
            </div>
            <div class="cv-bottom">
              <h3>${doc.name}</h3>
              <p>${doc.qualification}</p>
            </div>
          </div>
          <div class="face inside" style="background-color:${doc.endpaper};"></div>
        </div>
      </div>
    `;
    stage.appendChild(el);

    const seed = Math.sin(i * 91.7) * 0.5 + 0.5;
    const p = { x: W / 2, y: H / 2, z: 0, rx: 0, ry: 0, rz: doc.tilt, s: 0.15, o: 0, open: 0 };
    const v = { x: 0, y: 0, z: 0, rx: 0, ry: 0, rz: 0, s: 0, o: 0, open: 0 };

    const item = {
      doc,
      i,
      seed,
      depth: 0.6 + seed * 0.8,
      baseTilt: doc.tilt,
      el,
      shadow,
      p,
      v,
      active: true,
      hovered: false,
      released: false,
      releaseAt: 0.25 + i * 0.08,
    };

    // Pointer interactions per book
    el.addEventListener("pointerenter", () => {
      if (focusedIndex !== -1 || dragBook) return;
      item.hovered = true;
      tooltip.textContent = `${doc.name} · ${doc.specialization}`;
      tooltip.classList.add("visible");
    });

    el.addEventListener("pointerleave", () => {
      item.hovered = false;
      tooltip.classList.remove("visible");
    });

    el.addEventListener("pointerdown", (e) => {
      if (focusedIndex !== -1) return;
      e.stopPropagation();
      el.setPointerCapture(e.pointerId);
      dragBook = {
        item,
        startX: e.clientX,
        startY: e.clientY,
        lastX: e.clientX,
        lastY: e.clientY,
        vx: 0,
        vy: 0,
        moved: 0,
      };
      tooltip.classList.remove("visible");
    });

    return item;
  });

  // Dragging state (book or empty-space orbit spin)
  let dragBook = null;
  let dragStage = null;

  stage.addEventListener("pointerdown", (e) => {
    if (focusedIndex !== -1) {
      if (e.target === stage) closeFocus();
      return;
    }
    dragStage = { lastX: e.clientX };
  });

  window.addEventListener("pointermove", (e) => {
    cursorX = e.clientX;
    cursorY = e.clientY;
    mx = cursorX / (W || 1);
    my = cursorY / (H || 1);

    if (tooltip.classList.contains("visible")) {
      tooltip.style.left = `${cursorX}px`;
      tooltip.style.top = `${cursorY}px`;
    }

    if (dragBook) {
      const dx = e.clientX - dragBook.lastX;
      const dy = e.clientY - dragBook.lastY;
      dragBook.vx = dx;
      dragBook.vy = dy;
      dragBook.moved += Math.hypot(dx, dy);
      dragBook.lastX = e.clientX;
      dragBook.lastY = e.clientY;
      dragBook.item.p.x = e.clientX;
      dragBook.item.p.y = e.clientY;
    } else if (dragStage) {
      const dx = e.clientX - dragStage.lastX;
      dragStage.lastX = e.clientX;
      phaseV += dx * 0.0005;
    }
  });

  window.addEventListener("pointerup", () => {
    if (dragBook) {
      const { item, moved, vx, vy } = dragBook;
      dragBook = null;
      if (moved < 6) {
        openFocus(item.i);
      } else {
        item.v.x = vx * 60;
        item.v.y = vy * 60;
        const msgs = ["Nice throw.", "Always ready to care.", "Gravity: optional."];
        showToast(msgs[Math.floor(Math.random() * msgs.length)]);
      }
    }
    dragStage = null;
  });

  stage.addEventListener(
    "wheel",
    (e) => {
      if (focusedIndex !== -1) return;
      phaseV += e.deltaY * 0.00009;
    },
    { passive: true }
  );

  // Filtering
  function applyFilters() {
    const q = norm(searchQuery.trim());
    books.forEach((b) => {
      const catOk = activeCategory === "All" || b.doc.specialization === activeCategory;
      const searchOk =
        !q ||
        norm(b.doc.name).includes(q) ||
        norm(b.doc.specialization).includes(q) ||
        norm(b.doc.qualification).includes(q);
      b.active = catOk && searchOk;
    });
  }

  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const cat = chip.dataset.cat;
      if (activeCategory === cat && cat !== "All") {
        activeCategory = "All";
      } else {
        activeCategory = cat;
      }
      document.querySelectorAll(".chip").forEach((c) => {
        c.classList.toggle("active", c.dataset.cat === activeCategory);
      });
      applyFilters();
    });
  });

  // Search dropdown
  function renderSearchDropdown(q) {
    const clean = norm(q.trim());
    if (!clean) {
      searchResults.classList.remove("open");
      searchResults.innerHTML = "";
      return;
    }
    const matches = books.filter(
      (b) =>
        norm(b.doc.name).includes(clean) ||
        norm(b.doc.specialization).includes(clean) ||
        norm(b.doc.qualification).includes(clean)
    );
    if (!matches.length) {
      searchResults.innerHTML = `<div class="search-item" style="color:var(--mute);">No specialists match "${q}"</div>`;
      searchResults.classList.add("open");
      return;
    }
    searchResults.innerHTML = matches
      .map(
        (b, idx) => `
        <div class="search-item ${idx === 0 ? "active" : ""}" data-idx="${b.i}">
          <div class="search-thumb" style="background:${b.doc.cover}; overflow:hidden;">
            <img src="${b.doc.photo_url || LOGO_URL}" alt="${b.doc.name}" style="width:100%; height:100%; object-fit:cover; object-position:center top;" />
          </div>
          <div>
            <div><strong>${b.doc.name}</strong></div>
            <div style="font-size:11.5px; color:var(--mute);">${b.doc.specialization} · &#8377;${b.doc.consultation_fee}</div>
          </div>
        </div>`
      )
      .join("");
    searchResults.classList.add("open");
    searchResults.querySelectorAll(".search-item[data-idx]").forEach((row) => {
      row.addEventListener("click", () => {
        const idx = Number(row.dataset.idx);
        searchResults.classList.remove("open");
        openFocus(idx);
      });
    });
  }

  searchInput.addEventListener("input", (e) => {
    searchQuery = e.target.value;
    applyFilters();
    renderSearchDropdown(searchQuery);
  });

  window.addEventListener("keydown", (e) => {
    if (e.key === "/" && document.activeElement !== searchInput) {
      e.preventDefault();
      searchInput.focus();
    } else if (e.key === "Escape") {
      searchResults.classList.remove("open");
      if (focusedIndex !== -1) closeFocus();
    } else if (focusedIndex !== -1 && e.key === "ArrowRight") {
      stepFocus(1);
    } else if (focusedIndex !== -1 && e.key === "ArrowLeft") {
      stepFocus(-1);
    }
  });

  // Orbit <-> Grid toggle
  function setMode(nextMode) {
    mode = nextMode;
    document.body.classList.toggle("grid-mode", mode === "grid");
    switchOrbit.classList.toggle("active", mode === "orbit");
    switchGrid.classList.toggle("active", mode === "grid");
    layoutBtnMain.innerHTML =
      mode === "grid"
        ? `Back to Orbit <span class="arrow">&#8594;</span>`
        : `View All Specialists <span class="arrow">&#8594;</span>`;
    books.forEach((b) => {
      b.v.rz += (Math.random() - 0.5) * 280;
      b.v.z += (Math.random() - 0.5) * 320;
    });
  }

  layoutBtnMain.addEventListener("click", () => setMode(mode === "orbit" ? "grid" : "orbit"));
  switchOrbit.addEventListener("click", () => setMode("orbit"));
  switchGrid.addEventListener("click", () => setMode("grid"));

  // Mini book shuffle
  miniBook.addEventListener("click", () => {
    miniBook.classList.add("flipping");
    setTimeout(() => miniBook.classList.remove("flipping"), 550);
    books.forEach((b) => {
      b.baseTilt = (Math.random() - 0.5) * 34;
      b.v.rz += (Math.random() - 0.5) * 360;
      b.v.z += 220;
    });
    phaseV += 0.35;
    showToast("Specialists shuffled");
  });

  // Focus view
  function openFocus(idx) {
    focusedIndex = idx;
    coverOpenedInFocus = false;
    clearTimeout(openTimer);
    document.body.classList.add("focus");
    const doc = books[idx].doc;
    fpKicker.textContent = `${doc.specialization} · ${doc.experience_years} Years Experience`;
    fpTitle.textContent = doc.name;
    fpQual.textContent = doc.qualification;
    fpFee.textContent = `₹${doc.consultation_fee}`;
    fpDays.textContent = doc.available_days;
    fpHours.textContent = doc.hours;
    fpNote.textContent = doc.bio;
    fpBookBtn.href = `${BOOK_URL_BASE}?doctor_id=${doc.id}`;
    fpPeekBtn.textContent = "Peek inside";

    openTimer = setTimeout(() => {
      if (focusedIndex === idx) {
        coverOpenedInFocus = true;
        fpPeekBtn.textContent = "Close cover";
      }
    }, 650);
  }

  function closeFocus() {
    clearTimeout(openTimer);
    focusedIndex = -1;
    coverOpenedInFocus = false;
    document.body.classList.remove("focus");
  }

  function stepFocus(dir) {
    const activeBooks = books.filter((b) => b.active);
    if (!activeBooks.length) return;
    const pos = activeBooks.findIndex((b) => b.i === focusedIndex);
    const next = activeBooks[(pos + dir + activeBooks.length) % activeBooks.length];
    openFocus(next.i);
  }

  focusClose.addEventListener("click", closeFocus);
  focusPrev.addEventListener("click", () => stepFocus(-1));
  focusNext.addEventListener("click", () => stepFocus(1));
  fpPeekBtn.addEventListener("click", () => {
    coverOpenedInFocus = !coverOpenedInFocus;
    fpPeekBtn.textContent = coverOpenedInFocus ? "Close cover" : "Peek inside";
  });

  window.addEventListener("resize", () => {
    W = window.innerWidth;
    H = window.innerHeight;
    buildRingTable();
  });

  // Main spring-physics animation loop
  let startTime = performance.now();
  let lastTime = startTime;

  function tick(now) {
    const rawDt = Math.min(0.033, (now - lastTime) / 1000);
    lastTime = now;
    const elapsed = (now - startTime) / 1000;

    phase += (0.035 + phaseV) * rawDt;
    phaseV *= 0.93;

    const { bw, bh } = getBookDims();
    const activeBooks = books.filter((b) => b.active);
    const activeCount = Math.max(1, activeBooks.length);

    books.forEach((b) => {
      if (!b.released && elapsed >= b.releaseAt) {
        b.released = true;
      }

      let tx = W / 2;
      let ty = H / 2;
      let tz = 0;
      let trx = 0;
      let try_ = 0;
      let trz = b.baseTilt;
      let ts = 1;
      let to = 1;
      let topen = 0;

      if (!b.released) {
        ts = 0.15;
        to = 0;
      } else if (focusedIndex !== -1) {
        if (b.i === focusedIndex) {
          ts = W <= 760 ? 1.05 : Math.min(1.55, (0.54 * H) / bh);
          tx = W <= 760 ? W * 0.5 : Math.max(bw * ts * 0.72 + 40, 0.45 * W - (bw * ts) / 2);
          ty = W <= 760 ? 0.33 * H : 0.5 * H;
          tz = 120;
          trz = 0;
          try_ = -12 + (mx - 0.5) * 10;
          trx = (my - 0.5) * -8;
          topen = coverOpenedInFocus ? 0.92 : 0.04;
        } else {
          const ang = Math.atan2(b.p.y - H / 2, b.p.x - W / 2);
          tx = W / 2 + Math.cos(ang) * 0.72 * W;
          ty = H / 2 + Math.sin(ang) * 0.72 * H;
          ts = 0.7;
          to = 0;
        }
      } else if (!b.active) {
        tx = b.p.x;
        ty = H + 1.2 * bh;
        trz = b.baseTilt + 45;
        to = 0;
      } else if (mode === "grid") {
        const idx = activeBooks.indexOf(b);
        const cols = W <= 760 ? 3 : Math.min(5, activeCount);
        const rows = Math.ceil(activeCount / cols);
        const col = idx % cols;
        const row = Math.floor(idx / cols);
        ts = Math.min(0.84, (0.28 * H) / bh);
        const gapX = bw * ts * 1.28;
        const gapY = bh * ts * 1.24;
        const startX = W / 2 - ((cols - 1) * gapX) / 2;
        const startY = 0.64 * H - ((rows - 1) * gapY) / 2;
        tx = startX + col * gapX + (mx - 0.5) * -14 * b.depth;
        ty = startY + row * gapY + (my - 0.5) * -10 * b.depth;
        trz = b.baseTilt * 0.25;
        trx = (my - 0.5) * -10;
        try_ = (mx - 0.5) * 14;
      } else {
        // Orbit mode
        const idx = activeBooks.indexOf(b);
        const u = phase / (Math.PI * 2) + idx / activeCount;
        const pt = sampleRing(u);
        tx = pt.x + (mx - 0.5) * -38 * b.depth;
        ty = pt.y + (my - 0.5) * -26 * b.depth + Math.sin(elapsed * 0.7 + b.i * 1.7) * 5;

        // Top clearance for logo & search bar
        if (Math.abs(tx - W / 2) < 0.22 * W && ty < H * 0.45) {
          const factor = 1 - Math.abs(tx - W / 2) / (0.22 * W);
          ty -= factor * (0.12 * H + 0.28 * bh);
          ts = 1 - 0.25 * factor;
        }

        // Cursor repel
        const dx = tx - cursorX;
        const dy = ty - cursorY;
        const dist = Math.hypot(dx, dy);
        if (dist < 1.25 * bw && dist > 1) {
          const push = (1 - dist / (1.25 * bw)) * 0.35 * bw;
          tx += (dx / dist) * push;
          ty += (dy / dist) * push;
        }

        trx = (my - 0.5) * -16;
        try_ = (mx - 0.5) * 22;
        trz = b.baseTilt + Math.sin(elapsed * 0.55 + b.i) * 2.5;
      }

      if (b.hovered && focusedIndex === -1 && !dragBook) {
        tz = 70;
        ts *= 1.07;
        trz *= 0.45;
        topen = 0.06;
      }

      if (dragBook && dragBook.item === b) {
        tx = dragBook.lastX;
        ty = dragBook.lastY;
        tz = 110;
        ts = 1.1;
        trz = b.baseTilt + dragBook.vx * 2.2;
        try_ = dragBook.vx * 3;
        trx = -dragBook.vy * 3;
      }

      const targets = { x: tx, y: ty, z: tz, rx: trx, ry: try_, rz: trz, s: ts, o: to, open: topen };

      // 4 spring substeps per frame
      const subDt = rawDt / 4;
      for (let step = 0; step < 4; step++) {
        for (let k = 0; k < PROPS.length; k++) {
          const prop = PROPS[k];
          if (dragBook && dragBook.item === b && (prop === "x" || prop === "y")) continue;
          const force = (targets[prop] - b.p[prop]) * STIFF[prop] - b.v[prop] * DAMP[prop];
          b.v[prop] += force * subDt;
          b.p[prop] += b.v[prop] * subDt;
        }
      }

      const p = b.p;
      b.el.style.transform = `translate3d(${p.x - bw / 2}px, ${p.y - bh / 2}px, ${p.z}px) rotateZ(${p.rz}deg) rotateX(${p.rx}deg) rotateY(${p.ry}deg) scale(${p.s})`;
      b.el.style.opacity = Math.max(0, Math.min(1, p.o));
      b.el.style.zIndex = Math.round(100 + p.z);
      b.el.style.setProperty("--open", p.open.toFixed(3));
      b.el.style.setProperty("--gx", `${(p.ry * 1.4).toFixed(1)}px`);

      // Floor shadow
      const shOffset = 14 + Math.max(0, p.z) * 0.25;
      b.shadow.style.transform = `translate3d(${p.x - bw / 2 + shOffset * 0.5}px, ${p.y - bh / 2 + shOffset}px, 0) rotateZ(${p.rz}deg) scale(${p.s * 0.96})`;
      b.shadow.style.opacity = Math.max(0, p.o * (0.34 - Math.max(0, p.z) * 0.0014));
    });

    requestAnimationFrame(tick);
  }

  requestAnimationFrame(tick);
})();
