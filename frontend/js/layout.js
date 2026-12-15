/**
 * Shared Navigation, Footer, Auth Controls, and Help Assistant Widget.
 */

document.addEventListener("DOMContentLoaded", async () => {
  const headerSlot = document.getElementById("site-header");
  const footerSlot = document.getElementById("site-footer");
  const currentPath = window.location.pathname;

  if (headerSlot) {
    headerSlot.innerHTML = `
      <a class="skip-link" href="#main-content">Skip to main content</a>
      <header class="site-header">
        <div class="container nav-bar">
          <a href="/" class="brand-link">
            <img src="/images/logo.svg" alt="" width="36" height="36" />
            <span>Access-Checker</span>
          </a>
          <button type="button" class="nav-toggle" id="nav-toggle-btn" aria-expanded="false" aria-controls="primary-nav">
            Menu
          </button>
          <nav aria-label="Primary navigation">
            <ul class="nav-links" id="primary-nav">
              <li><a href="/">Home</a></li>
              <li><a href="/pages/explore.html">Explore Places</a></li>
              <li><a href="/pages/accessibility-guide.html">Accessibility Guide</a></li>
              <li><a href="/pages/community.html">Community</a></li>
              <li><a href="/pages/submit-place.html">Submit a Place</a></li>
              <li><a href="/pages/submit-report.html">Report Accessibility</a></li>
              <li id="nav-dashboard-slot"></li>
              <li id="nav-auth-slot"><a href="/pages/sign-in.html" class="nav-cta">Sign In</a></li>
            </ul>
          </nav>
        </div>
      </header>
    `;

    const toggleBtn = document.getElementById("nav-toggle-btn");
    const navList = document.getElementById("primary-nav");
    if (toggleBtn && navList) {
      toggleBtn.addEventListener("click", () => {
        const expanded = toggleBtn.getAttribute("aria-expanded") === "true";
        toggleBtn.setAttribute("aria-expanded", String(!expanded));
        navList.classList.toggle("open", !expanded);
      });
    }

    document.querySelectorAll("#primary-nav a").forEach((a) => {
      if (a.getAttribute("href") === currentPath) {
        a.setAttribute("aria-current", "page");
      }
    });
  }

  if (footerSlot) {
    footerSlot.innerHTML = `
      <footer class="site-footer">
        <div class="container">
          <div class="footer-grid">
            <div>
              <h3 style="color:#ffffff;">Access-Checker</h3>
              <p>India-wide public place accessibility information platform built on verified evidence and transparent data provenance.</p>
            </div>
            <div>
              <h4 style="color:#ffffff;">Explore</h4>
              <ul style="list-style:none;padding:0;margin:0;display:grid;gap:0.35rem;">
                <li><a href="/pages/explore.html">Explore Places &amp; Map</a></li>
                <li><a href="/pages/accessibility-guide.html">Accessibility Guide</a></li>
                <li><a href="/pages/community.html">Community Feed</a></li>
                <li><a href="/pages/submit-place.html">Submit a Place</a></li>
              </ul>
            </div>
            <div>
              <h4 style="color:#ffffff;">Platform</h4>
              <ul style="list-style:none;padding:0;margin:0;display:grid;gap:0.35rem;">
                <li><a href="/pages/about.html">About</a></li>
                <li><a href="/pages/contact.html">Contact</a></li>
                <li><a href="/pages/privacy.html">Privacy Policy</a></li>
                <li><a href="/pages/terms.html">Terms and Conditions</a></li>
              </ul>
            </div>
          </div>
          <div class="footer-bottom">
            <span>Access-Checker — Missing accessibility information always remains NOT VERIFIED.</span>
            <span>Map data &copy; OpenStreetMap contributors</span>
          </div>
        </div>
      </footer>
    `;
  }

  // Mount lightweight Help Assistant widget
  const widgetHost = document.createElement("div");
  widgetHost.innerHTML = `
    <button type="button" class="assistant-fab" id="assistant-toggle" aria-expanded="false" aria-controls="assistant-drawer">
      Help Assistant
    </button>
    <section class="assistant-drawer" id="assistant-drawer" role="dialog" aria-label="Access-Checker Help Assistant" hidden>
      <div class="assistant-header">
        <strong>Help Assistant</strong>
        <button type="button" id="assistant-close" class="btn btn-sm btn-outline" style="color:#fff;border-color:#fff;background:transparent;">Close</button>
      </div>
      <div class="assistant-messages" id="assistant-messages" aria-live="polite">
        <div class="assistant-msg assistant-msg-bot">Ask how statuses work, how to submit reports, or ask to search places (e.g. "Find hospitals in Karnataka").</div>
      </div>
      <form class="assistant-form" id="assistant-form">
        <label for="assistant-input" class="skip-link">Ask a question</label>
        <input type="text" id="assistant-input" placeholder="Ask a question..." autocomplete="off" />
        <button type="submit" class="btn btn-primary btn-sm">Ask</button>
      </form>
    </section>
  `;
  document.body.appendChild(widgetHost);

  const toggle = document.getElementById("assistant-toggle");
  const drawer = document.getElementById("assistant-drawer");
  const closeBtn = document.getElementById("assistant-close");
  const form = document.getElementById("assistant-form");
  const input = document.getElementById("assistant-input");
  const msgBox = document.getElementById("assistant-messages");

  function setDrawer(open) {
    drawer.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    if (open) input.focus();
  }
  toggle.addEventListener("click", () => setDrawer(drawer.hidden));
  closeBtn.addEventListener("click", () => setDrawer(false));

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const q = input.value.trim();
    if (!q) return;
    input.value = "";
    const uDiv = document.createElement("div");
    uDiv.className = "assistant-msg assistant-msg-user";
    uDiv.textContent = q;
    msgBox.appendChild(uDiv);

    try {
      const res = await AccessAPI.request("/api/assistant/ask", {
        method: "POST",
        body: { question: q },
      });
      const bDiv = document.createElement("div");
      bDiv.className = "assistant-msg assistant-msg-bot";
      bDiv.textContent = res.answer;
      msgBox.appendChild(bDiv);
    } catch (err) {
      const eDiv = document.createElement("div");
      eDiv.className = "assistant-msg assistant-msg-bot";
      eDiv.textContent = err.message || "Unable to reach assistant.";
      msgBox.appendChild(eDiv);
    }
    msgBox.scrollTop = msgBox.scrollHeight;
  });

  // Load session & update navigation links based on role
  try {
    const sess = await AccessAPI.getSession();
    const dashSlot = document.getElementById("nav-dashboard-slot");
    const authSlot = document.getElementById("nav-auth-slot");
    if (sess.authenticated && sess.user && dashSlot && authSlot) {
      const role = sess.user.role;
      let dashHref = "/pages/user-dashboard.html";
      let dashLabel = "My Dashboard";
      if (role === "institution") {
        dashHref = "/pages/institution-dashboard.html";
        dashLabel = "Institution Dashboard";
      } else if (role === "admin") {
        dashHref = "/pages/admin-dashboard.html";
        dashLabel = "Admin Dashboard";
      }
      dashSlot.innerHTML = `<a href="${dashHref}">${dashLabel}</a>`;
      authSlot.innerHTML = `<button type="button" id="logout-btn" class="nav-btn-link">Sign Out (${AccessAPI.escapeHtml(sess.user.full_name)})</button>`;
      document.getElementById("logout-btn").addEventListener("click", async () => {
        await AccessAPI.request("/api/auth/logout", { method: "POST" });
        window.location.href = "/";
      });
    }
    document.dispatchEvent(new CustomEvent("access:session-ready", { detail: sess }));
  } catch {
    document.dispatchEvent(new CustomEvent("access:session-ready", { detail: { authenticated: false, user: null } }));
  }
});
