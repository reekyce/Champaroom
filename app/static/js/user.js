document.addEventListener("DOMContentLoaded", function () {

    // Normal billing method
    const billingSelect = document.getElementById(
        "payment_billing_method"
    );

    const calendarInfo = document.getElementById(
        "calendarBillingInfo"
    );

    const moveInInfo = document.getElementById(
        "moveInBillingInfo"
    );

    function updateBillingInformation() {

        const selectedMethod = billingSelect.value;

        calendarInfo.classList.toggle(
            "d-none",
            selectedMethod !== "calendar_month"
        );

        moveInInfo.classList.toggle(
            "d-none",
            selectedMethod !== "move_in_date"
        );
    }

    if (billingSelect && calendarInfo && moveInInfo) {
        billingSelect.addEventListener(
            "change",
            updateBillingInformation
        );

        updateBillingInformation();
    }


    // Early checkout billing policy
    const earlyCheckoutSelect = document.getElementById(
        "early_checkout_billing_policy"
    );

    const dailyProratedInfo = document.getElementById(
        "dailyProratedInfo"
    );

    const fullMonthlyInfo = document.getElementById(
        "fullMonthlyInfo"
    );

    function updateEarlyCheckoutInformation() {

        const selectedPolicy = earlyCheckoutSelect.value;

        dailyProratedInfo.classList.toggle(
            "d-none",
            selectedPolicy !== "daily_prorated"
        );

        fullMonthlyInfo.classList.toggle(
            "d-none",
            selectedPolicy !== "full_monthly"
        );
    }

    if (earlyCheckoutSelect && dailyProratedInfo && fullMonthlyInfo) {
        earlyCheckoutSelect.addEventListener(
            "change",
            updateEarlyCheckoutInformation
        );

        updateEarlyCheckoutInformation();
    }

    // Password show / hide
    document.querySelectorAll(".password-toggle").forEach(function (button) {

        button.addEventListener("click", function () {

            const inputId = button.dataset.target;
            const input = document.getElementById(inputId);
            const icon = button.querySelector("i");

            if (!input || !icon) return;

            if (input.type === "password") {
                input.type = "text";
                icon.classList.replace("bi-eye", "bi-eye-slash");
            } else {
                input.type = "password";
                icon.classList.replace("bi-eye-slash", "bi-eye");
            }

        });

    });
});