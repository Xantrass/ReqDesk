/* ReqDesk – Start */
"use strict";
(function (RD) {
  RD.onUnauthorized = () => { RD.S.user = null; RD.showLogin(false); };

  RD.start = async function () {
    RD.renderShell();
    await RD.refreshProjects();
    RD.startPolling();
    if (!location.hash || location.hash === "#/" || location.hash === "#") {
      const last = localStorage.getItem("rd_last_project");
      if (last && RD.S.projects.some((p) => String(p.id) === last)) { location.hash = "#/p/" + last + "/docs"; return; }
    }
    RD.route();
  };

  (async function boot() {
    try {
      const st = await RD.api("GET", "/api/status", undefined, { noAuthRedirect: true });
      if (st.needs_setup) return RD.showLogin(true);
      if (!st.user) return RD.showLogin(false);
      RD.S.user = st.user;
      RD.start();
    } catch (e) {
      document.getElementById("app").innerHTML = '<div class="boot">Server nicht erreichbar: ' + RD.esc(e.message) + "</div>";
    }
  })();
})(window.RD);
