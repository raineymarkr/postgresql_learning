// Forms remain usable as expandable details when Bootstrap or JavaScript is absent.
if (window.bootstrap?.Modal) {
  document.querySelectorAll("details[data-modal]").forEach((details, index) => {
    const summary = details.querySelector(":scope > summary");
    const content = details.querySelector(":scope > form, :scope > div");
    const opener = document.createElement("button");
    opener.type = "button";
    opener.className = details.dataset.primary !== undefined ? "btn action-button" : "btn action-button secondary";
    opener.textContent = summary.textContent.trim();
    opener.setAttribute("aria-haspopup", "dialog");

    const dialog = document.createElement("div");
    const titleId = `entry-modal-title-${index}`;
    dialog.className = "modal fade";
    dialog.tabIndex = -1;
    dialog.setAttribute("aria-labelledby", titleId);
    dialog.setAttribute("aria-hidden", "true");
    dialog.innerHTML = `
      <div class="modal-dialog modal-dialog-centered modal-dialog-scrollable modal-fullscreen-sm-down">
        <div class="modal-content">
          <div class="modal-header">
            <h2 class="modal-title fs-4"></h2>
            <button class="btn-close" type="button" data-bs-dismiss="modal" aria-label="Close"></button>
          </div>
          <div class="modal-body"></div>
        </div>
      </div>`;
    const title = dialog.querySelector(".modal-title");
    title.id = titleId;
    title.textContent = opener.textContent;
    dialog.querySelector(".modal-body").append(content);
    details.replaceWith(opener);
    document.body.append(dialog);

    const modal = new bootstrap.Modal(dialog);
    opener.addEventListener("click", () => modal.show(opener));
    dialog.addEventListener("shown.bs.modal", () => {
      const firstField = content.querySelector("input:not([type=hidden]), select, textarea");
      (firstField ?? dialog.querySelector(".btn-close")).focus();
    });
    dialog.addEventListener("hidden.bs.modal", () => opener.focus());
  });
}

const personalNav = document.querySelector("[data-activity-url]");
if (personalNav) {
  let checking = false;
  async function refreshActivity() {
    if (checking || document.hidden) return;
    checking = true;
    try {
      const response = await fetch(personalNav.dataset.activityUrl);
      if (!response.ok) return;
      const activity = await response.json();
      personalNav.querySelectorAll("[data-unread-key]").forEach((link) => {
        const dot = link.querySelector(".unread-dot");
        if (activity[link.dataset.unreadKey]) {
          if (!dot) {
            const indicator = document.createElement("span");
            indicator.className = "unread-dot";
            indicator.setAttribute("aria-hidden", "true");
            link.append(indicator);
          }
          link.setAttribute("aria-description", link.dataset.unreadLabel);
        } else {
          dot?.remove();
          link.removeAttribute("aria-description");
        }
      });
    } catch {
      // Keep the last known indicators during a temporary connection failure.
    } finally {
      checking = false;
    }
  }
  window.addEventListener("focus", refreshActivity);
  document.addEventListener("visibilitychange", refreshActivity);
  window.setInterval(refreshActivity, 30000);
}
