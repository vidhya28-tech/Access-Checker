/**
 * Submit a Place & Submit Accessibility Report forms.
 */

document.addEventListener("DOMContentLoaded", async () => {
  const placeForm = document.getElementById("submit-place-form");
  const reportForm = document.getElementById("submit-report-form");

  // Shared auth gate check
  document.addEventListener("access:session-ready", (ev) => {
    const sess = ev.detail;
    const authNotice = document.getElementById("submit-auth-notice");
    if (authNotice && !sess.authenticated) {
      authNotice.innerHTML = `
        <div class="alert alert-warning">
          Please <a href="/pages/sign-in.html">Sign In</a> or <a href="/pages/create-account.html">Create an Account</a> to submit places or accessibility reports.
        </div>
      `;
    }
  });

  if (placeForm) {
    const stateSel = document.getElementById("place-state");
    const catSel = document.getElementById("place-category");
    const subSel = document.getElementById("place-subcategory");
    const latInput = document.getElementById("place-lat");
    const lonInput = document.getElementById("place-lon");
    const feedback = document.getElementById("place-submit-feedback");
    let catData = [];

    try {
      const [stRes, catRes] = await Promise.all([
        AccessAPI.request("/api/locations/states"),
        AccessAPI.request("/api/categories"),
      ]);
      (stRes.states || []).forEach((st) => {
        const opt = document.createElement("option");
        opt.value = st;
        opt.textContent = st;
        stateSel.appendChild(opt);
      });
      catData = catRes.categories || [];
      catData.forEach((c) => {
        const opt = document.createElement("option");
        opt.value = c.id;
        opt.textContent = c.name;
        catSel.appendChild(opt);
      });
    } catch (err) {
      feedback.innerHTML = `<div class="alert alert-warning">${AccessAPI.escapeHtml(err.message)}</div>`;
    }

    catSel.addEventListener("change", () => {
      subSel.innerHTML = '<option value="">Optional subcategory</option>';
      const found = catData.find((c) => String(c.id) === catSel.value);
      if (found && found.subcategories) {
        found.subcategories.forEach((sc) => {
          const opt = document.createElement("option");
          opt.value = sc.id;
          opt.textContent = sc.name;
          subSel.appendChild(opt);
        });
      }
    });

    if (typeof L !== "undefined" && document.getElementById("pick-map")) {
      const map = L.map("pick-map").setView([20.5937, 78.9629], 5);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(map);
      let pin = null;
      map.on("click", (e) => {
        const { lat, lng } = e.latlng;
        latInput.value = lat.toFixed(6);
        lonInput.value = lng.toFixed(6);
        if (pin) map.removeLayer(pin);
        pin = L.marker([lat, lng]).addTo(map);
      });
    }

    placeForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      feedback.innerHTML = "";
      const payload = {
        report_type: "new_place",
        name: document.getElementById("place-name").value.trim(),
        category_id: catSel.value,
        subcategory_id: subSel.value || null,
        address: document.getElementById("place-address").value.trim(),
        locality: document.getElementById("place-locality").value.trim(),
        city: document.getElementById("place-city").value.trim(),
        district: document.getElementById("place-district").value.trim(),
        state: stateSel.value,
        pincode: document.getElementById("place-pincode").value.trim(),
        latitude: latInput.value,
        longitude: lonInput.value,
        source: document.getElementById("place-source") ? document.getElementById("place-source").value.trim() : "",
        facility_info: document.getElementById("place-facility-info") ? document.getElementById("place-facility-info").value.trim() : "",
        notes: document.getElementById("place-notes").value.trim(),
      };

      const fd = new FormData();
      fd.append("payload", JSON.stringify(payload));
      const fileInput = document.getElementById("place-evidence");
      if (fileInput && fileInput.files.length) {
        for (const f of fileInput.files) fd.append("evidence", f);
      }

      try {
        const res = await AccessAPI.request("/api/community/reports", {
          method: "POST",
          body: fd,
        });
        feedback.innerHTML = `<div class="alert alert-success">${AccessAPI.escapeHtml(res.message)} (Reference #${res.report_id})</div>`;
        placeForm.reset();
      } catch (err) {
        feedback.innerHTML = `<div class="alert alert-error">${AccessAPI.escapeHtml(err.message)}</div>`;
      }
    });
  }

  if (reportForm) {
    const params = new URLSearchParams(window.location.search);
    const placeSearchInput = document.getElementById("report-place-search");
    const placeSelect = document.getElementById("report-place-select");
    const placeIdInput = document.getElementById("report-place-id");
    const typeSelect = document.getElementById("report-type");
    const facilityGroup = document.getElementById("facility-fields");
    const facilitySelect = document.getElementById("report-facility-id");
    const currStatusSelect = document.getElementById("report-current-status");
    const feedback = document.getElementById("report-submit-feedback");
    let currentPlaceFacilities = [];

    if (params.get("place_id")) placeIdInput.value = params.get("place_id");
    if (params.get("type")) typeSelect.value = params.get("type");

    function syncTypeFields() {
      // Keep facility selector accessible across report types
      facilityGroup.hidden = false;
      facilitySelect.required = typeSelect.value === "accessibility_observation";
    }
    typeSelect.addEventListener("change", syncTypeFields);
    syncTypeFields();

    async function loadSelectedPlaceStatus(pid) {
      if (!pid || !/^\d+$/.test(String(pid))) {
        currentPlaceFacilities = [];
        return;
      }
      try {
        const res = await AccessAPI.request(`/api/places/${pid}`);
        currentPlaceFacilities = (res.place && res.place.facilities) || [];
        syncDisplayedFacilityStatus();
      } catch {
        currentPlaceFacilities = [];
      }
    }

    function syncDisplayedFacilityStatus() {
      if (!currStatusSelect) return;
      const fid = facilitySelect.value;
      if (!fid || !currentPlaceFacilities.length) return;
      const match = currentPlaceFacilities.find((f) => String(f.facility_id) === String(fid));
      if (match && match.status) {
        currStatusSelect.value = match.status;
      }
    }

    if (placeSearchInput && placeSelect) {
      let timer = null;
      let searchSequence = 0;

      placeSearchInput.addEventListener("input", () => {
        clearTimeout(timer);

        const q = placeSearchInput.value.trim();
        const requestId = ++searchSequence;

        if (q.length < 2) {
          placeSelect.innerHTML =
            '<option value="">Type at least 2 characters to search</option>';
          return;
        }

        placeSelect.innerHTML =
          '<option value="">Searching places...</option>';

        timer = setTimeout(async () => {
          try {
            const res = await AccessAPI.request(
              `/api/places?q=${encodeURIComponent(q)}&page_size=20`
            );

            // Ignore outdated search responses.
            if (requestId !== searchSequence) return;

            const items = Array.isArray(res.items) ? res.items : [];

            placeSelect.innerHTML = "";

            const firstOption = document.createElement("option");
            firstOption.value = "";
            firstOption.textContent = items.length
              ? "Select a matching place"
              : "No matching places found";
            placeSelect.appendChild(firstOption);

            items.forEach((p) => {
              const opt = document.createElement("option");
              opt.value = p.id;

              const location = [p.city, p.state]
                .filter(Boolean)
                .join(", ");

              opt.textContent =
                `#${p.id} — ${p.name}${location ? ` (${location})` : ""}`;

              placeSelect.appendChild(opt);
            });

          } catch (err) {
            if (requestId !== searchSequence) return;

            placeSelect.innerHTML =
              '<option value="">Search failed. Please try again.</option>';

            console.error("Place autocomplete error:", err);
          }
        }, 250);
      });

      placeSelect.addEventListener("change", () => {
        if (placeSelect.value) {
          placeIdInput.value = placeSelect.value;
          loadSelectedPlaceStatus(placeSelect.value);
        }
      });
    }


    placeIdInput.addEventListener("change", () => loadSelectedPlaceStatus(placeIdInput.value.trim()));
    facilitySelect.addEventListener("change", syncDisplayedFacilityStatus);

    try {
      const facRes = await AccessAPI.request("/api/facilities");
      (facRes.facilities || []).forEach((f) => {
        const opt = document.createElement("option");
        opt.value = f.id;
        opt.textContent = f.name;
        facilitySelect.appendChild(opt);
      });
      if (placeIdInput.value.trim()) {
        await loadSelectedPlaceStatus(placeIdInput.value.trim());
      }
    } catch {
      // Ignore if DB unavailable
    }

    reportForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      feedback.innerHTML = "";
      const payload = {
        report_type: typeSelect.value,
        place_id: placeIdInput.value.trim(),
        facility_id: facilitySelect.value || null,
        current_displayed_status: currStatusSelect ? currStatusSelect.value || null : null,
        proposed_status: document.getElementById("report-status").value || null,
        observation_date: document.getElementById("report-date").value,
        notes: document.getElementById("report-notes").value.trim(),
      };

      const fd = new FormData();
      fd.append("payload", JSON.stringify(payload));
      fd.append("caption", document.getElementById("report-caption").value.trim());
      const fileInput = document.getElementById("report-evidence");
      if (fileInput && fileInput.files.length) {
        for (const f of fileInput.files) fd.append("evidence", f);
      }

      try {
        const res = await AccessAPI.request("/api/community/reports", {
          method: "POST",
          body: fd,
        });
        feedback.innerHTML = `<div class="alert alert-success">${AccessAPI.escapeHtml(res.message)} (Report #${res.report_id})</div>`;
        reportForm.reset();
        syncTypeFields();
      } catch (err) {
        feedback.innerHTML = `<div class="alert alert-error">${AccessAPI.escapeHtml(err.message)}</div>`;
      }
    });
  }
});
