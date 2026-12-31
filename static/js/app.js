/* ==========================================================================
   EventKit — Vanilla JavaScript Helpers (Milestone 2)
   No frameworks or external libraries used.
   ========================================================================== */

document.addEventListener("DOMContentLoaded", function () {
    initMobileSidebar();
    initComingSoonLinks();
    initActivityTableFilters();
    initBorrowingItemRows();
});

/**
 * Add/remove equipment rows on the borrowing request form.
 * Updates inline-formset names and TOTAL_FORMS without trusting browser-side state.
 */
function initBorrowingItemRows() {
    const container = document.getElementById("borrowingItemRows");
    const addButton = document.getElementById("addBorrowingItem");
    if (!container || !addButton) {
        return;
    }

    const totalForms = document.querySelector(
        'input[name$="-TOTAL_FORMS"]'
    );

    function renumberRows() {
        const rows = Array.from(container.querySelectorAll("[data-borrowing-row]"));
        rows.forEach(function (row, index) {
            row.querySelectorAll("input, select, textarea, label").forEach(function (field) {
                if (field.name) {
                    field.name = field.name.replace(/-\d+-/, "-" + index + "-");
                }
                if (field.id) {
                    field.id = field.id.replace(/_\d+_/, "_" + index + "_");
                }
                if (field.htmlFor) {
                    field.htmlFor = field.htmlFor.replace(/_\d+_/, "_" + index + "_");
                }
            });
        });
        if (totalForms) {
            totalForms.value = String(rows.length);
        }
    }

    addButton.addEventListener("click", function () {
        const rows = container.querySelectorAll("[data-borrowing-row]");
        const templateRow = rows[0];
        if (!templateRow) {
            return;
        }
        const clone = templateRow.cloneNode(true);
        clone.querySelectorAll("input").forEach(function (input) {
            if (input.type !== "hidden") {
                input.value = "";
            }
        });
        clone.querySelectorAll("select").forEach(function (select) {
            select.selectedIndex = 0;
        });
        clone.querySelectorAll(".form-error").forEach(function (error) {
            error.remove();
        });
        container.appendChild(clone);
        renumberRows();
    });

    container.addEventListener("click", function (event) {
        const removeButton = event.target.closest(".remove-borrowing-row");
        if (!removeButton) {
            return;
        }
        const rows = container.querySelectorAll("[data-borrowing-row]");
        if (rows.length <= 1) {
            const row = removeButton.closest("[data-borrowing-row]");
            row.querySelectorAll("input:not([type='hidden']), select, textarea").forEach(function (field) {
                field.value = "";
            });
        } else {
            removeButton.closest("[data-borrowing-row]").remove();
        }
        renumberRows();
    });
}

/**
 * Keyboard-accessible off-canvas sidebar for tablet and mobile screens.
 * - Opens from the topbar hamburger button.
 * - Moves focus inside the drawer on open.
 * - Supports Escape key, close button, and backdrop click to close.
 * - Traps Tab focus inside the drawer while it is open.
 */
function initMobileSidebar() {
    const sidebar = document.getElementById("sidebar");
    const backdrop = document.getElementById("sidebarBackdrop");
    const openBtn = document.getElementById("menuToggleBtn");
    const closeBtn = document.getElementById("sidebarCloseBtn");

    if (!sidebar || !backdrop || !openBtn) {
        return;
    }

    const mobileQuery = window.matchMedia("(max-width: 960px)");

    function getFocusableElements() {
        return Array.from(
            sidebar.querySelectorAll(
                'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])'
            )
        ).filter(function (el) {
            return el.offsetParent !== null;
        });
    }

    function isOpen() {
        return sidebar.classList.contains("open");
    }

    function openSidebar() {
        if (!mobileQuery.matches) {
            return;
        }
        sidebar.classList.add("open");
        backdrop.hidden = false;
        openBtn.setAttribute("aria-expanded", "true");
        document.body.style.overflow = "hidden";

        const focusTarget = closeBtn || getFocusableElements()[0];
        if (focusTarget) {
            focusTarget.focus();
        }
    }

    function closeSidebar(returnFocus) {
        if (!isOpen()) {
            return;
        }
        sidebar.classList.remove("open");
        backdrop.hidden = true;
        openBtn.setAttribute("aria-expanded", "false");
        document.body.style.overflow = "";

        if (returnFocus) {
            openBtn.focus();
        }
    }

    openBtn.addEventListener("click", function () {
        if (isOpen()) {
            closeSidebar(true);
        } else {
            openSidebar();
        }
    });

    if (closeBtn) {
        closeBtn.addEventListener("click", function () {
            closeSidebar(true);
        });
    }

    backdrop.addEventListener("click", function () {
        closeSidebar(true);
    });

    document.addEventListener("keydown", function (event) {
        if (!isOpen()) {
            return;
        }

        if (event.key === "Escape") {
            event.preventDefault();
            closeSidebar(true);
            return;
        }

        // Keep keyboard focus inside the open mobile navigation drawer.
        if (event.key === "Tab") {
            const focusable = getFocusableElements();
            if (focusable.length === 0) {
                return;
            }
            const first = focusable[0];
            const last = focusable[focusable.length - 1];

            if (event.shiftKey && document.activeElement === first) {
                event.preventDefault();
                last.focus();
            } else if (!event.shiftKey && document.activeElement === last) {
                event.preventDefault();
                first.focus();
            }
        }
    });

    // Reset drawer state when resizing back to desktop width.
    mobileQuery.addEventListener("change", function (event) {
        if (!event.matches) {
            closeSidebar(false);
        }
    });
}

/**
 * Prevents broken links / 404s for navigation items scheduled for later milestones.
 */
function initComingSoonLinks() {
    const toast = document.getElementById("toast");
    const upcomingButtons = document.querySelectorAll("[data-coming-soon]");
    let toastTimer = null;

    if (!toast || upcomingButtons.length === 0) {
        return;
    }

    function showToast(message) {
        toast.textContent = message;
        toast.hidden = false;

        if (toastTimer) {
            clearTimeout(toastTimer);
        }
        toastTimer = setTimeout(function () {
            toast.hidden = true;
        }, 3200);
    }

    upcomingButtons.forEach(function (button) {
        button.addEventListener("click", function () {
            const featureName = button.getAttribute("data-coming-soon") || "This feature";
            showToast(featureName + " — coming soon. No broken link yet!");
        });
    });
}

/**
 * Client-side search and status filtering for the demonstration-only activity table.
 */
function initActivityTableFilters() {
    const table = document.getElementById("activityTable");
    const searchInput = document.getElementById("activitySearch");
    const statusSelect = document.getElementById("statusFilter");
    const resetBtn = document.getElementById("resetFiltersBtn");
    const countEl = document.getElementById("activityCount");
    const noMatchesRow = document.getElementById("noMatchesRow");

    if (!table || !searchInput || !statusSelect) {
        return;
    }

    const dataRows = Array.from(table.querySelectorAll("tbody tr[data-status]"));
    const totalRows = dataRows.length;

    function applyFilters() {
        const query = searchInput.value.trim().toLowerCase();
        const selectedStatus = statusSelect.value;
        let visibleCount = 0;

        dataRows.forEach(function (row) {
            const rowStatus = row.getAttribute("data-status") || "";
            const rowText = (row.getAttribute("data-search") || "").toLowerCase();

            const matchesSearch = query === "" || rowText.includes(query);
            const matchesStatus = selectedStatus === "all" || rowStatus === selectedStatus;
            const shouldShow = matchesSearch && matchesStatus;

            row.hidden = !shouldShow;
            if (shouldShow) {
                visibleCount += 1;
            }
        });

        if (noMatchesRow) {
            noMatchesRow.hidden = visibleCount !== 0;
        }

        if (countEl) {
            countEl.textContent =
                "Showing " + visibleCount + " of " + totalRows + " demonstration-only rows";
        }
    }

    searchInput.addEventListener("input", applyFilters);
    statusSelect.addEventListener("change", applyFilters);

    if (resetBtn) {
        resetBtn.addEventListener("click", function () {
            searchInput.value = "";
            statusSelect.value = "all";
            applyFilters();
            searchInput.focus();
        });
    }
}

/**
 * Toggle password visibility on login and Admin password reset forms.
 */
document.addEventListener("DOMContentLoaded", function () {
    const toggleButtons = document.querySelectorAll("[data-toggle-password]");
    toggleButtons.forEach(function (button) {
        button.addEventListener("click", function () {
            const targetId = button.getAttribute("data-toggle-password");
            const input = targetId ? document.getElementById(targetId) : null;
            if (!input) {
                return;
            }
            const isHidden = input.type === "password";
            input.type = isHidden ? "text" : "password";
            button.textContent = isHidden ? "Hide" : "Show";
            button.setAttribute("aria-pressed", String(isHidden));
            button.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");
        });
    });

    // Confirmation dialog for sensitive POST actions (e.g. deactivate account).
    const confirmForms = document.querySelectorAll("form[data-confirm]");
    confirmForms.forEach(function (form) {
        form.addEventListener("submit", function (event) {
            const message = form.getAttribute("data-confirm");
            if (message && !window.confirm(message)) {
                event.preventDefault();
            }
        });
    });
});

/**
 * UX helper on Admin Create/Edit User forms:
 * Only show the Society dropdown when "Society Coordinator" is selected.
 * Server-side validation in accounts/forms.py always remains authoritative.
 */
document.addEventListener("DOMContentLoaded", function () {
    const roleSelect = document.getElementById("id_role");
    const societySelect = document.getElementById("id_society");
    if (!roleSelect || !societySelect) {
        return;
    }

    const societyGroup = societySelect.closest(".form-group");
    if (!societyGroup) {
        return;
    }

    function syncSocietyField() {
        const isCoordinator = roleSelect.value === "Society Coordinator";
        societyGroup.hidden = !isCoordinator;
        societySelect.required = isCoordinator;
    }

    syncSocietyField();
    roleSelect.addEventListener("change", syncSocietyField);
});
