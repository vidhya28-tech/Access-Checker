/**
 * Home page logic: loads states, categories, and recently updated real DB places.
 */

document.addEventListener("DOMContentLoaded", async () => {
  const searchForm = document.getElementById("home-search-form");
  const stateSelect = document.getElementById("home-state");
  const categorySelect = document.getElementById("home-category");
  const categoriesGrid = document.getElementById("home-categories-grid");
  const recentGrid = document.getElementById("home-recent-places");

  if (searchForm) {
    searchForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const params = new URLSearchParams();
      const q = document.getElementById("home-query").value.trim();
      const state = stateSelect.value;
      const category = categorySelect.value;
      if (q) params.set("q", q);
      if (state) params.set("state", state);
      if (category) params.set("category", category);
      window.location.href = `/pages/explore.html?${params.toString()}`;
    });
  }

  try {
    const [stRes, catRes] = await Promise.all([
      AccessAPI.request("/api/locations/states"),
      AccessAPI.request("/api/categories"),
    ]);

    if (stateSelect && Array.isArray(stRes.states)) {
      stRes.states.forEach((st) => {
        const opt = document.createElement("option");
        opt.value = st;
        opt.textContent = st;
        stateSelect.appendChild(opt);
      });
    }

    if (categorySelect && Array.isArray(catRes.categories)) {
      catRes.categories.forEach((cat) => {
        const opt = document.createElement("option");
        opt.value = cat.slug;
        opt.textContent = cat.name;
        categorySelect.appendChild(opt);
      });
    }

    if (categoriesGrid && Array.isArray(catRes.categories)) {
      categoriesGrid.innerHTML = catRes.categories
        .map(
          (cat) => `
          <a href="/pages/explore.html?category=${encodeURIComponent(cat.slug)}" class="card" style="text-decoration:none;color:inherit;display:block;">
            <h3>${AccessAPI.escapeHtml(cat.name)}</h3>
            <p class="muted" style="margin:0;">${AccessAPI.escapeHtml(cat.description || "")}</p>
          </a>
        `
        )
        .join("");
    }
  } catch (err) {
    if (categoriesGrid) {
      categoriesGrid.innerHTML = `<div class="alert alert-warning">${AccessAPI.escapeHtml(err.message)}</div>`;
    }
  }

  if (recentGrid) {
    try {
      const placesRes = await AccessAPI.request("/api/places?page=1&page_size=6&sort=updated_desc");
      const items = placesRes.items || [];
      if (!items.length) {
        recentGrid.innerHTML = `
          <div class="card card-cream">
            <h3>No places loaded in database yet</h3>
            <p class="muted" style="margin:0;">Run the dataset import script or submit a public place to populate real records. Access-Checker never displays fabricated statistics or placeholder places.</p>
          </div>
        `;
      } else {
        recentGrid.innerHTML = items
          .map(
            (p) => `
            <article class="card">
              <div style="display:flex;justify-content:space-between;gap:0.5rem;align-items:flex-start;">
                <span class="origin-tag">${AccessAPI.escapeHtml(p.category_name)}</span>
                <span class="origin-tag">${AccessAPI.escapeHtml(p.origin_tier === "verified_accessibility" ? "Verified Accessibility" : (p.origin_tier === "accessibility_dataset" ? "Accessibility Dataset" : AccessAPI.originLabel(p.record_origin)))}</span>
              </div>
              <h3 style="margin-top:0.65rem;">
                <a href="/pages/place-details.html?id=${p.id}">${AccessAPI.escapeHtml(p.name)}</a>
              </h3>
              <p class="muted">${AccessAPI.escapeHtml([p.city, p.district, p.state].filter(Boolean).join(", "))}<br/><small>Source: ${AccessAPI.escapeHtml(p.data_source_name || "Platform Record")}</small></p>
              <div style="display:flex;flex-wrap:wrap;gap:0.4rem;">
                <span class="status-badge status-available">${p.available_count} Available</span>
                <span class="status-badge status-unavailable">${p.unavailable_count} Unavailable</span>
                <span class="status-badge status-not-verified">${p.not_verified_count} Not Verified</span>
              </div>
            </article>
          `
          )
          .join("");
      }
    } catch (err) {
      recentGrid.innerHTML = `<div class="alert alert-warning">${AccessAPI.escapeHtml(err.message)}</div>`;
    }
  }
});
