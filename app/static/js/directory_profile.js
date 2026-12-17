document.addEventListener("DOMContentLoaded", function () {

    const form = document.getElementById("directoryProfileForm");

    const directoryEnabled = document.getElementById("directory_enabled");
    const phoneVisible = document.getElementById("phone_visible");
    const emailVisible = document.getElementById("email_visible");
    const description = document.getElementById("public_description");

    const previewStatus = document.getElementById("previewStatus");
    const previewDescription = document.getElementById("previewDescription");

    const descriptionCount = document.getElementById("descriptionCount");

    const phoneWrapper = document.getElementById("previewPhoneWrapper");
    const emailWrapper = document.getElementById("previewEmailWrapper");

    const previewPhone = document.getElementById("previewPhone");
    const previewEmail = document.getElementById("previewEmail");

    const originalPhone = form.dataset.phone || "";
    const originalEmail = form.dataset.email || "";
    function updatePreview() {

        // Listing status
        if (directoryEnabled.checked) {
            previewStatus.textContent = "Enabled";
            previewStatus.className = "badge rounded-pill bg-success";
        } else {
            previewStatus.textContent = "Private";
            previewStatus.className = "badge rounded-pill bg-secondary";
        }

        // Description
        previewDescription.textContent =
            description.value.trim() || "Your business description will appear here.";

        descriptionCount.textContent = description.value.length;

        // Phone visibility
        if (phoneVisible.checked && originalPhone) {
            phoneWrapper.classList.remove("d-none");
            previewPhone.textContent = originalPhone;
        } else {
            phoneWrapper.classList.remove("d-none");
            previewPhone.textContent = "Not publicly visible";
        }

        // Email visibility
        if (emailVisible.checked && originalEmail) {
            emailWrapper.classList.remove("d-none");
            previewEmail.textContent = originalEmail;
        } else {
            emailWrapper.classList.remove("d-none");
            previewEmail.textContent = "Not publicly visible";
        }

    }

    [directoryEnabled, phoneVisible, emailVisible, description].forEach(function (element) {
        element.addEventListener("input", updatePreview);
        element.addEventListener("change", updatePreview);
    });

    form.addEventListener("reset", function () {
        setTimeout(updatePreview, 0);
    });

    updatePreview();

});