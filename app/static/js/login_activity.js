
document.addEventListener("DOMContentLoaded", function () {

    // ==========================================
    // 1. CHART DATA
    // ==========================================

    const chartData = window.loginChartData || {};

    const buttons = document.querySelectorAll(".chart-tab");
    const panels = document.querySelectorAll(".login-chart-panel");

    const chartInstances = {};

    const canvasIds = {
        requests: "loginRequestsChart",
        status: "loginStatusChart",
        methods: "loginMethodsChart",
        devices: "loginDevicesChart"
    };

    // Shared chart options
    const commonOptions = {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
            legend: {
                position: "bottom"
            }
        }
    };


    // ==========================================
    // 2. CREATE CHART
    // ==========================================

    function createChart(chartName) {

        // Prevent duplicate chart creation
        if (chartInstances[chartName]) {
            return;
        }

        const canvas = document.getElementById(
            canvasIds[chartName]
        );

        if (!canvas) return;

        // Check chart data
        if (!chartData[chartName]) {
            console.error("Missing chart data:", chartName);
            return;
        }

        const data = chartData[chartName];

        let config;


        // 1. Login Requests Over Time
        if (chartName === "requests") {

            config = {
                type: "line",
                data: {
                    labels: data.labels,
                    datasets: [
                        {
                            label: "Successful",
                            data: data.success,
                            borderColor: "#198754",
                            backgroundColor: "rgba(25,135,84,0.12)",
                            fill: true,
                            tension: 0.35
                        },
                        {
                            label: "Failed",
                            data: data.failed,
                            borderColor: "#dc3545",
                            backgroundColor: "rgba(220,53,69,0.10)",
                            fill: true,
                            tension: 0.35
                        }
                    ]
                },
                options: {
                    ...commonOptions,
                    interaction: {
                        intersect: false,
                        mode: "index"
                    },
                    scales: {
                        y: {
                            beginAtZero: true,
                            ticks: {
                                precision: 0
                            },
                            title: {
                                display: true,
                                text: "Login Requests"
                            }
                        }
                    }
                }
            };
        }


        // 2. Login Status
        else if (chartName === "status") {

            config = {
                type: "doughnut",
                data: {
                    labels: data.labels,
                    datasets: [{
                        data: data.values,
                        backgroundColor: [
                            "#198754",
                            "#dc3545"
                        ],
                        borderWidth: 2
                    }]
                },
                options: {
                    ...commonOptions,
                    cutout: "65%"
                }
            };
        }


        // 3. Login Methods
        else if (chartName === "methods") {

            config = {
                type: "bar",
                data: {
                    labels: data.labels,
                    datasets: [{
                        label: "Login Requests",
                        data: data.values,
                        backgroundColor: "#0d6efd",
                        borderRadius: 6
                    }]
                },
                options: {
                    ...commonOptions,
                    scales: {
                        y: {
                            beginAtZero: true,
                            ticks: {
                                precision: 0
                            }
                        }
                    }
                }
            };
        }


        // 4. Device Types
        else if (chartName === "devices") {

            config = {
                type: "pie",
                data: {
                    labels: data.labels,
                    datasets: [{
                        data: data.values,
                        backgroundColor: [
                            "#0d6efd",
                            "#198754",
                            "#ffc107",
                            "#6c757d",
                            "#6f42c1"
                        ],
                        borderWidth: 2
                    }]
                },
                options: commonOptions
            };
        }


        // Initialize chart
        if (config) {
            chartInstances[chartName] = new Chart(
                canvas.getContext("2d"),
                config
            );
        }
    }


    // ==========================================
    // 3. SWITCH CHART TABS
    // ==========================================

    buttons.forEach(button => {

        button.addEventListener("click", function () {

            const selectedChart = this.dataset.chart;

            // Update button styles
            buttons.forEach(btn => {

                btn.classList.remove(
                    "btn-primary",
                    "active"
                );

                btn.classList.add(
                    "btn-outline-secondary"
                );

            });

            this.classList.remove(
                "btn-outline-secondary"
            );

            this.classList.add(
                "btn-primary",
                "active"
            );


            // Hide all chart panels
            panels.forEach(panel => {
                panel.classList.add("d-none");
            });


            // Show selected chart
            const selectedPanel = document.getElementById(
                "chart-" + selectedChart
            );

            if (selectedPanel) {
                selectedPanel.classList.remove("d-none");
            }


            // Create chart if not initialized
            createChart(selectedChart);


            // Resize selected chart
            if (chartInstances[selectedChart]) {
                chartInstances[selectedChart].resize();
            }

        });

    });


    // ==========================================
    // 4. AUTOMATIC LOGIN ACTIVITY FILTERS
    // ==========================================

    const filterForm = document.getElementById(
        "loginActivityFilterForm"
    );

    if (filterForm) {

        const usernameInput = filterForm.querySelector(
            'input[name="username"]'
        );

        const filters = filterForm.querySelectorAll(
            'select[name="role"], select[name="status"], input[name="start_date"], input[name="end_date"]'
        );

        let searchTimeout = null;
        let isSubmitting = false;

        function submitFilters() {

            if (isSubmitting) return;

            isSubmitting = true;

            // Reset pagination when filters change
            const pageInput = filterForm.querySelector(
                'input[name="page"]'
            );

            if (pageInput) {
                pageInput.remove();
            }

            filterForm.requestSubmit();
        }

        // Username: wait 500ms after typing
        if (usernameInput) {

            usernameInput.addEventListener("input", function () {

                clearTimeout(searchTimeout);
                isSubmitting = false;

                searchTimeout = setTimeout(function () {
                    submitFilters();
                }, 500);

            });

        }

        // Role, Status, Start Date, End Date
        filters.forEach(function (filter) {

            filter.addEventListener("change", function () {

                clearTimeout(searchTimeout);

                submitFilters();

            });

        });

    }


    // ==========================================
    // 5. SHOW FIRST CHART BY DEFAULT
    // ==========================================

    createChart("requests");

});
