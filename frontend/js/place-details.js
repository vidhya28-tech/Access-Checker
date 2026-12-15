/**
 * Place Details page: displays full facility matrix, map pin, evidence, reports, and history.
 */

document.addEventListener("DOMContentLoaded", async () => {
  const container = document.getElementById("place-detail-root");
  const params = new URLSearchParams(window.location.search);
  const placeId = params.get("id");

  if (!placeId || !/^\d+$/.test(placeId)) {
    container.innerHTML = '<div class="alert alert-error">Missing or invalid place ID. <a href="/pages/explore.html">Return to Explore Places</a>.</div>';
    return;
  }

  try {
    const res = await AccessAPI.request(`/api/places/${placeId}`);
    const p = res.place;
    const loc = [p.address, p.locality, p.city, p.district, p.state, p.pincode].filter(Boolean).join(", ");

    container.innerHTML = `
      <div style="margin-bottom:1rem;">
        <a href="/pages/explore.html">&larr; Back to Explore Places</a>
      </div>

      <section class="card section">
        <div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:1rem;align-items:flex-start;">
          <div>
            <div style="display:flex;gap:0.45rem;flex-wrap:wrap;margin-bottom:0.6rem;">
              <span class="origin-tag">${AccessAPI.escapeHtml(p.category_name)}${p.subcategory_name ? ` / ${AccessAPI.escapeHtml(p.subcategory_name)}` : ""}</span>
              <span class="origin-tag">${AccessAPI.escapeHtml(AccessAPI.originLabel(p.record_origin))}</span>
              <span class="origin-tag">Place Status: ${AccessAPI.escapeHtml(p.verification_status)}${p.dataset_verified_label ? ` (${AccessAPI.escapeHtml(p.dataset_verified_label)})` : ""}</span>
            </div>
            <h1>${AccessAPI.escapeHtml(p.name)}</h1>
            ${p.local_name ? `<p class="muted" style="margin-top:-0.3rem;font-size:1.05rem;">${AccessAPI.escapeHtml(p.local_name)}</p>` : ""}
            <p class="lead">${AccessAPI.escapeHtml(loc || p.state)}</p>
            <p class="muted">
              Coordinates: <code>${p.latitude}, ${p.longitude}</code> &bull;
              Source: ${AccessAPI.escapeHtml(p.data_source_name || "Platform Record")} &bull;
              Last discovered: ${AccessAPI.escapeHtml(p.last_discovered_at || "Initial import")} &bull;
              Last updated: ${AccessAPI.escapeHtml(p.updated_at || "N/A")}
            </p>
            <p class="muted" style="margin-top:0.35rem;">
              <strong>Official Website:</strong> ${p.website ? `<a href="${AccessAPI.escapeHtml(p.website)}" target="_blank" rel="noopener noreferrer">${AccessAPI.escapeHtml(p.website)}</a>` : "Not available from current sources"} &bull;
              <strong>Phone:</strong> ${AccessAPI.escapeHtml(p.phone || "Not available from current sources")} &bull;
              <strong>Email:</strong> ${AccessAPI.escapeHtml(p.email || "Not available from current sources")} &bull;
              <strong>Opening Hours:</strong> ${AccessAPI.escapeHtml(p.opening_hours || "Not available from current sources")}
              ${p.google_rating ? ` &bull; <strong>Google Rating (External):</strong> ${p.google_rating}/5 (${p.google_user_ratings_total || 0} reviews)` : ""}
            </p>
          </div>
          <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
            <button type="button" id="refresh-discovery-btn" class="btn btn-secondary">Re-run Accessibility Research</button>
            <a class="btn btn-primary" href="/pages/submit-report.html?place_id=${p.id}&type=accessibility_observation">Submit Accessibility Observation</a>
            <a class="btn btn-outline" href="/pages/submit-report.html?place_id=${p.id}&type=incorrect_info">Report Incorrect Information</a>
          </div>
        </div>
        <p class="help-text" style="margin-top:0.5rem;">
          <strong>Research Pipeline Status:</strong> ${AccessAPI.escapeHtml(p.research_status || "not_started")}
          ${p.last_researched_at ? ` &bull; Last researched: ${AccessAPI.escapeHtml(p.last_researched_at)}` : ""}
        </p>
        <div id="discovery-refresh-feedback" aria-live="polite"></div>
      </section>

      <div class="grid grid-2 section">
        <section class="card">
          <h2>Geographic Map Location &amp; Route Directions</h2>
          <div id="detail-map" class="map-container map-container-sm" aria-label="Interactive map showing place coordinates"></div>
          <div style="margin-top:0.65rem;display:flex;gap:0.5rem;flex-wrap:wrap;align-items:center;">
            <button type="button" id="route-my-loc-btn" class="btn btn-secondary btn-sm">Get Directions from My Location</button>
            <a href="https://www.openstreetmap.org/directions?to=${encodeURIComponent(`${p.latitude},${p.longitude}`)}" target="_blank" rel="noopener noreferrer" class="btn btn-outline btn-sm">OpenStreetMap Directions</a>
          </div>
          <div id="route-feedback" aria-live="polite" style="margin-top:0.5rem;"></div>
          <p class="help-text" style="margin-top:0.5rem;">Map marker shows the identified geographic location (&copy; OpenStreetMap). Navigation routing is strictly separate from accessibility verification.</p>
        </section>

        <section class="card">
          <h2>Source &amp; Verification Details</h2>
          <p><strong>Data Source:</strong> ${AccessAPI.escapeHtml(p.data_source_name || "Community / Platform")}</p>
          <p><strong>Attribution:</strong> ${AccessAPI.escapeHtml(p.data_source_attribution || "Access-Checker contributors")}</p>
          <p><strong>Licence:</strong> ${AccessAPI.escapeHtml(p.data_source_license || "Platform Terms")}</p>
          ${
            p.external_references && p.external_references.length
              ? `<h3>External References</h3><ul>${p.external_references
                  .map(
                    (r) =>
                      `<li>${AccessAPI.escapeHtml(r.source_name)}: ${
                        r.external_url
                          ? `<a href="${AccessAPI.escapeHtml(r.external_url)}" target="_blank" rel="noopener noreferrer"><code>${AccessAPI.escapeHtml(r.external_id)}</code></a>`
                          : `<code>${AccessAPI.escapeHtml(r.external_id)}</code>`
                      }</li>`
                  )
                  .join("")}</ul>`
              : ""
          }
          ${
            p.osm_tag_hints && p.osm_tag_hints.length
              ? `<h3>OSM-Reported Accessibility Tags (Unverified)</h3>
                 <p class="help-text">These raw OpenStreetMap tags are unverified source hints only and do not verify any facility.</p>
                 <ul>${p.osm_tag_hints
                   .map(
                     (h) =>
                       `<li><strong>${AccessAPI.escapeHtml(h.facility_name)}</strong>: <code>${AccessAPI.escapeHtml(JSON.stringify(h.raw_tags))}</code> — ${AccessAPI.escapeHtml(h.interpretation)}</li>`
                   )
                   .join("")}</ul>`
              : ""
          }
        </section>
      </div>

      <section class="section">
        <h2>Accessibility Journey (5 Stages) &mdash; <span class="origin-tag">${AccessAPI.escapeHtml(p.survey_status_label || "Information unavailable")}</span></h2>
        <p class="muted">Follows the 5-stage physical journey model (Parking &rarr; Approach &rarr; Entrance &rarr; Internal Routes &rarr; Toilet). Only genuinely recorded survey answers are shown; unrecorded stages remain <strong>Information unavailable</strong> and are never inferred.</p>
        <div class="grid grid-2">
          ${(p.accessibility_journey || [])
            .map(
              (stage) => `
              <article class="card">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;margin-bottom:0.4rem;">
                  <h3 style="margin:0;">${stage.step}. ${AccessAPI.escapeHtml(stage.journey_category)}</h3>
                  <span class="status-badge ${stage.status === "Completed" ? "status-available" : (stage.status === "Partial" ? "status-not-verified" : "status-not-verified")}">${AccessAPI.escapeHtml(stage.status)}</span>
                </div>
                <p class="muted" style="margin:0 0 0.6rem;">${AccessAPI.escapeHtml(stage.description)}</p>
                ${
                  stage.questions && stage.questions.length
                    ? `<ul style="margin:0;padding-left:1.1rem;">${stage.questions
                        .map(
                          (q) =>
                            `<li style="margin-bottom:0.35rem;"><strong>${AccessAPI.escapeHtml(q.question_text)}:</strong> ${AccessAPI.escapeHtml(q.answer_value)}${
                              q.mapped_facility_name ? ` <small class="muted">[Maps to: ${AccessAPI.escapeHtml(q.mapped_facility_name)}]</small>` : ""
                            }${q.survey_date ? ` <small class="muted">(${AccessAPI.escapeHtml(q.survey_date)})</small>` : ""}</li>`
                        )
                        .join("")}</ul>`
                    : '<p class="muted" style="margin:0;"><em>Information unavailable</em> (no survey questions/answers recorded yet).</p>'
                }
              </article>
            `
            )
            .join("")}
        </div>
      </section>

      <section class="section">
        <h2>All 14 Accessibility Facilities — Discovered vs. Verified Information</h2>
        ${
          !p.has_verified_accessibility && !p.has_any_facility_observations
            ? `<div class="alert alert-warning" style="margin-bottom:0.85rem;">
                 <strong>No Verified Facility Information Yet:</strong>
                 Accessibility information is not available for this place yet. This feature will be implemented in a future update. You can help by submitting accessibility observations and supporting photographs.
               </div>`
            : ""
        }
        <div class="alert alert-info">
          <strong>What Sources Report vs. What Is Independently Verified:</strong>
          Discovered OSM tags, institutional website statements, and public PDFs are displayed below for transparency,
          but remain <strong>NOT VERIFIED</strong> until backed by moderator-approved evidence.
          &ldquo;No evidence found in available sources&rdquo; never proves a facility does not exist.
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Facility Name</th>
                <th>Verification Status</th>
                <th>Discovered Information</th>
                <th>Evidence Description</th>
                <th>Evidence Source &amp; URL</th>
                <th>Retrieval Date</th>
                <th>Evidence Date</th>
                <th>Moderator Review Status</th>
              </tr>
            </thead>
            <tbody>
              ${p.facilities
                .map(
                  (f) => `
                  <tr>
                    <td>
                      <strong>${AccessAPI.escapeHtml(f.facility_name || f.name)}</strong><br/>
                      <span class="muted">${AccessAPI.escapeHtml(f.description)}</span>
                    </td>
                    <td>
                      ${AccessAPI.statusBadgeHtml(f.status)}<br/>
                      <small><strong>${AccessAPI.escapeHtml(f.display_label || "")}</strong></small>
                      ${f.verification_method ? `<br/><small class="muted">Method: ${AccessAPI.escapeHtml(f.verification_method)}</small>` : ""}
                    </td>
                    <td>${AccessAPI.escapeHtml(f.discovered_information || "No evidence found in available sources.")}</td>
                    <td>
                      ${AccessAPI.escapeHtml(f.evidence_description || f.limitations_note || "No evidence found in available sources.")}
                      ${f.conflict_notes ? `<br/><small class="muted"><strong>Conflict:</strong> ${AccessAPI.escapeHtml(f.conflict_notes)}</small>` : ""}
                    </td>
                    <td>
                      <strong>${AccessAPI.escapeHtml(f.evidence_source || "None")}</strong>
                      ${
                        f.source_url
                          ? `<br/><a href="${AccessAPI.escapeHtml(f.source_url)}" target="_blank" rel="noopener noreferrer">Open Source</a>`
                          : ""
                      }
                    </td>
                    <td>${AccessAPI.escapeHtml(f.retrieval_date || "—")}</td>
                    <td>${AccessAPI.escapeHtml(f.evidence_date || f.last_verified_date || "—")}</td>
                    <td>
                      <strong>${AccessAPI.escapeHtml(f.moderator_review_status || "not_reviewed")}</strong>
                      ${f.reviewer_name ? `<br/><small class="muted">Reviewer: ${AccessAPI.escapeHtml(f.reviewer_name)}</small>` : ""}
                    </td>
                  </tr>
                `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </section>

      <div class="grid grid-2 section">
        <section class="card">
          <h2>Supporting Evidence</h2>
          ${
            p.evidence_files && p.evidence_files.length
              ? `<div class="grid grid-2">${p.evidence_files
                  .map(
                    (ev) => `
                    <figure style="margin:0;">
                      <img src="/uploads/${encodeURIComponent(ev.stored_path)}" alt="${AccessAPI.escapeHtml(ev.caption || ev.file_name)}" style="width:100%;max-height:180px;object-fit:cover;border-radius:6px;border:1px solid var(--border);" />
                      <figcaption class="muted">${AccessAPI.escapeHtml(ev.caption || ev.file_name)} <small>(Photo review: ${AccessAPI.escapeHtml(ev.review_status || "pending")})</small></figcaption>
                    </figure>
                  `
                  )
                  .join("")}</div>`
              : '<p class="muted">No uploaded evidence photos attached to this place yet.</p>'
          }
        </section>

        <section class="card">
          <h2>Approved Community Reports</h2>
          ${
            p.approved_community_reports && p.approved_community_reports.length
              ? `<ul>${p.approved_community_reports
                  .map(
                    (r) =>
                      `<li><strong>${AccessAPI.escapeHtml(r.facility_name || r.report_type)}</strong> (${AccessAPI.escapeHtml(r.proposed_status || r.report_type)}): ${AccessAPI.escapeHtml(r.notes)} — <em>by ${AccessAPI.escapeHtml(r.contributor_name)}</em></li>`
                  )
                  .join("")}</ul>`
              : '<p class="muted">No approved community reports yet.</p>'
          }
        </section>
      </div>

      <section class="card section">
        <h2>Official Website &amp; External Discovery Extracts (Unverified)</h2>
        <p class="muted">Public snippets and document links extracted from official websites remain <strong>NOT VERIFIED</strong> until reviewed by a moderator. Old infrastructure documents are not proof of current usability.</p>
        ${
          p.discovered_evidence && p.discovered_evidence.length
            ? `<div class="table-wrap"><table><thead><tr><th>Facility</th><th>Snippet &amp; Confidence / Limitations</th><th>Source Document</th><th>Retrieved</th><th>Review Status</th></tr></thead><tbody>
                ${p.discovered_evidence
                  .map(
                    (de) => `<tr>
                      <td><strong>${AccessAPI.escapeHtml(de.facility_name || "General")}</strong></td>
                      <td>${AccessAPI.escapeHtml(de.evidence_snippet)}<br/><small class="muted">${AccessAPI.escapeHtml(de.confidence_note)}</small></td>
                      <td><a href="${AccessAPI.escapeHtml(de.source_url)}" target="_blank" rel="noopener noreferrer">${AccessAPI.escapeHtml(de.document_title || de.source_url)}</a>${de.document_date_hint ? `<br/><small>Year hint: ${AccessAPI.escapeHtml(de.document_date_hint)}</small>` : ""}</td>
                      <td>${AccessAPI.escapeHtml(de.retrieval_date)}</td>
                      <td><strong>${AccessAPI.escapeHtml(de.review_status)}</strong></td>
                    </tr>`
                  )
                  .join("")}
              </tbody></table></div>`
            : '<p class="muted">No website accessibility extracts stored yet. Click "Refresh Website Accessibility Info" above if an official website is listed.</p>'
        }
      </section>

      <section class="card section">
        <h2>Verification History</h2>
        ${
          p.verification_history && p.verification_history.length
            ? `<div class="table-wrap"><table><thead><tr><th>Date</th><th>Facility</th><th>Change</th><th>Action</th><th>Notes</th></tr></thead><tbody>
                ${p.verification_history
                  .map(
                    (h) => `<tr>
                      <td>${AccessAPI.escapeHtml(h.created_at)}</td>
                      <td>${AccessAPI.escapeHtml(h.facility_name || "Place-level")}</td>
                      <td>${AccessAPI.escapeHtml(h.previous_status || "—")} &rarr; <strong>${AccessAPI.escapeHtml(h.new_status)}</strong></td>
                      <td>${AccessAPI.escapeHtml(h.action_type)}</td>
                      <td>${AccessAPI.escapeHtml(h.notes || "")}</td>
                    </tr>`
                  )
                  .join("")}
              </tbody></table></div>`
            : '<p class="muted">No verification history entries recorded yet.</p>'
        }
      </section>
    `;

    const refreshBtn = document.getElementById("refresh-discovery-btn");
    const refreshFeedback = document.getElementById("discovery-refresh-feedback");
    if (refreshBtn) {
      refreshBtn.addEventListener("click", async () => {
        refreshBtn.disabled = true;
        refreshFeedback.innerHTML = '<div class="alert alert-info">Running universal accessibility research across permitted sources...</div>';
        try {
          const r = await AccessAPI.request(`/api/places/${p.id}/refresh-discovery?force=1`, { method: "POST" });
          const cnt = (r.enrichment && r.enrichment.extracted) || 0;
          refreshFeedback.innerHTML = `<div class="alert alert-success">Accessibility research complete (${cnt} new evidence item(s) queued for moderator review). Reloading...</div>`;
          setTimeout(() => window.location.reload(), 800);
        } catch (err) {
          refreshFeedback.innerHTML = `<div class="alert alert-error">${AccessAPI.escapeHtml(err.message)}</div>`;
          refreshBtn.disabled = false;
        }
      });
    }

    if (typeof L !== "undefined") {
      const map = L.map("detail-map").setView([p.latitude, p.longitude], 15);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(map);
      L.marker([p.latitude, p.longitude]).addTo(map).bindPopup(AccessAPI.escapeHtml(p.name)).openPopup();

      const routeBtn = document.getElementById("route-my-loc-btn");
      const routeFeedback = document.getElementById("route-feedback");
      let routeLayer = null;
      if (routeBtn && routeFeedback) {
        routeBtn.addEventListener("click", () => {
          if (!navigator.geolocation) {
            routeFeedback.innerHTML = '<div class="alert alert-warning">Geolocation is not supported by your browser.</div>';
            return;
          }
          routeFeedback.innerHTML = '<div class="alert alert-info">Requesting your location to check routing service...</div>';
          navigator.geolocation.getCurrentPosition(
            async (pos) => {
              try {
                const res = await AccessAPI.request(
                  `/api/places/${p.id}/route?origin_lat=${pos.coords.latitude}&origin_lon=${pos.coords.longitude}`
                );
                if (!res.available) {
                  routeFeedback.innerHTML = `
                    <div class="alert alert-warning">
                      ${AccessAPI.escapeHtml(res.message)}
                      ${res.external_osm_directions_url ? `<br/><a href="${AccessAPI.escapeHtml(res.external_osm_directions_url)}" target="_blank" rel="noopener noreferrer">Open external OpenStreetMap Directions</a>` : ""}
                      <br/><small class="muted">${AccessAPI.escapeHtml(res.accessibility_notice || "")}</small>
                    </div>
                  `;
                  return;
                }
                if (routeLayer) map.removeLayer(routeLayer);
                if (res.geometry) {
                  routeLayer = L.geoJSON(res.geometry, { style: { color: "#1d5e45", weight: 5 } }).addTo(map);
                  map.fitBounds(routeLayer.getBounds(), { padding: [25, 25] });
                }
                const km = (Number(res.distance_meters || 0) / 1000).toFixed(2);
                const mins = Math.round(Number(res.duration_seconds || 0) / 60);
                routeFeedback.innerHTML = `
                  <div class="alert alert-success">
                    <strong>Route found:</strong> ${km} km (~${mins} min driving).<br/>
                    <small class="muted">${AccessAPI.escapeHtml(res.accessibility_notice || "")}</small>
                  </div>
                `;
              } catch (err) {
                routeFeedback.innerHTML = `<div class="alert alert-error">${AccessAPI.escapeHtml(err.message)}</div>`;
              }
            },
            (err) => {
              routeFeedback.innerHTML = `<div class="alert alert-warning">Location access declined/unavailable (${AccessAPI.escapeHtml(err.message)}).</div>`;
            },
            { timeout: 10000 }
          );
        });
      }
    }
  } catch (err) {
    container.innerHTML = `<div class="alert alert-error">${AccessAPI.escapeHtml(err.message)}</div>`;
  }
});
