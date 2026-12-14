
document.addEventListener("DOMContentLoaded", function () {

    /* ==========================================
       PROFILE PICTURE AUTO UPLOAD
    ========================================== */

    const pictureForm = document.getElementById("profilePictureForm");
    const imageInput = document.getElementById("profileImageInput");
    const chooseButton = document.getElementById("chooseProfileImage");
    const imagePreview = document.getElementById("profileImagePreview");
    const imageInitial = document.getElementById("profileImageInitial");
    const imageMessage = document.getElementById("profileImageMessage");

    if (pictureForm && imageInput && chooseButton) {

        chooseButton.addEventListener("click", function () {
            if (!chooseButton.disabled) {
                imageInput.click();
            }
        });

        imageInput.addEventListener("change", async function () {

            const file = imageInput.files[0];

            if (!file) return;

            const allowedTypes = [
                "image/jpeg",
                "image/png",
                "image/webp"
            ];

            if (!allowedTypes.includes(file.type)) {
                imageMessage.textContent = "Please select a JPG, PNG, or WEBP image.";
                imageMessage.className = "profile-image-message text-danger";
                imageInput.value = "";
                return;
            }

            if (file.size > 5 * 1024 * 1024) {
                imageMessage.textContent = "Image size must not exceed 5 MB.";
                imageMessage.className = "profile-image-message text-danger";
                imageInput.value = "";
                return;
            }

            const previewUrl = URL.createObjectURL(file);

            imagePreview.src = previewUrl;
            imagePreview.hidden = false;

            if (imageInitial) {
                imageInitial.hidden = true;
            }

            const formData = new FormData(pictureForm);

            chooseButton.disabled = true;
            chooseButton.innerHTML =
                '<span class="spinner-border spinner-border-sm me-2"></span>Uploading...';

            imageMessage.textContent = "Uploading your profile picture...";
            imageMessage.className = "profile-image-message";

            try {

                const response = await fetch(pictureForm.action, {
                    method: "POST",
                    body: formData,
                    credentials: "same-origin",
                    headers: {
                        "X-Requested-With": "XMLHttpRequest"
                    }
                });

                const data = await response.json();

                if (!response.ok || !data.success) {
                    throw new Error(data.message || "Unable to upload image.");
                }

                imagePreview.src = data.image_url + "?t=" + Date.now();

                imageMessage.textContent = "Profile picture updated successfully.";
                imageMessage.className = "profile-image-message text-success";

                imageInput.value = "";

            } catch (error) {

                imageMessage.textContent = error.message || "Upload failed. Please try again.";
                imageMessage.className = "profile-image-message text-danger";

                // Restore the previous saved picture on failure.
                window.location.reload();

            } finally {

                chooseButton.disabled = false;
                chooseButton.innerHTML =
                    '<i class="bi bi-camera me-1"></i> Choose Picture';

                URL.revokeObjectURL(previewUrl);
            }
        });
    }

    /* ==========================================
       PASSWORD SHOW / HIDE
    ========================================== */

    document.querySelectorAll(".password-toggle").forEach(function (button) {

        button.addEventListener("click", function () {

            const target = document.getElementById(
                button.dataset.target
            );

            if (!target) return;

            const icon = button.querySelector("i");
            const isPassword = target.type === "password";

            target.type = isPassword ? "text" : "password";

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

    /* ==========================================
       PASSWORD MATCH VALIDATION
    ========================================== */

    const passwordForm = document.getElementById("passwordForm");
    const newPassword = document.getElementById("new_password");
    const confirmPassword = document.getElementById("confirm_password");
    const matchMessage = document.getElementById("passwordMatchMessage");

    function checkPasswordMatch() {

        if (!newPassword || !confirmPassword || !matchMessage) return true;

        if (!confirmPassword.value) {
            matchMessage.textContent = "";
            matchMessage.className = "password-match-message";
            return true;
        }

        if (newPassword.value === confirmPassword.value) {
            matchMessage.textContent = "Passwords match.";
            matchMessage.className = "password-match-message match";
            return true;
        }

        matchMessage.textContent = "Passwords do not match.";
        matchMessage.className = "password-match-message mismatch";
        return false;
    }

    if (newPassword && confirmPassword) {
        newPassword.addEventListener("input", checkPasswordMatch);
        confirmPassword.addEventListener("input", checkPasswordMatch);
    }

    if (passwordForm) {
        passwordForm.addEventListener("submit", function (event) {

            if (!checkPasswordMatch()) {
                event.preventDefault();
                confirmPassword.focus();
            }
        });
    }

});
