/**
 * Explore Places: filters, backend search, pagination, nearby GPS search, and Leaflet/OSM map.
 */

document.addEventListener("DOMContentLoaded", async () => {
  const form = document.getElementById("explore-filters-form");
  const resultsEl = document.getElementById("explore-results");
  const countEl = document.getElementById("results-summary");
  const mapCountEl = document.getElementById("map-count-summary");
  const paginationEl = document.getElementById("explore-pagination");
  const listViewBtn = document.getElementById("view-list-btn");
  const mapViewBtn = document.getElementById("view-map-btn");
  const mapWrap = document.getElementById("explore-map-wrap");
  const nearbyBtn = document.getElementById("nearby-btn");
  const discoverBtn = document.getElementById("discover-live-btn");
  const refreshBtn = document.getElementById("discover-refresh-btn");
  const resetBtn = document.getElementById("reset-filters-btn");
  const feedbackEl = document.getElementById("explore-feedback");

  const fQuery = document.getElementById("filter-q");
  const fState = document.getElementById("filter-state");
  const fDistrict = document.getElementById("filter-district");
  const fCity = document.getElementById("filter-city");
  const fCategory = document.getElementById("filter-category");
  const fFacility = document.getElementById("filter-facility");
  const fStatus = document.getElementById("filter-status");
  const fOrigin = document.getElementById("filter-origin");
  const fSurveyStatus = document.getElementById("filter-survey-status");
  const fDateFrom = document.getElementById("filter-date-from");
  const fDateTo = document.getElementById("filter-date-to");
  const fVerified = document.getElementById("filter-verified");
  const fSort = document.getElementById("filter-sort");

  let currentPage = 1;
  let mapInstance = null;
  let markerLayer = null;
  let viewMode = "both"; // list, map, or both

  function showFeedback(msg, kind = "info") {
    if (!msg) {
      feedbackEl.innerHTML = "";
      return;
    }
    feedbackEl.innerHTML = `<div class="alert alert-${kind}">${AccessAPI.escapeHtml(msg)}</div>`;
  }

  function ensureMap() {
    if (mapInstance || typeof L === "undefined") return;
    mapInstance = L.map("explore-map").setView([15.3173, 75.7139], 7);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(mapInstance);
    markerLayer = typeof L.markerClusterGroup === "function"
      ? L.markerClusterGroup({ chunkedLoading: true, maxClusterRadius: 45 }).addTo(mapInstance)
      : L.layerGroup().addTo(mapInstance);
  }

  async function loadSelectOptions() {
    const [stRes, catRes, facRes] = await Promise.all([
      AccessAPI.request("/api/locations/states"),
      AccessAPI.request("/api/categories"),
      AccessAPI.request("/api/facilities"),
    ]);

    (stRes.states || []).forEach((st) => {
      const opt = document.createElement("option");
      opt.value = st;
      opt.textContent = st;
      fState.appendChild(opt);
    });

    (catRes.categories || []).forEach((cat) => {
      const opt = document.createElement("option");
      opt.value = cat.slug;
      opt.textContent = cat.name;
      fCategory.appendChild(opt);
      (cat.subcategories || []).forEach((sub) => {
        const subOpt = document.createElement("option");
        subOpt.value = sub.slug;
        subOpt.textContent = `  — ${sub.name}`;
        fCategory.appendChild(subOpt);
      });
    });

    (facRes.facilities || []).forEach((fac) => {
      const opt = document.createElement("option");
      opt.value = fac.slug;
      opt.textContent = fac.name;
      fFacility.appendChild(opt);
    });
  }

  async function refreshDistricts() {
    const st = fState.value;
    fDistrict.innerHTML = '<option value="">All Districts</option>';
    if (!st) return;
    try {
      const res = await AccessAPI.request(`/api/locations/districts?state=${encodeURIComponent(st)}`);
      (res.districts || []).forEach((d) => {
        const opt = document.createElement("option");
        opt.value = d.district;
        opt.textContent = d.district;
        fDistrict.appendChild(opt);
      });
    } catch {
      // Keep default All Districts option
    }
  }

  function applyQueryStringToControls() {
    const params = new URLSearchParams(window.location.search);
    if (params.get("q")) fQuery.value = params.get("q");
    if (params.get("state")) fState.value = params.get("state");
    if (params.get("district")) fDistrict.value = params.get("district");
    if (params.get("city")) fCity.value = params.get("city");
    if (params.get("category")) fCategory.value = params.get("category");
    if (params.get("facility")) fFacility.value = params.get("facility");
    if (params.get("status")) fStatus.value = params.get("status");
    if (params.get("record_origin")) fOrigin.value = params.get("record_origin");
    if (params.get("survey_status") && fSurveyStatus) fSurveyStatus.value = params.get("survey_status");
    if (params.get("date_from") && fDateFrom) fDateFrom.value = params.get("date_from");
    if (params.get("date_to") && fDateTo) fDateTo.value = params.get("date_to");
    if (params.get("verified_only") === "1") fVerified.checked = true;
    if (params.get("sort")) fSort.value = params.get("sort");
  }

  function buildSearchParams(page) {
    const p = new URLSearchParams();
    if (fQuery.value.trim()) p.set("q", fQuery.value.trim());
    if (fState.value) p.set("state", fState.value);
    if (fDistrict.value) p.set("district", fDistrict.value);
    if (fCity.value.trim()) p.set("city", fCity.value.trim());
    if (fCategory.value) p.set("category", fCategory.value);
    if (fFacility.value) p.set("facility", fFacility.value);
    if (fStatus.value) p.set("status", fStatus.value);
    if (fOrigin.value) p.set("record_origin", fOrigin.value);
    if (fSurveyStatus && fSurveyStatus.value) p.set("survey_status", fSurveyStatus.value);
    if (fDateFrom && fDateFrom.value) p.set("date_from", fDateFrom.value);
    if (fDateTo && fDateTo.value) p.set("date_to", fDateTo.value);
    if (fVerified.checked) p.set("verified_only", "1");
    if (fSort.value) p.set("sort", fSort.value);
    p.set("page", String(page));
    p.set("page_size", "12");
    return p;
  }

  function originTierBadge(p) {
    if (p.origin_tier === "verified_accessibility" || p.verification_status === "verified") {
      return '<span class="status-badge status-available">Verified Accessibility</span>';
    }
    if (p.origin_tier === "accessibility_dataset" || p.source_label || (p.available_count || 0) > 0 || (p.unavailable_count || 0) > 0) {
      return '<span class="origin-tag">Accessibility Dataset (Pending/Curated)</span>';
    }
    return '<span class="origin-tag">External OSM Discovery (Unverified)</span>';
  }

  function renderPlaceCard(p) {
    const loc = [p.locality, p.city, p.district, p.state].filter(Boolean).join(", ");
    const verText = p.verification_status === "verified" ? "Has Verified Facility Data" : (p.verification_status === "pending_review" ? "Pending Admin Verification" : "Accessibility Not Yet Verified");
    const journeyLabel = p.survey_status === "completed" ? "Completed" : (p.survey_status === "partial" ? "Partial" : "Information unavailable");
    const distBadge = p.distance_km !== undefined ? `<span class="origin-tag">${p.distance_km} km away</span>` : "";
    return `
      <article class="card">
        <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:0.4rem;margin-bottom:0.45rem;">
          <span class="origin-tag">${AccessAPI.escapeHtml(p.category_name)}${p.subcategory_name ? ` / ${AccessAPI.escapeHtml(p.subcategory_name)}` : ""}</span>
          ${originTierBadge(p)}
          <span class="origin-tag">Journey: ${AccessAPI.escapeHtml(journeyLabel)}</span>
          ${distBadge}
        </div>
        <h3><a href="/pages/place-details.html?id=${p.id}">${AccessAPI.escapeHtml(p.name)}</a></h3>
        ${p.local_name ? `<p class="muted" style="margin:0.1rem 0;">${AccessAPI.escapeHtml(p.local_name)}</p>` : ""}
        <p class="muted" style="margin:0.25rem 0 0.6rem;">${AccessAPI.escapeHtml(loc || p.state)}</p>
        <p class="muted" style="margin:0 0 0.7rem;"><strong>Record status:</strong> ${AccessAPI.escapeHtml(verText)} | <strong>Source:</strong> ${AccessAPI.escapeHtml(p.data_source_name || "Platform Record")}</p>
        ${
          p.available_count !== undefined
            ? `<div style="display:flex;flex-wrap:wrap;gap:0.4rem;">
                <span class="status-badge status-available">${p.available_count} Available</span>
                <span class="status-badge status-unavailable">${p.unavailable_count} Unavailable</span>
                <span class="status-badge status-not-verified">${p.not_verified_count} Not Verified</span>
              </div>`
            : ""
        }
      </article>
    `;
  }

  function renderMapMarkers(markers) {
    ensureMap();
    if (!mapInstance || !markerLayer) return;
    markerLayer.clearLayers();
    const bounds = [];
    const seenIds = new Set();
    markers.forEach((m) => {
      if (m.id && seenIds.has(m.id)) return;
      if (m.id) seenIds.add(m.id);
      const marker = L.marker([m.latitude, m.longitude]);
      const loc = [m.city, m.district, m.state].filter(Boolean).join(", ");
      const statusLabel = m.verification_status === "verified" ? "Has Verified Facility Info" : "Not Yet Verified";
      marker.bindPopup(`
        <strong>${AccessAPI.escapeHtml(m.name)}</strong><br/>
        <span>${AccessAPI.escapeHtml(m.category_name)} &bull; ${AccessAPI.escapeHtml(loc)}</span><br/>
        <small>Status: ${AccessAPI.escapeHtml(statusLabel)}</small><br/>
        <a href="/pages/place-details.html?id=${m.id}">View Accessibility Details</a>
      `);
      marker.addTo(markerLayer);
      bounds.push([m.latitude, m.longitude]);
    });
    if (bounds.length) {
      mapInstance.fitBounds(bounds, { padding: [30, 30], maxZoom: 13 });
    } else {
      mapInstance.setView([22.5937, 78.9629], 5);
    }
  }

  async function runSearch(page = 1) {
    currentPage = page;
    showFeedback("");
    resultsEl.innerHTML = '<p class="muted">Loading matching places...</p>';
    const params = buildSearchParams(page);

    try {
      const [listRes, mapRes] = await Promise.all([
        AccessAPI.request(`/api/places?${params.toString()}`),
        AccessAPI.request(`/api/places/map?${params.toString()}`),
      ]);

      const items = listRes.items || [];
      countEl.textContent = `${listRes.total} matching place(s) (Showing page ${listRes.page} of ${listRes.total_pages})`;
      if (mapCountEl) {
        const loaded = mapRes.loaded_count !== undefined ? mapRes.loaded_count : (mapRes.markers || []).length;
        const totMap = mapRes.total_matching !== undefined ? mapRes.total_matching : listRes.total;
        mapCountEl.textContent = `Map: ${loaded} marker(s) loaded on map out of ${totMap} matching place(s)`;
      }

      const canAutoDiscover =
        !fVerified.checked &&
        !fFacility.value &&
        !fStatus.value &&
        (fQuery.value.trim().length >= 2 || (fState.value && (fCategory.value || fCity.value.trim())));

      if (!items.length && canAutoDiscover) {
        await runLiveDiscovery(false, page);
        return;
      }

      if (!items.length) {
        resultsEl.innerHTML = `
          <div class="card card-cream">
            <h3>No matching places found</h3>
            <p class="muted">Try broadening your state, district, city, or facility filter—or click "Discover Any Place in India" to search OpenStreetMap live.</p>
            <a href="/pages/submit-place.html" class="btn btn-primary btn-sm">Submit a Place</a>
          </div>
        `;
      } else {
        resultsEl.innerHTML = `<div class="grid grid-2">${items.map(renderPlaceCard).join("")}</div>`;
      }

      renderPagination(listRes.page, listRes.total_pages, false);
      renderMapMarkers(mapRes.markers || []);
    } catch (err) {
      countEl.textContent = "Unable to load places";
      resultsEl.innerHTML = `<div class="alert alert-error">${AccessAPI.escapeHtml(err.message)}</div>`;
    }
  }

  async function runLiveDiscovery(forceRefresh = false, page = 1) {
    const q = fQuery.value.trim();
    if (q.length < 2 && !(fState.value && (fCategory.value || fCity.value.trim()))) {
      showFeedback("Enter a place name or query (e.g., 'SJC Institute of Technology' or 'Hospitals in Bengaluru') or choose State + Category/City first.", "warning");
      return;
    }
    showFeedback(forceRefresh ? "Refreshing live discovery from OpenStreetMap..." : `Discovering "${q || fCategory.value}" across India...`, "info");
    resultsEl.innerHTML = '<p class="muted">Querying OpenStreetMap Nominatim &amp; Overpass...</p>';
    try {
      const params = new URLSearchParams({ page: String(page), page_size: "12" });
      if (q) params.set("q", q);
      if (fState.value) params.set("state", fState.value);
      if (fDistrict.value) params.set("district", fDistrict.value);
      if (fCity.value.trim()) params.set("city", fCity.value.trim());
      if (fCategory.value) params.set("category", fCategory.value);
      if (forceRefresh) params.set("refresh", "1");

      const res = await AccessAPI.request(`/api/places/discover?${params.toString()}`);
      const items = res.items || [];
      const srcNote = (res.sources_used || []).join(", ");
      const cacheNote = res.cached ? " (cached)" : " (live)";
      countEl.textContent = `${res.total || items.length} discovered place(s)${cacheNote} via ${srcNote}`;
      if (res.errors && res.errors.length) {
        showFeedback(`Partial source warning: ${res.errors.join("; ")}`, "warning");
      } else if (items.length) {
        showFeedback(`Discovered ${res.total || items.length} place(s) using ${srcNote}. External records remain NOT VERIFIED until approved evidence is reviewed.`, "success");
      } else {
        showFeedback(`No matching places returned via ${srcNote} for that query/filter combination.`, "warning");
      }
      if (!items.length) {
        resultsEl.innerHTML = '<div class="card card-cream"><h3>No places discovered for that query</h3><p class="muted">Try a clearer Indian place name, city, or category (e.g. "Hospitals in Bengaluru").</p></div>';
      } else {
        resultsEl.innerHTML = `<div class="grid grid-2">${items.map(renderPlaceCard).join("")}</div>`;
      }
      renderMapMarkers(res.all_items_for_map || items);
      renderPagination(res.page || 1, res.total_pages || 1, true);
    } catch (err) {
      showFeedback(err.message, "error");
    }
  }

  if (discoverBtn) discoverBtn.addEventListener("click", () => runLiveDiscovery(false, 1));
  if (refreshBtn) refreshBtn.addEventListener("click", () => runLiveDiscovery(true, 1));

  function renderPagination(page, totalPages, isDiscovery = false) {
    if (totalPages <= 1) {
      paginationEl.innerHTML = "";
      return;
    }
    paginationEl.innerHTML = `
      <button type="button" class="btn btn-outline btn-sm" id="prev-page" ${page <= 1 ? "disabled" : ""}>Previous</button>
      <span class="muted">Page ${page} of ${totalPages}</span>
      <button type="button" class="btn btn-outline btn-sm" id="next-page" ${page >= totalPages ? "disabled" : ""}>Next</button>
    `;
    const prev = document.getElementById("prev-page");
    const next = document.getElementById("next-page");
    const go = (targetPage) => (isDiscovery ? runLiveDiscovery(false, targetPage) : runSearch(targetPage));
    if (prev) prev.addEventListener("click", () => go(page - 1));
    if (next) next.addEventListener("click", () => go(page + 1));
  }

  function setView(mode) {
    viewMode = mode;
    if (mode === "map") {
      mapWrap.hidden = false;
      resultsEl.hidden = true;
      ensureMap();
      if (mapInstance) setTimeout(() => mapInstance.invalidateSize(), 100);
    } else if (mode === "list") {
      mapWrap.hidden = true;
      resultsEl.hidden = false;
    } else {
      mapWrap.hidden = false;
      resultsEl.hidden = false;
      ensureMap();
      if (mapInstance) setTimeout(() => mapInstance.invalidateSize(), 100);
    }
  }

  listViewBtn.addEventListener("click", () => setView(viewMode === "list" ? "both" : "list"));
  mapViewBtn.addEventListener("click", () => setView("map"));

  fState.addEventListener("change", async () => {
    await refreshDistricts();
  });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    runSearch(1);
  });

  resetBtn.addEventListener("click", async () => {
    form.reset();
    fDistrict.innerHTML = '<option value="">All Districts</option>';
    await runSearch(1);
  });

  nearbyBtn.addEventListener("click", () => {
    if (!navigator.geolocation) {
      showFeedback("Geolocation is not supported by your browser.", "warning");
      return;
    }
    showFeedback("Requesting your current location permission...", "info");
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const lat = pos.coords.latitude;
          const lon = pos.coords.longitude;
          const nearbyParams = new URLSearchParams({ lat: String(lat), lon: String(lon), radius_km: "15" });
          if (fCategory.value) nearbyParams.set("category", fCategory.value);
          if (fFacility.value) nearbyParams.set("facility", fFacility.value);
          if (fStatus.value) nearbyParams.set("status", fStatus.value);
          if (fVerified.checked) nearbyParams.set("verified_only", "1");
          const res = await AccessAPI.request(`/api/places/nearby?${nearbyParams.toString()}`);
          const items = res.items || [];
          countEl.textContent = `${items.length} place(s) within 15 km of your location`;
          showFeedback(`Showing places within 15 km of (${lat.toFixed(4)}, ${lon.toFixed(4)}).`, "success");
          if (!items.length) {
            resultsEl.innerHTML = '<div class="card card-cream"><h3>No nearby places found within 15 km</h3></div>';
          } else {
            resultsEl.innerHTML = `<div class="grid grid-2">${items.map(renderPlaceCard).join("")}</div>`;
          }
          renderMapMarkers(items);
          paginationEl.innerHTML = "";
        } catch (err) {
          showFeedback(err.message, "error");
        }
      },
      (err) => {
        showFeedback(`Location access unavailable (${err.message}). You can filter by state, district, or city instead.`, "warning");
      },
      { timeout: 10000 }
    );
  });

  try {
    await loadSelectOptions();
    loadKarnatakaQuickCoverage();
    const initParams = new URLSearchParams(window.location.search);
    if (initParams.has("state")) {
      fState.value = initParams.get("state") || "";
    } else {
      // India-wide default: show all Indian states & UTs unless user selects a state
      fState.value = "";
    }
    if (fState.value) {
      await refreshDistricts();
    }
    applyQueryStringToControls();
    ensureMap();
    await runSearch(1);
  } catch (err) {
    countEl.textContent = "Unable to load places";
    showFeedback(err.message, "error");
  }

  async function loadKarnatakaQuickCoverage() {
    const box = document.getElementById("ka-coverage-summary");
    if (!box) return;
    try {
      const ka = await AccessAPI.request("/api/places/karnataka-coverage");
      const evSum = ka.evidence_summary || {};
      const distButtons = (ka.district_counts || [])
        .map(
          (d) =>
            `<button type="button" class="btn btn-outline btn-sm ka-dist-pill" data-district="${AccessAPI.escapeHtml(d.district)}" style="margin:0.18rem;">${AccessAPI.escapeHtml(d.district)} (${d.place_count})</button>`
        )
        .join("");
      box.innerHTML = `
        <p style="margin:0 0 0.5rem;">
          <strong>${ka.total_karnataka_places} Karnataka places</strong> across
          <strong>${ka.districts_covered} / ${ka.total_official_districts} districts</strong> &bull;
          <strong>${evSum.pending_review || 0}</strong> accessibility evidence item(s) pending review &bull;
          Last updated: <small>${AccessAPI.escapeHtml(ka.last_successful_update || "N/A")}</small>
        </p>
        <div style="display:flex;flex-wrap:wrap;gap:0.2rem;" aria-label="Karnataka district quick filters">${distButtons}</div>
      `;
      box.querySelectorAll(".ka-dist-pill").forEach((btn) => {
        btn.addEventListener("click", async () => {
          fState.value = "Karnataka";
          await refreshDistricts();
          fDistrict.value = btn.getAttribute("data-district") || "";
          await runSearch(1);
        });
      });
    } catch {
      box.innerHTML = '<span class="muted">Karnataka coverage summary currently unavailable.</span>';
    }
  }
});
