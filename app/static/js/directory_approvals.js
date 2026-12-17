
"use strict";

document.addEventListener("DOMContentLoaded", () => {

    // ==========================================
    // CONFIGURATION
    // ==========================================

    const API_BASE = "/settings/api/directory-approvals";

    // ==========================================
    // ELEMENTS
    // ==========================================

    const form = document.getElementById("directoryApprovalForm");
    const operatorSelect = document.getElementById("operator_id");

    const messageBox = document.getElementById("approvalMessage");
    const loadingBox = document.getElementById("approvalLoading");

    const approveButton = document.getElementById("approveButton");
    const rejectButton = document.getElementById("rejectButton");
    const resetButton = document.getElementById("resetButton");

    const fields = {
        business_name: document.getElementById("business_name"),
        operator_name: document.getElementById("operator_name"),
        source_operator_id: document.getElementById("source_operator_id"),
        directory_status: document.getElementById("directory_status"),
        business_phone: document.getElementById("business_phone"),
        business_email: document.getElementById("business_email"),
        business_location: document.getElementById("business_location"),
        public_description: document.getElementById("public_description"),

        phone_visible: document.getElementById("phone_visible"),
        email_visible: document.getElementById("email_visible"),
        show_available_rooms: document.getElementById("show_available_rooms"),
        show_occupied_rooms: document.getElementById("show_occupied_rooms")
    };

    const reasonInput = document.getElementById("reason");

    let selectedOperator = null;
    let operators = [];
    let isProcessing = false;

    // ==========================================
    // INITIAL VALIDATION
    // ==========================================

    if (
        !form ||
        !operatorSelect ||
        !messageBox ||
        !approveButton ||
        !rejectButton ||
        !resetButton
    ) {
        console.error("Directory Approvals: Required HTML elements are missing.");
        return;
    }

    // ==========================================
    // BOOLEAN NORMALIZATION
    // ==========================================

    function isTrue(value) {

        return (
            value === true ||
            value === 1 ||
            (typeof value === "string" &&
                value.trim().toLowerCase() === "true")
        );
    }

    // ==========================================
    // ELIGIBILITY
    // ==========================================

    function getEligibility(operator) {

        if (!operator) {
            return {
                eligible: false,
                reason: "Operator information is unavailable."
            };
        }

        if (!isTrue(operator.directory_enabled)) {
            return {
                eligible: false,
                reason: "The operator has not enabled public directory listing."
            };
        }

        if (operator.source_status !== "active") {
            return {
                eligible: false,
                reason: "The operator's source account is not active."
            };
        }

        if (operator.directory_status !== "pending") {
            return {
                eligible: false,
                reason: `Application status is "${operator.directory_status || "unknown"}", not pending.`
            };
        }

        return {
            eligible: true,
            reason: ""
        };
    }

    function updateActionButtons() {

        const result = getEligibility(selectedOperator);

        const disabled = !selectedOperator || !result.eligible || isProcessing;

        approveButton.disabled = disabled;
        rejectButton.disabled = disabled;

        return result;
    }

    // ==========================================
    // CSRF TOKEN
    // ==========================================

    function getCSRFToken() {

        return (
            document.querySelector('meta[name="csrf-token"]')?.content ||
            document.querySelector('input[name="csrf_token"]')?.value ||
            ""
        );
    }

    // ==========================================
    // MESSAGE
    // ==========================================

    function showMessage(message, type = "info") {

        if (!messageBox) return;

        messageBox.className = `alert alert-${type} mb-3`;
        messageBox.textContent = message;
        messageBox.classList.remove("d-none");

        messageBox.scrollIntoView({
            behavior: "smooth",
            block: "nearest"
        });
    }

    function hideMessage() {

        if (!messageBox) return;

        messageBox.classList.add("d-none");
        messageBox.textContent = "";
    }

    // ==========================================
    // LOADING
    // ==========================================

    function setLoading(loading) {

        if (loadingBox) {
            loadingBox.classList.toggle("d-none", !loading);
        }

        if (operatorSelect) {
            operatorSelect.disabled = loading || isProcessing;
        }
    }

    // ==========================================
    // API REQUEST
    // ==========================================

    async function apiRequest(url, options = {}) {

        const headers = {
            "Accept": "application/json",
            ...(options.headers || {})
        };

        if (options.body) {
            headers["Content-Type"] = "application/json";
        }

        const csrfToken = getCSRFToken();

        if (csrfToken) {
            headers["X-CSRFToken"] = csrfToken;
        }

        let response;

        try {

            response = await fetch(url, {
                ...options,
                headers,
                credentials: "same-origin"
            });

        } catch (error) {

            console.error("Network error:", error);

            throw new Error(
                "Unable to connect to the Champaroom server."
            );
        }

        const contentType = response.headers.get("content-type") || "";
        const responseText = await response.text();

        console.log("Directory API:", {
            url,
            status: response.status,
            response: responseText
        });

        let data;

        if (contentType.includes("application/json")) {

            try {
                data = JSON.parse(responseText);
            } catch {
                throw new Error("The server returned invalid JSON.");
            }

        } else {

            if (response.status === 401 || response.redirected) {
                throw new Error(
                    "Your session may have expired. Please log in again."
                );
            }

            throw new Error(
                `Invalid server response (HTTP ${response.status}).`
            );
        }

        if (!response.ok || data.status === "error") {

            throw new Error(
                data.message || `Request failed (${response.status}).`
            );
        }

        return data;
    }

    // ==========================================
    // CLEAR OPERATOR DETAILS
    // ==========================================

    function clearDetails() {

        selectedOperator = null;

        Object.values(fields).forEach(element => {

            if (!element) return;

            if (element.type === "checkbox") {
                element.checked = false;
            } else {
                element.value = "";
            }
        });

        if (reasonInput) {
            reasonInput.value = "";
        }

        updateActionButtons();
    }

    // ==========================================
    // DISPLAY OPERATOR DETAILS
    // ==========================================

    function displayOperator(operator) {

        clearDetails();

        if (!operator) return;

        selectedOperator = operator;

        if (fields.business_name) {
            fields.business_name.value = operator.business_name || "";
        }

        if (fields.operator_name) {
            fields.operator_name.value = operator.operator_name || "";
        }

        if (fields.source_operator_id) {
            fields.source_operator_id.value = operator.source_operator_id || "";
        }

        if (fields.directory_status) {
            fields.directory_status.value = operator.directory_status || "";
        }

        if (fields.business_phone) {
            fields.business_phone.value = operator.phone || "";
        }

        if (fields.business_email) {
            fields.business_email.value = operator.email || "";
        }

        if (fields.business_location) {
            fields.business_location.value = operator.business_location || "";
        }

        if (fields.public_description) {
            fields.public_description.value = operator.public_description || "";
        }

        if (fields.phone_visible) {
            fields.phone_visible.checked = isTrue(operator.phone_visible);
        }

        if (fields.email_visible) {
            fields.email_visible.checked = isTrue(operator.email_visible);
        }

        if (fields.show_available_rooms) {
            fields.show_available_rooms.checked = isTrue(operator.show_available_rooms);
        }

        if (fields.show_occupied_rooms) {
            fields.show_occupied_rooms.checked = isTrue(operator.show_occupied_rooms);
        }

        const eligibility = getEligibility(operator);

        console.log("Selected operator eligibility:", {
            id: operator.id,
            directory_enabled: operator.directory_enabled,
            source_status: operator.source_status,
            directory_status: operator.directory_status,
            eligible: eligibility.eligible,
            reason: eligibility.reason
        });

        updateActionButtons();

        if (!eligibility.eligible) {

            showMessage(
                eligibility.reason + " Refresh the application list.",
                "warning"
            );
        }
    }

    // ==========================================
    // LOAD OPERATORS
    // ==========================================

    async function loadOperators() {

        hideMessage();
        clearDetails();

        setLoading(true);

        operatorSelect.innerHTML = `
            <option value="">Loading applications...</option>
        `;

        try {

            const data = await apiRequest(
                `${API_BASE}/operators?status=pending&page=1&per_page=100`
            );

            operators =
                data.operators ||
                data.items ||
                data.data?.operators ||
                [];

            operatorSelect.innerHTML = `
                <option value="">Select an operator...</option>
            `;

            if (!Array.isArray(operators) || operators.length === 0) {

                operatorSelect.innerHTML = `
                    <option value="">No pending applications found</option>
                `;

                showMessage(
                    "There are currently no pending operator applications.",
                    "info"
                );

                return;
            }

            operators.forEach(operator => {

                const option = document.createElement("option");

                option.value = operator.id;

                option.textContent =
                    `${operator.business_name || "Unnamed Business"} — ` +
                    `${operator.operator_name || "Unknown Operator"}`;

                operatorSelect.appendChild(option);
            });

            console.log("Pending operators:", operators);

            showMessage(
                `${operators.length} pending application(s) loaded.`,
                "success"
            );

        } catch (error) {

            operatorSelect.innerHTML = `
                <option value="">Unable to load applications</option>
            `;

            showMessage(error.message, "danger");

            console.error("Load operators error:", error);

        } finally {

            setLoading(false);
        }
    }

    // ==========================================
    // LOAD SELECTED OPERATOR
    // ==========================================

    async function loadOperatorDetails(operatorId) {

        hideMessage();
        clearDetails();

        if (!operatorId) return;

        setLoading(true);

        try {

            const data = await apiRequest(
                `${API_BASE}/operators/${encodeURIComponent(operatorId)}`
            );

            const operator = data.operator || data.data?.operator;

            if (!operator) {
                throw new Error("Operator information was not found.");
            }

            // Compare list and detail records for debugging.
            const listOperator = operators.find(
                item => String(item.id) === String(operatorId)
            );

            console.log("Directory operator comparison:", {
                list: listOperator || null,
                detail: operator
            });

            if (
                listOperator &&
                String(listOperator.id) !== String(operator.id)
            ) {
                throw new Error(
                    "The selected operator does not match the returned details."
                );
            }

            displayOperator(operator);

        } catch (error) {

            showMessage(error.message, "danger");

            console.error("Load operator details error:", error);

        } finally {

            setLoading(false);
        }
    }

    // ==========================================
    // APPROVE / REJECT
    // ==========================================

    async function submitDecision(action) {

        if (isProcessing || !selectedOperator) return;

        const eligibility = getEligibility(selectedOperator);

        if (!eligibility.eligible) {

            updateActionButtons();

            showMessage(
                eligibility.reason,
                "warning"
            );

            return;
        }

        const operatorId = selectedOperator.id;
        const reason = reasonInput?.value.trim() || "";

        if (action === "reject" && !reason) {

            showMessage(
                "Please enter a reason before rejecting this application.",
                "warning"
            );

            reasonInput?.focus();

            return;
        }

        const actionLabel = action === "approve" ? "approve" : "reject";

        const confirmed = window.confirm(
            `Are you sure you want to ${actionLabel} this operator?`
        );

        if (!confirmed) return;

        isProcessing = true;

        updateActionButtons();

        operatorSelect.disabled = true;

        const activeButton =
            action === "approve" ? approveButton : rejectButton;

        const originalText = activeButton.innerHTML;

        activeButton.innerHTML = `
            <span class="spinner-border spinner-border-sm me-1"></span>
            Processing...
        `;

        hideMessage();

        try {

            const data = await apiRequest(
                `${API_BASE}/operators/${encodeURIComponent(operatorId)}/${action}`,
                {
                    method: "POST",
                    body: JSON.stringify({ reason })
                }
            );

            showMessage(
                data.message || `Operator ${action}d successfully.`,
                "success"
            );

            clearDetails();

            await loadOperators();

        } catch (error) {

            showMessage(error.message, "danger");

            console.error(`${action} operator error:`, error);

            // Refresh details to get the latest server-side status.
            await loadOperatorDetails(operatorId);

        } finally {

            isProcessing = false;

            activeButton.innerHTML = originalText;

            updateActionButtons();

            operatorSelect.disabled = false;
        }
    }

    // ==========================================
    // EVENTS
    // ==========================================

    operatorSelect.addEventListener("change", () => {

        loadOperatorDetails(operatorSelect.value);

    });

    approveButton.addEventListener("click", () => {

        submitDecision("approve");

    });

    rejectButton.addEventListener("click", () => {

        submitDecision("reject");

    });

    resetButton.addEventListener("click", () => {

        window.setTimeout(() => {

            hideMessage();
            clearDetails();

        }, 0);

    });

    // ==========================================
    // INITIALIZE
    // ==========================================

    loadOperators();

});
