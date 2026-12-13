
document.addEventListener("DOMContentLoaded", function () {

    // =====================================
    // ROOM INFORMATION
    // =====================================

    const roomSelect = document.getElementById("room_id");
    const rentPreview = document.getElementById("monthly_rent_preview");

    const roomSummary = document.getElementById("room_summary");
    const summaryRoom = document.getElementById("summary_room");
    const summaryFloor = document.getElementById("summary_floor");
    const summaryRent = document.getElementById("summary_rent");

    if (roomSelect && rentPreview && roomSummary) {

        function updateRoomInformation() {

            const selectedOption = roomSelect.options[
                roomSelect.selectedIndex
            ];

            if (!selectedOption || !selectedOption.value) {
                rentPreview.value = "";
                roomSummary.hidden = true;
                return;
            }

            const rent = selectedOption.dataset.rent || "0";
            const floor = selectedOption.dataset.floor || "";

            const roomNumber = selectedOption.textContent
                .trim()
                .split("-")[0]
                .trim();

            const rentNumber = Number(rent);

            const formattedRent = "$" + rentNumber.toLocaleString(
                "en-US",
                {
                    minimumFractionDigits: 2,
                    maximumFractionDigits: 2
                }
            );

            rentPreview.value = formattedRent;

            if (summaryRoom) {
                summaryRoom.textContent = roomNumber;
            }

            if (summaryFloor) {
                summaryFloor.textContent = floor;
            }

            if (summaryRent) {
                summaryRent.textContent = formattedRent;
            }

            roomSummary.hidden = false;
        }

        roomSelect.addEventListener(
            "change",
            updateRoomInformation
        );

        // Show selected room information on page load.
        updateRoomInformation();
    }


    // =====================================
    // TENANT ID CARD IMAGE UPLOAD PREVIEW
    // =====================================

    const idCardInput = document.getElementById("id_card_front");

    const idCardPreview = document.getElementById(
        "id_card_preview"
    );

    const previewContainer = document.getElementById(
        "id_card_preview_container"
    );

    const removeButton = document.getElementById(
        "remove_id_card"
    );

    const idCardError = document.getElementById(
        "id_card_error"
    );

    if (idCardInput && idCardPreview && previewContainer) {

        let currentPreviewUrl = null;

        // Supported image formats.
        const allowedTypes = [
            "image/jpeg",
            "image/png",
            "image/webp"
        ];

        // Maximum upload size: 5 MB.
        const maxSize = 5 * 1024 * 1024;

        function clearPreview() {

            idCardInput.value = "";

            idCardPreview.removeAttribute("src");

            previewContainer.style.display = "none";

            if (currentPreviewUrl) {
                URL.revokeObjectURL(currentPreviewUrl);
                currentPreviewUrl = null;
            }
        }

        function showError(message) {

            if (idCardError) {
                idCardError.textContent = message;
                idCardError.style.display = "block";
            } else {
                alert(message);
            }
        }

        function clearError() {

            if (idCardError) {
                idCardError.textContent = "";
                idCardError.style.display = "none";
            }
        }

        function getFileExtension(filename) {

            return filename
                .split(".")
                .pop()
                .toLowerCase();
        }

        idCardInput.addEventListener("change", function () {

            const file = this.files[0];

            clearError();

            if (!file) {
                clearPreview();
                return;
            }

            const allowedExtensions = [
                "jpg",
                "jpeg",
                "png",
                "webp"
            ];

            const extension = getFileExtension(file.name);

            // Validate image extension and MIME type.
            if (
                !allowedExtensions.includes(extension) ||
                !allowedTypes.includes(file.type)
            ) {

                clearPreview();

                showError(
                    "Please select a valid JPG, JPEG, PNG, or WEBP image."
                );

                return;
            }

            // Validate maximum image size.
            if (file.size > maxSize) {

                clearPreview();

                showError(
                    "ID card image size must not exceed 5 MB."
                );

                return;
            }

            // Remove previous preview URL.
            if (currentPreviewUrl) {
                URL.revokeObjectURL(currentPreviewUrl);
                currentPreviewUrl = null;
            }

            // Create new image preview.
            currentPreviewUrl = URL.createObjectURL(file);

            idCardPreview.src = currentPreviewUrl;

            previewContainer.style.display = "block";

            // Handle invalid image preview.
            idCardPreview.onerror = function () {

                clearPreview();

                showError(
                    "Unable to preview this image. Please select another file."
                );
            };
        });


        // =====================================
        // REMOVE SELECTED ID CARD IMAGE
        // =====================================

        if (removeButton) {

            removeButton.addEventListener("click", function (event) {

                event.preventDefault();

                clearPreview();
                clearError();
            });
        }


        // =====================================
        // FORM RESET
        // =====================================

        const bookingForm = idCardInput.closest("form");

        if (bookingForm) {

            bookingForm.addEventListener("reset", function () {

                setTimeout(function () {

                    clearPreview();
                    clearError();

                }, 0);
            });
        }


        // =====================================
        // CLEAN UP PREVIEW URL
        // =====================================

        window.addEventListener("beforeunload", function () {

            if (currentPreviewUrl) {
                URL.revokeObjectURL(currentPreviewUrl);
            }
        });

    }

});
