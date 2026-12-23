
document.addEventListener("DOMContentLoaded", function () {

    // CUSTOM DATE RANGE
    const dateInput = document.getElementById("invoiceDateRange");

    if (dateInput && typeof flatpickr !== "undefined") {

        const startDate = {{ start_date|tojson }};
        const endDate = {{ end_date|tojson }};
        const rangeKey = {{ range_key|tojson }};

        const datePicker = flatpickr(dateInput, {

            mode: "range",
            dateFormat: "Y-m-d",
            showMonths: 1,
            allowInput: false,
            clickOpens: true,

            defaultDate:
                rangeKey === "custom" && startDate && endDate
                    ? [startDate, endDate]
                    : [],

            onChange: function (selectedDates, dateString, instance) {

                if (selectedDates.length !== 2) {
                    return;
                }

                const start = instance.formatDate(
                    selectedDates[0],
                    "Y-m-d"
                );

                const end = instance.formatDate(
                    selectedDates[1],
                    "Y-m-d"
                );

                const params = new URLSearchParams(
                    window.location.search
                );

                params.set("range", "custom");
                params.set("start_date", start);
                params.set("end_date", end);

                window.location.href =
                    window.location.pathname + "?" + params.toString();

            }

        });

    }

    // AUTOMATIC INVOICE SEARCH
    const searchInput = document.getElementById("invoiceSearch");
    const searchForm = document.getElementById("invoiceSearchForm");

    let searchTimer;

    if (searchInput && searchForm) {

        searchInput.addEventListener("input", function () {

            clearTimeout(searchTimer);

            searchTimer = setTimeout(function () {
                searchForm.requestSubmit();
            }, 500);

        });

    }

});

