/**
 * Role dashboards: User Dashboard, Institution Dashboard, and Admin Dashboard.
 */

document.addEventListener("DOMContentLoaded", () => {
  const userDash = document.getElementById("user-dashboard-root");
  const instDash = document.getElementById("institution-dashboard-root");
  const adminDash = document.getElementById("admin-dashboard-root");

  document.addEventListener("access:session-ready", async (ev) => {
    const sess = ev.detail;

    if (userDash) {
      if (!sess.authenticated) {
        userDash.innerHTML = '<div class="alert alert-warning">Please <a href="/pages/sign-in.html">Sign In</a> to view your dashboard.</div>';
        return;
      }
      await loadUserDashboard(userDash, sess.user);
    }

    if (instDash) {
      if (!sess.authenticated || (sess.user.role !== "institution" && sess.user.role !== "admin")) {
        instDash.innerHTML = '<div class="alert alert-warning">Institution role required. Please <a href="/pages/sign-in.html">Sign In</a> with an Institution account.</div>';
        return;
      }
      await loadInstitutionDashboard(instDash, sess);
    }

    if (adminDash) {
      if (!sess.authenticated || sess.user.role !== "admin") {
        adminDash.innerHTML = '<div class="alert alert-error">Administrator access required. Please <a href="/pages/sign-in.html">Sign In</a> with an Admin account.</div>';
        return;
      }
      await loadAdminDashboard(adminDash);
    }
  });
});

async function loadUserDashboard(root, user) {
  const reportsEl = document.getElementById("user-reports-table");
  const sugsEl = document.getElementById("user-suggestions-table");
  const profileEl = document.getElementById("user-profile-summary");
  profileEl.innerHTML = `
    <p><strong>Name:</strong> ${AccessAPI.escapeHtml(user.full_name)}</p>
    <p><strong>Email:</strong> ${AccessAPI.escapeHtml(user.email)}</p>
    <p><strong>Role:</strong> ${AccessAPI.escapeHtml(user.role)}</p>
  `;

  async function refreshUserLists() {
    try {
      const [repRes, sugRes] = await Promise.all([
        AccessAPI.request("/api/community/reports/mine"),
        AccessAPI.request("/api/community/suggestions/mine"),
      ]);
      const items = repRes.items || [];
      if (!items.length) {
        reportsEl.innerHTML = '<p class="muted">You have not submitted any reports yet. Use <a href="/pages/submit-place.html">Submit a Place</a> or <a href="/pages/submit-report.html">Report Accessibility</a>.</p>';
      } else {
        reportsEl.innerHTML = `
          <div class="table-wrap">
            <table>
              <thead><tr><th>ID</th><th>Type</th><th>Place</th><th>Facility / Status</th><th>Evidence Photos</th><th>Review Status</th><th>Admin Feedback</th><th>Actions</th></tr></thead>
              <tbody>
                ${items
                  .map((r) => {
                    const canEdit = r.status === "pending" || r.status === "more_info_needed";
                    const canWithdraw = canEdit || r.status === "under_review";
                    const photos = (r.evidence_files || []).length
                      ? r.evidence_files
                          .map((ev) => `<a href="/uploads/${encodeURIComponent(ev.stored_path)}" target="_blank" rel="noopener">${AccessAPI.escapeHtml(ev.file_name)}</a> (${AccessAPI.escapeHtml(ev.review_status || "pending")})`)
                          .join("<br/>")
                      : '<span class="muted">None</span>';
                    return `<tr>
                      <td>#${r.id}</td>
                      <td>${AccessAPI.escapeHtml(r.report_type)}</td>
                      <td>${r.place_id ? `<a href="/pages/place-details.html?id=${r.place_id}">${AccessAPI.escapeHtml(r.place_name || `Place #${r.place_id}`)}</a>` : "Proposed New Place"}</td>
                      <td>${AccessAPI.escapeHtml(r.facility_name || "General")} ${r.proposed_status ? AccessAPI.statusBadgeHtml(r.proposed_status) : ""}</td>
                      <td>${photos}</td>
                      <td><strong>${AccessAPI.escapeHtml(r.status)}</strong></td>
                      <td>${AccessAPI.escapeHtml(r.review_comments || "Awaiting review")}</td>
                      <td>
                        ${canEdit ? `<button class="btn btn-outline btn-sm" onclick="editMyReport(${r.id}, ${JSON.stringify(r.notes || "")})">Edit</button>` : ""}
                        ${canWithdraw ? `<button class="btn btn-danger btn-sm" onclick="withdrawMyReport(${r.id})">Withdraw</button>` : '<span class="muted">—</span>'}
                      </td>
                    </tr>`;
                  })
                  .join("")}
              </tbody>
            </table>
          </div>
        `;
      }

      if (sugsEl) {
        const sugs = sugRes.items || [];
        if (!sugs.length) {
          sugsEl.innerHTML = '<p class="muted">No community suggestions submitted yet. Visit <a href="/pages/community.html">Community</a> to suggest improvements or corrections.</p>';
        } else {
          sugsEl.innerHTML = `
            <div class="table-wrap">
              <table>
                <thead><tr><th>ID</th><th>Type</th><th>Title &amp; Place</th><th>Status</th><th>Admin Response</th></tr></thead>
                <tbody>
                  ${sugs
                    .map(
                      (s) => `<tr>
                        <td>#${s.id}</td>
                        <td>${AccessAPI.escapeHtml(s.suggestion_type)}</td>
                        <td><strong>${AccessAPI.escapeHtml(s.title)}</strong>${s.place_id ? `<br/><a href="/pages/place-details.html?id=${s.place_id}">${AccessAPI.escapeHtml(s.place_name || `#${s.place_id}`)}</a>` : ""}</td>
                        <td><strong>${AccessAPI.escapeHtml(s.status)}</strong></td>
                        <td>${AccessAPI.escapeHtml(s.admin_response || "Awaiting review")}</td>
                      </tr>`
                    )
                    .join("")}
                </tbody>
              </table>
            </div>
          `;
        }
      }
    } catch (err) {
      reportsEl.innerHTML = `<div class="alert alert-error">${AccessAPI.escapeHtml(err.message)}</div>`;
    }
  }

  window.editMyReport = async (id, currentNotes) => {
    const updated = window.prompt("Update your report description / evidence details (min 5 characters):", currentNotes || "");
    if (!updated || updated.trim().length < 5) return;
    await AccessAPI.request(`/api/community/reports/${id}`, {
      method: "PATCH",
      body: { notes: updated.trim() },
    });
    await refreshUserLists();
  };

  window.withdrawMyReport = async (id) => {
    if (!window.confirm(`Withdraw report #${id}?`)) return;
    await AccessAPI.request(`/api/community/reports/${id}/withdraw`, { method: "POST" });
    await refreshUserLists();
  };

  await refreshUserLists();
}

async function loadInstitutionDashboard(_root, _sess) {
  const profileForm = document.getElementById("inst-profile-form");
  const profileFeedback = document.getElementById("inst-profile-feedback");
  const subForm = document.getElementById("inst-submission-form");
  const subFeedback = document.getElementById("inst-sub-feedback");
  const subsTable = document.getElementById("inst-submissions-list");
  const stateSel = document.getElementById("inst-state");
  const catSel = document.getElementById("inst-place-cat");
  const facSel = document.getElementById("inst-fac-id");
  const placeStateSel = document.getElementById("inst-place-state");

  try {
    const [stRes, catRes, facRes, profRes] = await Promise.all([
      AccessAPI.request("/api/locations/states"),
      AccessAPI.request("/api/categories"),
      AccessAPI.request("/api/facilities"),
      AccessAPI.request("/api/institution/profile"),
    ]);

    (stRes.states || []).forEach((st) => {
      [stateSel, placeStateSel].forEach((sel) => {
        if (!sel) return;
        const opt = document.createElement("option");
        opt.value = st;
        opt.textContent = st;
        sel.appendChild(opt);
      });
    });

    (catRes.categories || []).forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.id;
      opt.textContent = c.name;
      catSel.appendChild(opt);
    });

    (facRes.facilities || []).forEach((f) => {
      const opt = document.createElement("option");
      opt.value = f.id;
      opt.textContent = f.name;
      facSel.appendChild(opt);
    });

    const inst = profRes.institution;
    if (inst) {
      document.getElementById("inst-org-name").value = inst.organization_name || "";
      document.getElementById("inst-type").value = inst.institution_type || "";
      document.getElementById("inst-reg-no").value = inst.registration_number || "";
      document.getElementById("inst-email").value = inst.official_email || "";
      document.getElementById("inst-phone").value = inst.phone || "";
      document.getElementById("inst-city").value = inst.city || "";
      stateSel.value = inst.state || "";
      document.getElementById("inst-ver-badge").textContent = `Verification status: ${inst.verification_status}`;
    }
  } catch (err) {
    profileFeedback.innerHTML = `<div class="alert alert-error">${AccessAPI.escapeHtml(err.message)}</div>`;
  }

  async function refreshInstSubmissions() {
    try {
      const res = await AccessAPI.request("/api/institution/submissions");
      const items = res.items || [];
      if (!items.length) {
        subsTable.innerHTML = '<p class="muted">No institution submissions recorded yet.</p>';
        return;
      }
      subsTable.innerHTML = `
        <div class="table-wrap">
          <table>
            <thead><tr><th>ID</th><th>Type</th><th>Place</th><th>Status</th><th>Review Comments</th><th>Submitted</th></tr></thead>
            <tbody>
              ${items
                .map(
                  (s) => `<tr>
                    <td>#${s.id}</td>
                    <td>${AccessAPI.escapeHtml(s.submission_type)}</td>
                    <td>${s.place_id ? `<a href="/pages/place-details.html?id=${s.place_id}">${AccessAPI.escapeHtml(s.place_name || `#${s.place_id}`)}</a>` : "New Place"}</td>
                    <td><strong>${AccessAPI.escapeHtml(s.status)}</strong></td>
                    <td>${AccessAPI.escapeHtml(s.review_comments || "Pending review")}</td>
                    <td>${AccessAPI.escapeHtml(s.created_at)}</td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      `;
    } catch (err) {
      subsTable.innerHTML = `<div class="alert alert-error">${AccessAPI.escapeHtml(err.message)}</div>`;
    }
  }

  profileForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    profileFeedback.innerHTML = "";
    try {
      const res = await AccessAPI.request("/api/institution/profile", {
        method: "PUT",
        body: {
          organization_name: document.getElementById("inst-org-name").value.trim(),
          institution_type: document.getElementById("inst-type").value.trim(),
          registration_number: document.getElementById("inst-reg-no").value.trim(),
          official_email: document.getElementById("inst-email").value.trim(),
          phone: document.getElementById("inst-phone").value.trim(),
          city: document.getElementById("inst-city").value.trim(),
          state: stateSel.value,
        },
      });
      profileFeedback.innerHTML = `<div class="alert alert-success">${AccessAPI.escapeHtml(res.message)}</div>`;
    } catch (err) {
      profileFeedback.innerHTML = `<div class="alert alert-error">${AccessAPI.escapeHtml(err.message)}</div>`;
    }
  });

  subForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    subFeedback.innerHTML = "";
    const subType = document.getElementById("inst-sub-type").value;
    const payload = {
      submission_type: subType,
      place_id: document.getElementById("inst-existing-place-id").value.trim() || null,
      name: document.getElementById("inst-place-name").value.trim(),
      category_id: catSel.value,
      city: document.getElementById("inst-place-city").value.trim(),
      state: placeStateSel.value,
      latitude: document.getElementById("inst-place-lat").value.trim(),
      longitude: document.getElementById("inst-place-lon").value.trim(),
      notes: document.getElementById("inst-sub-notes").value.trim(),
      facilities: facSel.value
        ? [{ facility_id: Number(facSel.value), status: document.getElementById("inst-fac-status").value, notes: document.getElementById("inst-sub-notes").value.trim() }]
        : [],
    };
    const fd = new FormData();
    fd.append("payload", JSON.stringify(payload));
    const files = document.getElementById("inst-evidence").files;
    if (files && files.length) {
      for (const f of files) fd.append("evidence", f);
    }
    try {
      const res = await AccessAPI.request("/api/institution/submissions", { method: "POST", body: fd });
      subFeedback.innerHTML = `<div class="alert alert-success">${AccessAPI.escapeHtml(res.message)} (#${res.submission_id})</div>`;
      subForm.reset();
      await refreshInstSubmissions();
    } catch (err) {
      subFeedback.innerHTML = `<div class="alert alert-error">${AccessAPI.escapeHtml(err.message)}</div>`;
    }
  });

  await refreshInstSubmissions();
}

async function loadAdminDashboard(_root) {
  const statsGrid = document.getElementById("admin-stats-grid");
  const conflictsBox = document.getElementById("admin-conflicts-box");
  const reportsBox = document.getElementById("admin-reports-box");
  const reportFilterSel = document.getElementById("admin-report-status-filter");
  const evidenceBox = document.getElementById("admin-evidence-box");
  const suggestionsBox = document.getElementById("admin-suggestions-box");
  const instBox = document.getElementById("admin-inst-box");
  const osmBox = document.getElementById("admin-osm-box");
  const discoveredBox = document.getElementById("admin-discovered-box");
  const usersBox = document.getElementById("admin-users-box");
  const datasetsBox = document.getElementById("admin-datasets-box");
  const auditBox = document.getElementById("admin-audit-box");
  const kaCoverageBox = document.getElementById("karnataka-coverage-box");
  const verifyForm = document.getElementById("admin-verify-form");
  const verifyFeedback = document.getElementById("admin-verify-feedback");
  const facSel = document.getElementById("admin-fac-id");
  const discFilterForm = document.getElementById("admin-disc-filter-form");
  const discFilterState = document.getElementById("disc-filter-state");
  const discFilterCat = document.getElementById("disc-filter-category");
  const discFilterFac = document.getElementById("disc-filter-facility");

  async function initDiscoveredFilterDropdowns() {
    if (!discFilterState || discFilterState.options.length > 1) return;
    const [stRes, catRes] = await Promise.all([
      AccessAPI.request("/api/locations/states"),
      AccessAPI.request("/api/categories"),
    ]);
    (stRes.states || []).forEach((st) => {
      const opt = document.createElement("option");
      opt.value = st;
      opt.textContent = st;
      discFilterState.appendChild(opt);
    });
    (catRes.categories || []).forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.slug;
      opt.textContent = c.name;
      discFilterCat.appendChild(opt);
    });
  }

  function buildDiscoveredQueryUrl() {
    const p = new URLSearchParams();
    const st = discFilterState ? discFilterState.value : "";
    const dist = document.getElementById("disc-filter-district") ? document.getElementById("disc-filter-district").value.trim() : "";
    const cat = discFilterCat ? discFilterCat.value : "";
    const fac = discFilterFac ? discFilterFac.value : "";
    const status = document.getElementById("disc-filter-status") ? document.getElementById("disc-filter-status").value : "pending_review";
    const q = document.getElementById("disc-filter-q") ? document.getElementById("disc-filter-q").value.trim() : "";
    p.set("status", status);
    if (st) p.set("state", st);
    if (dist) p.set("district", dist);
    if (cat) p.set("category", cat);
    if (fac) p.set("facility", fac);
    if (q) p.set("q", q);
    return `/api/admin/discovered-evidence?${p.toString()}`;
  }

  async function refreshAll() {
    await initDiscoveredFilterDropdowns();
    const repStatus = reportFilterSel ? reportFilterSel.value : "";
    const repUrl = repStatus ? `/api/admin/reports?status=${encodeURIComponent(repStatus)}` : "/api/admin/reports";
    const [stRes, kaRes, confRes, repRes, evRes, sugRes, isubRes, osmRes, discRes, usrRes, dsRes, audRes, facRes] = await Promise.all([
      AccessAPI.request("/api/admin/stats"),
      AccessAPI.request("/api/places/karnataka-coverage"),
      AccessAPI.request("/api/admin/conflicts"),
      AccessAPI.request(repUrl),
      AccessAPI.request("/api/admin/evidence"),
      AccessAPI.request("/api/admin/suggestions"),
      AccessAPI.request("/api/admin/institution-submissions"),
      AccessAPI.request("/api/admin/osm-candidates"),
      AccessAPI.request(buildDiscoveredQueryUrl()),
      AccessAPI.request("/api/admin/users"),
      AccessAPI.request("/api/admin/datasets"),
      AccessAPI.request("/api/admin/audit-logs"),
      AccessAPI.request("/api/facilities"),
    ]);

    if (facSel && facSel.options.length <= 1) {
      (facRes.facilities || []).forEach((f) => {
        const opt = document.createElement("option");
        opt.value = f.id;
        opt.textContent = f.name;
        facSel.appendChild(opt);
        if (discFilterFac) {
          const opt2 = document.createElement("option");
          opt2.value = f.slug;
          opt2.textContent = f.name;
          discFilterFac.appendChild(opt2);
        }
      });
    }

    const s = stRes.stats;
    statsGrid.innerHTML = `
      <div class="card"><h3>Total Reports</h3><p style="font-size:1.6rem;font-weight:700;margin:0;">${s.total_reports ?? s.pending_submissions}</p><span class="muted">${s.pending_reports || 0} pending / ${s.under_review_reports || 0} under review</span></div>
      <div class="card"><h3>Report Outcomes</h3><p style="font-size:1.3rem;font-weight:700;margin:0;">${s.approved_reports || 0} Approved / ${s.rejected_reports || 0} Rejected</p><span class="muted">${s.more_info_needed_reports || 0} more info needed</span></div>
      <div class="card"><h3>Uploaded Photos</h3><p style="font-size:1.6rem;font-weight:700;margin:0;">${s.total_uploaded_photos || 0}</p><span class="muted">${s.pending_photos || 0} pending / ${s.approved_photos || 0} approved</span></div>
      <div class="card"><h3>Suggestions</h3><p style="font-size:1.6rem;font-weight:700;margin:0;">${s.total_suggestions || 0}</p><span class="muted">${s.pending_suggestions || 0} pending review</span></div>
      <div class="card"><h3>Total Users</h3><p style="font-size:1.6rem;font-weight:700;margin:0;">${s.total_users}</p><span class="muted">${s.verified_observations} verified facility rows</span></div>
      <div class="card"><h3>Total Places</h3><p style="font-size:1.6rem;font-weight:700;margin:0;">${s.total_places}</p><span class="muted">${s.verified_places} verified / ${s.dataset_import_batches} batches</span></div>
    `;

    if (kaCoverageBox && kaRes) {
      const evSum = kaRes.evidence_summary || {};
      const distRows = kaRes.district_counts || [];
      const catRows = kaRes.category_counts || [];
      const facStats = kaRes.facility_verification_stats || [];
      const kaSources = kaRes.data_sources || [];
      const survAn = kaRes.survey_analytics || {};
      const srcCov = kaRes.source_specific_coverage || {};
      const jCatRows = survAn.observations_by_journey_category || [];
      const recentSurvey = survAn.recent_survey_activity || [];
      kaCoverageBox.innerHTML = `
        <div class="grid grid-4" style="margin-bottom:1rem;">
          <div class="card card-sage"><h3>Total Karnataka Places</h3><p style="font-size:1.45rem;font-weight:700;margin:0;">${kaRes.total_karnataka_places}</p><span class="muted">${kaRes.verified_places} place(s) with verified facility data</span></div>
          <div class="card card-sage"><h3>Districts Covered</h3><p style="font-size:1.45rem;font-weight:700;margin:0;">${kaRes.districts_covered} / ${kaRes.total_official_districts}</p><span class="muted">Polygon-validated KGIS boundaries</span></div>
          <div class="card card-sage"><h3>Survey Journeys</h3><p style="font-size:1.25rem;font-weight:700;margin:0;">${survAn.completed_journeys || 0} Completed / ${survAn.partial_journeys || 0} Partial</p><span class="muted">${survAn.no_survey_locations ?? kaRes.total_karnataka_places} without survey responses</span></div>
          <div class="card card-sage"><h3>Recorded Survey Observations</h3><p style="font-size:1.45rem;font-weight:700;margin:0;">${survAn.total_journey_observations || 0}</p><span class="muted">${evSum.pending_review || 0} discovered evidence pending review</span></div>
        </div>
        <div class="alert alert-info" style="margin-bottom:1rem;">
          <strong>Recorded Checks vs. Compliance Verification:</strong> ${AccessAPI.escapeHtml(survAn.analytics_note || "Recorded journeys are distinct from moderator-verified accessibility compliance.")}
          ${srcCov.yta_records === 0 ? " &mdash; <em>Yes to Access bulk download requires submitting the APD Dataset Download Form &amp; accepting the APD Open Data Licence (https://yestoaccess.in/); 0 unauthorized YTA records scraped.</em>" : ""}
        </div>
        <details style="margin-bottom:0.85rem;">
          <summary style="cursor:pointer;font-weight:600;">Source-Specific Coverage &amp; 5-Stage Journey Analytics</summary>
          <div class="grid grid-2" style="margin-top:0.5rem;">
            <div class="table-wrap"><table><thead><tr><th>Source Stream (Karnataka)</th><th>Count</th></tr></thead><tbody>
              <tr><td>OpenStreetMap Records (Access-Checker)</td><td>${srcCov.existing_access_checker_osm || 0}</td></tr>
              <tr><td>Govt. of Karnataka KGIS GIS Layers</td><td>${srcCov.karnataka_kgis_government || 0}</td></tr>
              <tr><td>Yes to Access (YTA Authorized Records)</td><td>${srcCov.yta_records || 0}</td></tr>
              <tr><td>Places with Official Website / PDF Extracts</td><td>${srcCov.official_source_research_places || 0}</td></tr>
              <tr><td>Community-Submitted Observations</td><td>${srcCov.community_submitted_places || 0}</td></tr>
            </tbody></table></div>
            <div class="table-wrap"><table><thead><tr><th>Journey Category</th><th>Total Observations</th><th>Answered</th></tr></thead><tbody>
              ${jCatRows.map((jc) => `<tr><td>${AccessAPI.escapeHtml(jc.journey_category)}</td><td>${jc.observation_count}</td><td>${jc.answered_count}</td></tr>`).join("")}
            </tbody></table></div>
          </div>
          ${recentSurvey.length ? `<div class="table-wrap" style="margin-top:0.5rem;"><table><thead><tr><th>Recent Survey Date</th><th>Places Surveyed</th></tr></thead><tbody>${recentSurvey.map((rs) => `<tr><td>${AccessAPI.escapeHtml(rs.survey_date)}</td><td>${rs.places_surveyed}</td></tr>`).join("")}</tbody></table></div>` : '<p class="muted" style="margin-top:0.5rem;">No survey dates recorded in the live database yet.</p>'}
        </details>
        <details style="margin-bottom:0.85rem;">
          <summary style="cursor:pointer;font-weight:600;">District-Wise Karnataka Coverage (${distRows.filter((d) => d.place_count > 0).length} / ${distRows.length} districts)</summary>
          <div class="table-wrap" style="margin-top:0.5rem;"><table><thead><tr><th>District</th><th>Places</th><th>Verified Places</th><th>Action</th></tr></thead><tbody>
            ${distRows.map((d) => `<tr><td>${AccessAPI.escapeHtml(d.district)}</td><td>${d.place_count}</td><td>${d.verified_count}</td><td><a href="/pages/explore.html?state=Karnataka&district=${encodeURIComponent(d.district)}">Explore</a></td></tr>`).join("")}
          </tbody></table></div>
        </details>
        <details style="margin-bottom:0.85rem;">
          <summary style="cursor:pointer;font-weight:600;">Category-Wise &amp; Source Coverage (${catRows.length} Categories)</summary>
          <div class="grid grid-2" style="margin-top:0.5rem;">
            <div class="table-wrap"><table><thead><tr><th>Category</th><th>Karnataka Places</th><th>Verified</th></tr></thead><tbody>
              ${catRows.map((c) => `<tr><td>${AccessAPI.escapeHtml(c.name)}</td><td>${c.place_count}</td><td>${c.verified_count}</td></tr>`).join("")}
            </tbody></table></div>
            <div class="table-wrap"><table><thead><tr><th>Data Source</th><th>Places</th><th>Licence</th><th>Last Updated</th></tr></thead><tbody>
              ${kaSources.map((src) => `<tr><td>${AccessAPI.escapeHtml(src.name)}</td><td>${src.place_count}</td><td>${AccessAPI.escapeHtml(src.license_name)}</td><td><small>${AccessAPI.escapeHtml(src.last_updated || "")}</small></td></tr>`).join("")}
            </tbody></table></div>
          </div>
        </details>
        <details>
          <summary style="cursor:pointer;font-weight:600;">All 14 Accessibility Facilities — Karnataka Verification &amp; Evidence Statistics</summary>
          <div class="table-wrap" style="margin-top:0.5rem;"><table><thead><tr><th>Facility</th><th>Available</th><th>Unavailable</th><th>Not Verified</th><th>Discovered Evidence</th><th>Pending Review</th><th>Conflicting</th></tr></thead><tbody>
            ${facStats.map((f) => `<tr><td>${AccessAPI.escapeHtml(f.name)}</td><td>${f.available_count}</td><td>${f.unavailable_count}</td><td>${f.not_verified_count}</td><td>${f.discovered_evidence_count}</td><td>${f.pending_evidence_count}</td><td>${f.conflicting_evidence_count}</td></tr>`).join("")}
          </tbody></table></div>
        </details>
      `;
    }

    const conflicts = confRes.items || [];
    if (conflictsBox) {
      conflictsBox.innerHTML = conflicts.length
        ? `<div class="table-wrap"><table><thead><tr><th>Place</th><th>Facility</th><th>Status</th><th>Confidence</th><th>Conflict / Limitation</th></tr></thead><tbody>
            ${conflicts
              .map(
                (c) => `<tr>
                  <td><a href="/pages/place-details.html?id=${c.place_id}">${AccessAPI.escapeHtml(c.place_name)}</a></td>
                  <td>${AccessAPI.escapeHtml(c.facility_name)}</td>
                  <td>${AccessAPI.statusBadgeHtml(c.status)}</td>
                  <td>${AccessAPI.escapeHtml(c.confidence_level)}</td>
                  <td>${AccessAPI.escapeHtml(c.conflict_notes || c.limitations_note || "")}</td>
                </tr>`
              )
              .join("")}
          </tbody></table></div>`
        : '<p class="muted">No flagged conflicts or outdated observations.</p>';
    }

    const reports = repRes.items || [];
    reportsBox.innerHTML = reports.length
      ? `<div class="table-wrap"><table><thead><tr><th>ID</th><th>Place &amp; Type</th><th>Submitter &amp; Notes</th><th>Evidence &amp; OSM Tags</th><th>Status</th><th>Actions</th></tr></thead><tbody>
          ${reports
            .map(
              (r) => `<tr>
                <td>#${r.id}</td>
                <td>
                  ${r.place_id ? `<a href="/pages/place-details.html?id=${r.place_id}">${AccessAPI.escapeHtml(r.place_name || `Place #${r.place_id}`)}</a>` : "New Place"}<br/>
                  <span class="origin-tag">${AccessAPI.escapeHtml(r.report_type)}</span>
                  ${r.facility_name ? `<br/><small>${AccessAPI.escapeHtml(r.facility_name)} &rarr; ${AccessAPI.escapeHtml(r.proposed_status || "")}</small>` : ""}
                  ${r.has_conflict ? '<br/><span class="status-badge status-unavailable">CONFLICTS WITH EXISTING</span>' : ""}
                </td>
                <td><strong>${AccessAPI.escapeHtml(r.submitter_name)}</strong><br/>${AccessAPI.escapeHtml(r.notes)}</td>
                <td>
                  ${
                    (r.evidence_files || []).length
                      ? r.evidence_files
                          .map(
                            (ev) => `<a href="/uploads/${encodeURIComponent(ev.stored_path)}" target="_blank" rel="noopener">View ${AccessAPI.escapeHtml(ev.file_name)}</a><br/>`
                          )
                          .join("")
                      : '<span class="muted">No attached photo</span><br/>'
                  }
                  ${
                    (r.osm_tag_hints || []).length
                      ? `<small class="muted">OSM: ${AccessAPI.escapeHtml(r.osm_tag_hints.map((h) => JSON.stringify(h.raw_tags)).join(", "))}</small>`
                      : ""
                  }
                </td>
                <td><strong>${AccessAPI.escapeHtml(r.status)}</strong>${r.current_displayed_status ? `<br/><small class="muted">Displayed: ${AccessAPI.escapeHtml(r.current_displayed_status)}</small>` : ""}</td>
                <td>
                  ${
                    ["pending", "under_review", "more_info_needed"].includes(r.status)
                      ? `<div style="display:flex;gap:0.25rem;flex-wrap:wrap;">
                           ${r.status === "pending" ? `<button class="btn btn-secondary btn-sm" onclick="moderateReport(${r.id}, 'under_review')">Under Review</button>` : ""}
                           <button class="btn btn-primary btn-sm" onclick="moderateReport(${r.id}, 'approve')">Approve</button>
                           <button class="btn btn-outline btn-sm" onclick="moderateReport(${r.id}, 'more_info_needed')">More Info</button>
                           <button class="btn btn-outline btn-sm" onclick="moderateReport(${r.id}, 'flag_conflict')">Conflict</button>
                           <button class="btn btn-danger btn-sm" onclick="moderateReport(${r.id}, 'reject')">Reject</button>
                         </div>`
                      : AccessAPI.escapeHtml(r.review_comments || "Reviewed")
                  }
                </td>
              </tr>`
            )
            .join("")}
        </tbody></table></div>`
      : '<p class="muted">No community reports matching this filter.</p>';

    if (evidenceBox) {
      const evItems = evRes.items || [];
      evidenceBox.innerHTML = evItems.length
        ? `<div class="table-wrap"><table><thead><tr><th>Photo</th><th>Place &amp; Uploader</th><th>Report Type</th><th>Status</th><th>Actions</th></tr></thead><tbody>
            ${evItems
              .map(
                (ev) => `<tr>
                  <td><a href="/uploads/${encodeURIComponent(ev.stored_path)}" target="_blank" rel="noopener"><img src="/uploads/${encodeURIComponent(ev.stored_path)}" alt="${AccessAPI.escapeHtml(ev.caption || ev.file_name)}" style="width:76px;height:56px;object-fit:cover;border-radius:4px;border:1px solid var(--border);" /></a></td>
                  <td>${ev.place_id ? `<a href="/pages/place-details.html?id=${ev.place_id}">${AccessAPI.escapeHtml(ev.place_name || `#${ev.place_id}`)}</a>` : "Unassigned"}<br/><small class="muted">By ${AccessAPI.escapeHtml(ev.uploader_name)} (${AccessAPI.escapeHtml(ev.caption || ev.file_name)})</small></td>
                  <td>${AccessAPI.escapeHtml(ev.report_type || ev.submission_type || "evidence")}</td>
                  <td><strong>${AccessAPI.escapeHtml(ev.review_status || "pending")}</strong>${ev.review_notes ? `<br/><small>${AccessAPI.escapeHtml(ev.review_notes)}</small>` : ""}</td>
                  <td>
                    ${
                      (ev.review_status || "pending") === "pending"
                        ? `<button class="btn btn-primary btn-sm" onclick="moderatePhoto(${ev.id}, 'approve')">Approve</button>
                           <button class="btn btn-danger btn-sm" onclick="moderatePhoto(${ev.id}, 'reject')">Reject</button>`
                        : AccessAPI.escapeHtml(ev.review_notes || "Reviewed")
                    }
                  </td>
                </tr>`
              )
              .join("")}
          </tbody></table></div>`
        : '<p class="muted">No uploaded photo evidence yet.</p>';
    }

    if (suggestionsBox) {
      const sugItems = sugRes.items || [];
      suggestionsBox.innerHTML = sugItems.length
        ? `<div class="table-wrap"><table><thead><tr><th>ID</th><th>Type &amp; Title</th><th>Submitter &amp; Place</th><th>Status</th><th>Actions</th></tr></thead><tbody>
            ${sugItems
              .map(
                (sg) => `<tr>
                  <td>#${sg.id}</td>
                  <td><span class="origin-tag">${AccessAPI.escapeHtml(sg.suggestion_type)}</span><br/><strong>${AccessAPI.escapeHtml(sg.title)}</strong><br/><small>${AccessAPI.escapeHtml(sg.description)}</small></td>
                  <td>${AccessAPI.escapeHtml(sg.submitter_name)}${sg.place_id ? `<br/><a href="/pages/place-details.html?id=${sg.place_id}">${AccessAPI.escapeHtml(sg.place_name || `#${sg.place_id}`)}</a>` : ""}</td>
                  <td><strong>${AccessAPI.escapeHtml(sg.status)}</strong>${sg.admin_response ? `<br/><small>${AccessAPI.escapeHtml(sg.admin_response)}</small>` : ""}</td>
                  <td>
                    ${
                      ["pending", "under_review", "more_info_needed"].includes(sg.status)
                        ? `<div style="display:flex;gap:0.25rem;flex-wrap:wrap;">
                             ${sg.status === "pending" ? `<button class="btn btn-secondary btn-sm" onclick="moderateSuggestion(${sg.id}, 'under_review')">Under Review</button>` : ""}
                             <button class="btn btn-primary btn-sm" onclick="moderateSuggestion(${sg.id}, 'approve')">Approve</button>
                             <button class="btn btn-outline btn-sm" onclick="moderateSuggestion(${sg.id}, 'more_info_needed')">More Info</button>
                             <button class="btn btn-danger btn-sm" onclick="moderateSuggestion(${sg.id}, 'reject')">Reject</button>
                           </div>`
                        : AccessAPI.escapeHtml(sg.admin_response || "Reviewed")
                    }
                  </td>
                </tr>`
              )
              .join("")}
          </tbody></table></div>`
        : '<p class="muted">No community suggestions submitted yet.</p>';
    }

    const isubs = isubRes.items || [];
    instBox.innerHTML = isubs.length
      ? `<div class="table-wrap"><table><thead><tr><th>ID</th><th>Institution</th><th>Type</th><th>Evidence</th><th>Status</th><th>Action</th></tr></thead><tbody>
          ${isubs
            .map(
              (sub) => `<tr>
                <td>#${sub.id}</td>
                <td>${AccessAPI.escapeHtml(sub.organization_name)}</td>
                <td>${AccessAPI.escapeHtml(sub.submission_type)}</td>
                <td>${
                  (sub.evidence_files || []).length
                    ? sub.evidence_files.map((ev) => `<a href="/uploads/${encodeURIComponent(ev.stored_path)}" target="_blank" rel="noopener">${AccessAPI.escapeHtml(ev.file_name)}</a>`).join("<br/>")
                    : '<span class="muted">None</span>'
                }</td>
                <td><strong>${AccessAPI.escapeHtml(sub.status)}</strong></td>
                <td>
                  ${
                    sub.status === "pending"
                      ? `<button class="btn btn-primary btn-sm" onclick="moderateInst(${sub.id}, 'approve')">Approve</button>
                         <button class="btn btn-danger btn-sm" onclick="moderateInst(${sub.id}, 'reject')">Reject</button>`
                      : AccessAPI.escapeHtml(sub.review_comments || "Reviewed")
                  }
                </td>
              </tr>`
            )
            .join("")}
        </tbody></table></div>`
      : '<p class="muted">No institution submissions in queue.</p>';

    if (discoveredBox) {
      const dItems = discRes.items || [];
      discoveredBox.innerHTML = dItems.length
        ? `<div class="table-wrap"><table><thead><tr><th>Place &amp; Location</th><th>Facility</th><th>Evidence Snippet &amp; Source</th><th>Raw OSM Tags</th><th>Status</th><th>Action</th></tr></thead><tbody>
            ${dItems
              .map(
                (d) => `<tr>
                  <td>
                    <a href="/pages/place-details.html?id=${d.place_id}">${AccessAPI.escapeHtml(d.place_name)}</a><br/>
                    <small class="muted">${AccessAPI.escapeHtml([d.city, d.district, d.state].filter(Boolean).join(", "))} (${AccessAPI.escapeHtml(d.category_name || "")})</small>
                  </td>
                  <td><strong>${AccessAPI.escapeHtml(d.facility_name || "General")}</strong><br/><small class="muted">${AccessAPI.escapeHtml(d.source_type)}</small></td>
                  <td>
                    ${AccessAPI.escapeHtml(d.evidence_snippet)}<br/>
                    <small class="muted">${AccessAPI.escapeHtml(d.confidence_note || "")}</small><br/>
                    ${d.source_url ? `<a href="${AccessAPI.escapeHtml(d.source_url)}" target="_blank" rel="noopener">${AccessAPI.escapeHtml(d.document_title || d.source_url)}</a>` : ""}
                    <br/><small class="muted">Retrieved: ${AccessAPI.escapeHtml(d.retrieval_date)}${d.document_date_hint ? ` | Doc date: ${AccessAPI.escapeHtml(d.document_date_hint)}` : ""}</small>
                  </td>
                  <td><small><code>${AccessAPI.escapeHtml(d.raw_tags_json ? String(d.raw_tags_json).slice(0, 140) : "None")}</code></small></td>
                  <td>
                    <strong>${AccessAPI.escapeHtml(d.review_status)}</strong>
                    ${d.is_conflicting ? '<br/><span class="status-badge status-unavailable">CONFLICT</span>' : ""}
                  </td>
                  <td>
                    ${
                      d.review_status === "pending_review" || d.review_status === "conflicting"
                        ? `<button class="btn btn-primary btn-sm" onclick="moderateDiscovered(${d.id}, 'approve')">Approve</button>
                           <button class="btn btn-outline btn-sm" onclick="moderateDiscovered(${d.id}, 'flag_conflict')">Conflict</button>
                           <button class="btn btn-danger btn-sm" onclick="moderateDiscovered(${d.id}, 'reject')">Reject</button>`
                        : AccessAPI.escapeHtml(d.review_comments || "Reviewed")
                    }
                  </td>
                </tr>`
              )
              .join("")}
          </tbody></table></div>`
        : '<p class="muted">No discovered accessibility evidence matching those filters.</p>';
    }

    if (osmBox) {
      const osmItems = osmRes.items || [];
      osmBox.innerHTML = osmItems.length
        ? `<p class="muted">Showing ${osmItems.length} of ${osmRes.total_candidates_scanned} places with raw OSM accessibility tags (all remain NOT VERIFIED):</p>
           <div class="table-wrap"><table><thead><tr><th>Place</th><th>Location</th><th>Raw OSM Tag Hints</th><th>Current Status</th></tr></thead><tbody>
            ${osmItems
              .slice(0, 25)
              .map(
                (o) => `<tr>
                  <td><a href="/pages/place-details.html?id=${o.place_id}">${AccessAPI.escapeHtml(o.name)}</a><br/><small>${AccessAPI.escapeHtml(o.external_id)}</small></td>
                  <td>${AccessAPI.escapeHtml([o.city, o.state].filter(Boolean).join(", "))}</td>
                  <td>${o.osm_tag_hints.map((h) => `<div><strong>${AccessAPI.escapeHtml(h.facility_name)}</strong>: <code>${AccessAPI.escapeHtml(JSON.stringify(h.raw_tags))}</code></div>`).join("")}</td>
                  <td>${AccessAPI.statusBadgeHtml("NOT VERIFIED")}</td>
                </tr>`
              )
              .join("")}
          </tbody></table></div>`
        : '<p class="muted">No places with OSM accessibility tags found.</p>';
    }

    usersBox.innerHTML = `
      <div class="table-wrap"><table><thead><tr><th>ID</th><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Action</th></tr></thead><tbody>
        ${(usrRes.items || [])
          .map(
            (u) => `<tr>
              <td>#${u.id}</td>
              <td>${AccessAPI.escapeHtml(u.full_name)}</td>
              <td>${AccessAPI.escapeHtml(u.email)}</td>
              <td>${AccessAPI.escapeHtml(u.role)}</td>
              <td>${u.is_active ? "Active" : "Disabled"}</td>
              <td>${u.role !== "admin" ? `<button class="btn btn-outline btn-sm" onclick="toggleUserActive(${u.id}, ${u.is_active ? "false" : "true"})">${u.is_active ? "Disable" : "Activate"}</button>` : '<span class="muted">Protected Admin</span>'}</td>
            </tr>`
          )
          .join("")}
      </tbody></table></div>
    `;

    datasetsBox.innerHTML = `
      <h3>Registered Data Sources</h3>
      <div class="table-wrap" style="margin-bottom:1rem;"><table><thead><tr><th>Name</th><th>Organization</th><th>Licence</th><th>Type</th></tr></thead><tbody>
        ${(dsRes.data_sources || [])
          .map((d) => `<tr><td>${AccessAPI.escapeHtml(d.name)}</td><td>${AccessAPI.escapeHtml(d.organization)}</td><td>${AccessAPI.escapeHtml(d.license_name)}</td><td>${AccessAPI.escapeHtml(d.source_type)}</td></tr>`)
          .join("")}
      </tbody></table></div>
      <h3>Import Batches</h3>
      ${
        (dsRes.import_batches || []).length
          ? `<div class="table-wrap"><table><thead><tr><th>Dataset</th><th>Downloaded</th><th>Valid</th><th>Imported</th><th>Status</th></tr></thead><tbody>
              ${dsRes.import_batches
                .map((b) => `<tr><td>${AccessAPI.escapeHtml(b.dataset_name)}</td><td>${b.downloaded_count}</td><td>${b.valid_count}</td><td>${b.imported_count}</td><td>${AccessAPI.escapeHtml(b.status)}</td></tr>`)
                .join("")}
            </tbody></table></div>`
          : '<p class="muted">No dataset import batches recorded yet.</p>'
      }
    `;

    auditBox.innerHTML = (audRes.items || []).length
      ? `<div class="table-wrap"><table><thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Entity</th></tr></thead><tbody>
          ${audRes.items
            .slice(0, 30)
            .map((a) => `<tr><td>${AccessAPI.escapeHtml(a.created_at)}</td><td>${AccessAPI.escapeHtml(a.actor_email || a.actor_role || "system")}</td><td>${AccessAPI.escapeHtml(a.action)}</td><td>${AccessAPI.escapeHtml(`${a.entity_type}:${a.entity_id || ""}`)}</td></tr>`)
            .join("")}
        </tbody></table></div>`
      : '<p class="muted">No audit log entries yet.</p>';
  }

  window.moderateReport = async (id, decision) => {
    const promptMsg =
      decision === "reject" || decision === "more_info_needed"
        ? `Required reason/feedback for contributor (${decision}, min 5 chars):`
        : `Optional review comments for ${decision}:`;
    const comments = window.prompt(promptMsg) || "";
    if ((decision === "reject" || decision === "more_info_needed") && comments.trim().length < 5) {
      window.alert("Please provide at least 5 characters explaining the reason/feedback.");
      return;
    }
    await AccessAPI.request(`/api/admin/reports/${id}/moderate`, {
      method: "POST",
      body: { decision, review_comments: comments.trim() },
    });
    await refreshAll();
  };

  window.moderatePhoto = async (id, decision) => {
    const notes = window.prompt(decision === "reject" ? "Reason for rejecting photo:" : "Optional photo verification note:") || "";
    if (decision === "reject" && notes.trim().length < 3) return;
    await AccessAPI.request(`/api/admin/evidence/${id}/moderate`, {
      method: "POST",
      body: { decision, review_notes: notes.trim() },
    });
    await refreshAll();
  };

  window.moderateSuggestion = async (id, decision) => {
    const resp = window.prompt(
      decision === "reject" || decision === "more_info_needed"
        ? "Required response/reason for contributor (min 5 chars):"
        : "Response for contributor (optional):"
    ) || "";
    if ((decision === "reject" || decision === "more_info_needed") && resp.trim().length < 5) return;
    await AccessAPI.request(`/api/admin/suggestions/${id}/moderate`, {
      method: "POST",
      body: { decision, admin_response: resp.trim() },
    });
    await refreshAll();
  };

  window.toggleUserActive = async (id, activeVal) => {
    await AccessAPI.request(`/api/admin/users/${id}`, {
      method: "PATCH",
      body: { is_active: activeVal },
    });
    await refreshAll();
  };

  if (reportFilterSel) {
    reportFilterSel.addEventListener("change", () => refreshAll());
  }

  window.moderateDiscovered = async (id, decision) => {
    let status = "NOT VERIFIED";
    if (decision === "approve") {
      status = (window.prompt("Set status (AVAILABLE, UNAVAILABLE, or NOT VERIFIED):", "AVAILABLE") || "NOT VERIFIED").toUpperCase();
    }
    const comments = window.prompt(`Review comments for ${decision}:`) || "";
    await AccessAPI.request(`/api/admin/discovered-evidence/${id}/moderate`, {
      method: "POST",
      body: { decision, status, review_comments: comments },
    });
    await refreshAll();
  };

  window.moderateInst = async (id, decision) => {
    const comments = window.prompt(`Optional review comments for ${decision}:`) || "";
    await AccessAPI.request(`/api/admin/institution-submissions/${id}/moderate`, {
      method: "POST",
      body: { decision, review_comments: comments },
    });
    await refreshAll();
  };

  if (verifyForm) {
    verifyForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      verifyFeedback.innerHTML = "";
      try {
        const res = await AccessAPI.request("/api/admin/observations/verify", {
          method: "POST",
          body: {
            place_id: document.getElementById("admin-place-id").value.trim(),
            facility_id: facSel.value,
            status: document.getElementById("admin-fac-status").value,
            verification_method: document.getElementById("admin-ver-method").value,
            confidence_level: document.getElementById("admin-conf-level").value,
            observation_date: document.getElementById("admin-obs-date").value,
            evidence_summary: document.getElementById("admin-ev-summary").value.trim(),
            limitations_note: document.getElementById("admin-limitations").value.trim(),
            verification_notes: document.getElementById("admin-ver-notes").value.trim(),
          },
        });
        verifyFeedback.innerHTML = `<div class="alert alert-success">${AccessAPI.escapeHtml(res.message)}</div>`;
        await refreshAll();
      } catch (err) {
        verifyFeedback.innerHTML = `<div class="alert alert-error">${AccessAPI.escapeHtml(err.message)}</div>`;
      }
    });
  }

  if (discFilterForm) {
    discFilterForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      await refreshAll();
    });
  }

  await refreshAll();
}
