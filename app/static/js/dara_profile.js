

document.addEventListener("DOMContentLoaded", function () {
    const totalElement = document.getElementById("github-total");
    const graphElement = document.getElementById("github-contributions");
    const errorElement = document.getElementById("github-error");
    const loadingElement = document.getElementById("github-loading");
    const refreshButton = document.getElementById("github-refresh");

    async function loadGitHubContributions() {
        loadingElement.textContent = "Loading GitHub contributions...";
        errorElement.textContent = "";
        refreshButton.disabled = true;

        try {
            const response = await fetch("/github/contributions", {
                method: "GET",
                cache: "no-store"
            });

            const data = await response.json();

            if (!response.ok || !data.success) {
                throw new Error(
                    data.message || "Unable to load GitHub contributions."
                );
            }

            totalElement.textContent =
                Number(data.totalContributions).toLocaleString();

            renderContributionGraph(data.weeks);

            loadingElement.textContent = "";

        } catch (error) {
            graphElement.replaceChildren();
            loadingElement.textContent = "";
            errorElement.textContent = error.message;
        } finally {
            refreshButton.disabled = false;
        }
    }

    function renderContributionGraph(weeks) {
        graphElement.replaceChildren();

        if (!Array.isArray(weeks) || weeks.length === 0) {
            graphElement.textContent = "No contribution data available.";
            return;
        }

        const wrapper = document.createElement("div");
        wrapper.className = "github-graph";

        // Weekday labels
        const weekdayLabels = document.createElement("div");
        weekdayLabels.className = "github-weekday-labels";

        ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].forEach(
            (day, index) => {
                const label = document.createElement("span");
                label.textContent = [0, 2, 4, 6].includes(index) ? day : "";
                weekdayLabels.appendChild(label);
            }
        );

        // Graph area
        const graphContent = document.createElement("div");
        graphContent.className = "github-graph-content";

        // Month labels
        const monthLabels = document.createElement("div");
        monthLabels.className = "github-month-labels";

        const monthPositions = new Map();

        weeks.forEach((week, weekIndex) => {
            const firstDay = week.contributionDays?.[0];

            if (!firstDay) return;

            const date = new Date(firstDay.date + "T00:00:00");
            const monthKey = `${date.getFullYear()}-${date.getMonth()}`;

            if (!monthPositions.has(monthKey)) {
                monthPositions.set(monthKey, {
                    index: weekIndex,
                    label: date.toLocaleDateString("en-US", {
                        month: "short"
                    })
                });
            }
        });

        weeks.forEach((week, weekIndex) => {
            const firstDay = week.contributionDays?.[0];
            if (!firstDay) return;

            const date = new Date(firstDay.date + "T00:00:00");
            const monthKey = `${date.getFullYear()}-${date.getMonth()}`;
            const marker = monthPositions.get(monthKey);

            if (marker && marker.index === weekIndex) {
                const label = document.createElement("span");
                label.className = "github-month-label";
                label.textContent = marker.label;
                label.style.gridColumn = String(weekIndex + 1);
                monthLabels.appendChild(label);
            }
        });

        // Contribution columns
        const weeksContainer = document.createElement("div");
        weeksContainer.className = "github-weeks";

        weeks.forEach(week => {
            const weekColumn = document.createElement("div");
            weekColumn.className = "github-week";

            const days = week.contributionDays || [];

            days.forEach(day => {
                const cell = document.createElement("div");
                cell.className = "github-day";

                const count = Number(day.contributionCount) || 0;

                cell.style.backgroundColor =
                    day.color || "#ebedf0";

                cell.title =
                    `${count} contributions on ${day.date}`;

                cell.setAttribute("aria-label", cell.title);

                weekColumn.appendChild(cell);
            });

            weeksContainer.appendChild(weekColumn);
        });

        graphContent.appendChild(monthLabels);
        graphContent.appendChild(weeksContainer);

        wrapper.appendChild(weekdayLabels);
        wrapper.appendChild(graphContent);

        graphElement.appendChild(wrapper);
    }

    refreshButton.addEventListener("click", loadGitHubContributions);

    loadGitHubContributions();
});
