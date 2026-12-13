
document.addEventListener("DOMContentLoaded", function () {

    const searchInput = document.getElementById("globalSearchInput");
    const searchContainer = document.getElementById("globalSearch");
    const resultsContainer = document.getElementById("globalSearchResults");

    if (!searchInput || !searchContainer || !resultsContainer) {
        return;
    }

    let debounceTimer = null;
    let activeRequest = null;
    let requestNumber = 0;

    const categories = [
        {
            key: "rooms",
            label: "Rooms"
        },
        {
            key: "tenants",
            label: "Tenants"
        },
        {
            key: "bookings",
            label: "Bookings"
        },
        {
            key: "invoice",
            label: "invoices"
        }
    ];

    function escapeHTML(value) {
        return String(value ?? "").replace(/[&<>"']/g, function (char) {
            const entities = {
                "&": "&amp;",
                "<": "&lt;",
                ">": "&gt;",
                '"': "&quot;",
                "'": "&#039;"
            };

            return entities[char];
        });
    }

    function showResults() {
        resultsContainer.hidden = false;
        searchInput.setAttribute("aria-expanded", "true");
    }

    function hideResults() {
        resultsContainer.hidden = true;
        searchInput.setAttribute("aria-expanded", "false");
    }

    function showMessage(icon, message) {
        resultsContainer.innerHTML = `
            <div class="global-search-message">
                <i class="bi ${icon}"></i>
                <span>${escapeHTML(message)}</span>
            </div>
        `;

        showResults();
    }

    function renderResults(data) {

        let html = "";
        let hasResults = false;

        categories.forEach(function (category) {

            const items = data[category.key] || [];

            if (items.length === 0) {
                return;
            }

            hasResults = true;

            html += `
                <div class="global-search-category">
                    ${category.label}
                </div>
            `;

            items.forEach(function (item) {

                html += `
                    <a class="global-search-item"
                       href="${escapeHTML(item.url)}"
                       role="option">

                        <span class="global-search-item-icon">
                            <i class="bi ${escapeHTML(item.icon)}"></i>
                        </span>

                        <span class="global-search-item-content">
                            <strong>${escapeHTML(item.title)}</strong>
                            <small>${escapeHTML(item.subtitle)}</small>
                        </span>

                        <i class="bi bi-chevron-right global-search-item-arrow"></i>

                    </a>
                `;
            });

        });

        if (!hasResults) {
            showMessage("bi-search", "No matching results found.");
            return;
        }

        html += `
            <div class="global-search-count">
                ${data.total || 0} result(s) found
            </div>
        `;

        resultsContainer.innerHTML = html;
        showResults();
    }

    async function performSearch(searchTerm) {

        const currentRequest = ++requestNumber;

        // Cancel the previous request if it is still running.
        if (activeRequest) {
            activeRequest.abort();
        }

        activeRequest = new AbortController();

        showMessage("bi-arrow-repeat", "Searching...");

        try {

            const response = await fetch(
                `/search/api?q=${encodeURIComponent(searchTerm)}`,
                {
                    method: "GET",
                    headers: {
                        "Accept": "application/json"
                    },
                    credentials: "same-origin",
                    signal: activeRequest.signal
                }
            );

            if (!response.ok) {
                throw new Error("Search request failed.");
            }

            const data = await response.json();

            // Ignore an older response if a newer search has started.
            if (currentRequest !== requestNumber) {
                return;
            }

            renderResults(data);

        } catch (error) {

            if (error.name === "AbortError") {
                return;
            }

            if (currentRequest !== requestNumber) {
                return;
            }

            console.error("Global search error:", error);

            showMessage(
                "bi-exclamation-circle",
                "Unable to search right now. Please try again."
            );
        }
    }

    function handleInput() {

        const searchTerm = searchInput.value.trim();

        clearTimeout(debounceTimer);

        // Invalidate any previous response.
        requestNumber++;

        if (activeRequest) {
            activeRequest.abort();
            activeRequest = null;
        }

        if (searchTerm.length === 0) {
            resultsContainer.innerHTML = "";
            hideResults();
            return;
        }

        if (searchTerm.length < 2) {
            showMessage(
                "bi-info-circle",
                "Type at least 2 characters to search."
            );
            return;
        }

        debounceTimer = setTimeout(function () {
            performSearch(searchTerm);
        }, 300);
    }

    // Search while typing.
    searchInput.addEventListener("input", handleInput);

    // Open results when focusing an input with existing text.
    searchInput.addEventListener("focus", function () {

        if (searchInput.value.trim().length >= 2) {
            handleInput();
        } else if (searchInput.value.trim().length === 1) {
            showMessage(
                "bi-info-circle",
                "Type at least 2 characters to search."
            );
        }
    });

    // Keyboard controls.
    searchInput.addEventListener("keydown", function (event) {

        if (event.key === "Escape") {
            hideResults();
            searchInput.blur();
        }

        if (event.key === "ArrowDown") {
            const firstResult = resultsContainer.querySelector(
                ".global-search-item"
            );

            if (firstResult && !resultsContainer.hidden) {
                event.preventDefault();
                firstResult.focus();
            }
        }
    });

    // Close dropdown when clicking outside the search area.
    document.addEventListener("click", function (event) {

        if (!searchContainer.contains(event.target)) {
            hideResults();
        }
    });

    // Keep dropdown open when clicking inside it..
    resultsContainer.addEventListener("click", function (event) {
        const resultLink = event.target.closest(".global-search-item");

        if (resultLink) {
            hideResults();
        }
    });

});