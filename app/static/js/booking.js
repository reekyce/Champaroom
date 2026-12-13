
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
    const idCardPreview = document.getElementById("id_card_preview");

    const previewContainer = document.getElementById(
        "id_card_preview_container"
    );

    const removeButton = document.getElementById("remove_id_card");

    const idCardError = document.getElementById("id_card_error");

    if (idCardInput && idCardPreview && previewContainer) {

        let currentPreviewUrl = null;

        const allowedTypes = [
            "image/jpeg",
            "image/png"
        ];

        const maxSize = 5 * 1024 * 1024; // 5 MB

        function clearPreview() {

            idCardInput.value = "";
            idCardPreview.src = "";

            previewContainer.style.display = "none";

            if (currentPreviewUrl) {
                URL.revokeObjectURL(currentPreviewUrl);
                currentPreviewUrl = null;
            }
        }

        function showError(message) {

            if (idCardError) {
                idCardError.textContent = message;
            } else {
                alert(message);
            }
        }

        idCardInput.addEventListener("change", function () {

            const file = this.files[0];

            if (idCardError) {
                idCardError.textContent = "";
            }

            if (!file) {
                clearPreview();
                return;
            }

            // Validate image format.
            if (!allowedTypes.includes(file.type)) {

                clearPreview();

                showError(
                    "Please select a JPG or PNG image."
                );

                return;
            }

            // Validate maximum image size.
            if (file.size > maxSize) {

                clearPreview();

                showError(
                    "Image size must not exceed 5 MB."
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
        });


        // Remove selected ID card image.
        if (removeButton) {

            removeButton.addEventListener("click", function () {

                clearPreview();

                if (idCardError) {
                    idCardError.textContent = "";
                }
            });
        }


        // Clear preview when the form is reset.
        const bookingForm = idCardInput.closest("form");

        if (bookingForm) {

            bookingForm.addEventListener("reset", function () {

                setTimeout(function () {

                    clearPreview();

                    if (idCardError) {
                        idCardError.textContent = "";
                    }

                }, 0);
            });
        }
    }

});
