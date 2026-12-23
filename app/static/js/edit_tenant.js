
document.addEventListener("DOMContentLoaded", function () {

    const fileInput = document.getElementById("id_card_front");
    const previewContainer = document.getElementById("idCardPreviewContainer");
    const previewImage = document.getElementById("idCardPreview");
    const fileName = document.getElementById("idCardFileName");
    const removeButton = document.getElementById("removeIdCard");
    const errorMessage = document.getElementById("idCardError");

    const maxSize = 5 * 1024 * 1024;

    const allowedTypes = [
        "image/jpeg",
        "image/png",
        "image/webp"
    ];

    let previewUrl = null;

    function clearPreview() {

        if (previewUrl) {
            URL.revokeObjectURL(previewUrl);
            previewUrl = null;
        }

        previewImage.src = "";
        fileName.textContent = "";

        previewContainer.classList.add("d-none");
    }

    function showError(message) {
        errorMessage.textContent = message;
        errorMessage.classList.remove("d-none");
    }

    function clearError() {
        errorMessage.textContent = "";
        errorMessage.classList.add("d-none");
    }

    fileInput.addEventListener("change", function () {

        clearPreview();
        clearError();

        const file = this.files[0];

        if (!file) return;

        if (!allowedTypes.includes(file.type)) {
            showError("Please select a JPG, PNG or WEBP image.");
            this.value = "";
            return;
        }

        if (file.size > maxSize) {
            showError("Image size must not exceed 5 MB.");
            this.value = "";
            return;
        }

        if (file.size === 0) {
            showError("The selected image is empty.");
            this.value = "";
            return;
        }

        previewUrl = URL.createObjectURL(file);

        previewImage.src = previewUrl;
        fileName.textContent = file.name;

        previewContainer.classList.remove("d-none");
    });

    removeButton.addEventListener("click", function () {

        fileInput.value = "";

        clearPreview();
        clearError();

    });

    fileInput.form.addEventListener("reset", function () {

        setTimeout(function () {
            fileInput.value = "";
            clearPreview();
            clearError();
        }, 0);

    });

});
