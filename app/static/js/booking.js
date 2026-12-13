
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

    if (roomSelect) {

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
            const roomNumber = selectedOption.textContent.trim().split("-")[0].trim();

            const rentNumber = Number(rent);

            rentPreview.value = "$" + rentNumber.toLocaleString(
                "en-US",
                {
                    minimumFractionDigits: 2,
                    maximumFractionDigits: 2
                }
            );

            summaryRoom.textContent = roomNumber;
            summaryFloor.textContent = floor;

            summaryRent.textContent = "$" + rentNumber.toLocaleString(
                "en-US",
                {
                    minimumFractionDigits: 2,
                    maximumFractionDigits: 2
                }
            );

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
    const previewContainer = document.getElementById("id_card_preview_container");
    const removeButton = document.getElementById("remove_id_card");

    if (idCardInput && idCardPreview && previewContainer) {

        let currentPreviewUrl = null;

        idCardInput.addEventListener("change", function () {

            const file = this.files[0];

            if (!file) return;

            // Allowed image formats
            const allowedTypes = [
                "image/jpeg",
                "image/png"
            ];

            // Validate image format
            if (!allowedTypes.includes(file.type)) {

                alert("Please select a JPG or PNG image.");

                this.value = "";
                return;
            }

            // Maximum image size: 5 MB
            const maxSize = 5 * 1024 * 1024;

            if (file.size > maxSize) {

                alert("Image size must not exceed 5 MB.");

                this.value = "";
                return;
            }

            // Clean up previous preview URL
            if (currentPreviewUrl) {
                URL.revokeObjectURL(currentPreviewUrl);
            }

            // Display image preview
            currentPreviewUrl = URL.createObjectURL(file);

            idCardPreview.src = currentPreviewUrl;
            previewContainer.style.display = "block";
        });


        // Remove selected image
        if (removeButton) {

            removeButton.addEventListener("click", function () {

                idCardInput.value = "";

                idCardPreview.src = "";

                previewContainer.style.display = "none";

                if (currentPreviewUrl) {
                    URL.revokeObjectURL(currentPreviewUrl);
                    currentPreviewUrl = null;
                }
            });
        }
    }

});
