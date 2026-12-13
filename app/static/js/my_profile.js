
document.addEventListener("DOMContentLoaded", function () {

    // ==========================================
    // PASSWORD VISIBILITY
    // ==========================================

    const passwordToggles = document.querySelectorAll(
        ".password-toggle"
    );

    passwordToggles.forEach(function (button) {

        button.addEventListener("click", function () {

            const targetId = button.dataset.target;
            const passwordInput = document.getElementById(targetId);
            const icon = button.querySelector("i");

            if (!passwordInput) return;

            const isPassword = passwordInput.type === "password";

            passwordInput.type = isPassword ? "text" : "password";

            if (icon) {
                icon.classList.toggle("bi-eye", !isPassword);
                icon.classList.toggle("bi-eye-slash", isPassword);
            }

            button.setAttribute(
                "aria-label",
                isPassword ? "Hide password" : "Show password"
            );

        });

    });


    // ==========================================
    // PASSWORD MATCH VALIDATION
    // ==========================================

    const passwordForm = document.getElementById("passwordForm");

    const newPassword = document.getElementById("new_password");

    const confirmPassword = document.getElementById(
        "confirm_password"
    );

    const passwordMatchMessage = document.getElementById(
        "passwordMatchMessage"
    );


    function validatePasswordMatch() {

        if (
            !newPassword ||
            !confirmPassword ||
            !passwordMatchMessage
        ) {
            return true;
        }

        const newValue = newPassword.value;
        const confirmValue = confirmPassword.value;

        passwordMatchMessage.textContent = "";

        passwordMatchMessage.classList.remove(
            "match",
            "mismatch"
        );

        confirmPassword.setCustomValidity("");

        if (!confirmValue) {
            return true;
        }

        if (newValue !== confirmValue) {

            passwordMatchMessage.textContent =
                "Passwords do not match.";

            passwordMatchMessage.classList.add("mismatch");

            confirmPassword.setCustomValidity(
                "Passwords do not match."
            );

            return false;
        }

        passwordMatchMessage.textContent =
            "Passwords match.";

        passwordMatchMessage.classList.add("match");

        return true;
    }


    if (newPassword && confirmPassword) {

        newPassword.addEventListener(
            "input",
            validatePasswordMatch
        );

        confirmPassword.addEventListener(
            "input",
            validatePasswordMatch
        );

    }


    // ==========================================
    // PASSWORD FORM SUBMISSION
    // ==========================================

    if (passwordForm) {

        passwordForm.addEventListener("submit", function (event) {

            const currentPassword = document.getElementById(
                "current_password"
            );

            if (
                !currentPassword ||
                !currentPassword.value ||
                !newPassword ||
                !confirmPassword
            ) {
                return;
            }

            if (newPassword.value.length < 8) {

                event.preventDefault();

                newPassword.setCustomValidity(
                    "Password must contain at least 8 characters."
                );

                newPassword.reportValidity();

                newPassword.addEventListener(
                    "input",
                    function () {
                        newPassword.setCustomValidity("");
                    },
                    { once: true }
                );

                return;
            }

            if (newPassword.value !== confirmPassword.value) {

                event.preventDefault();

                validatePasswordMatch();

                confirmPassword.reportValidity();

                return;
            }

            if (newPassword.value === currentPassword.value) {

                event.preventDefault();

                newPassword.setCustomValidity(
                    "New password must be different from current password."
                );

                newPassword.reportValidity();

                newPassword.addEventListener(
                    "input",
                    function () {
                        newPassword.setCustomValidity("");
                    },
                    { once: true }
                );

            }

        });

    }


    // ==========================================
    // PERSONAL INFORMATION FORM
    // ==========================================

    const profileForm = document.getElementById("profileForm");

    if (profileForm) {

        profileForm.addEventListener("reset", function () {

            window.setTimeout(function () {

                // Restore original server-rendered values.
                validatePasswordMatch();

            }, 0);

        });

    }


    // ==========================================
    // CLEAR VALIDATION WHEN USER EDITS
    // ==========================================

    document.querySelectorAll(
        "#profileForm input"
    ).forEach(function (input) {

        input.addEventListener("input", function () {
            input.setCustomValidity("");
        });

    });

});
