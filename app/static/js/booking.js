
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

        // Restore selected room information on page load.
        updateRoomInformation();
    }


    // =====================================
    // MOVE-IN DATE VALIDATION
    // =====================================

    const moveInDate = document.getElementById("move_in_date");

    if (moveInDate) {

        const today = new Date();

        const localToday = [
            today.getFullYear(),
            String(today.getMonth() + 1).padStart(2, "0"),
            String(today.getDate()).padStart(2, "0")
        ].join("-");

        moveInDate.min = localToday;
    }


    // =====================================
    // TENANT ID CARD IMAGE UPLOAD PREVIEW
    // =====================================

    const idCardInput = document.getElementById("id_card_front");

    const idCardPreview = document.getElementById(
        "idCardPreview"
    );

    const previewContainer = document.getElementById(
        "idCardPreviewContainer"
    );

    const removeButton = document.getElementById(
        "removeIdCard"
    );

    const idCardError = document.getElementById(
        "idCardError"
    );

    const idCardFileName = document.getElementById(
        "idCardFileName"
    );

    if (idCardInput && idCardPreview && previewContainer) {

        let currentPreviewUrl = null;

        const allowedTypes = [
            "image/jpeg",
            "image/png",
            "image/webp"
        ];

        const allowedExtensions = [
            "jpg",
            "jpeg",
            "png",
            "webp"
        ];

        // Maximum upload size: 5 MB.
        const maxSize = 5 * 1024 * 1024;


        // =====================================
        // CLEAR IMAGE PREVIEW
        // =====================================

        function clearPreview() {

            idCardInput.value = "";

            idCardPreview.removeAttribute("src");

            previewContainer.classList.add("d-none");

            if (idCardFileName) {
                idCardFileName.textContent = "";
            }

            if (currentPreviewUrl) {
                URL.revokeObjectURL(currentPreviewUrl);
                currentPreviewUrl = null;
            }
        }


        // =====================================
        // SHOW VALIDATION ERROR
        // =====================================

        function showError(message) {

            if (idCardError) {
                idCardError.textContent = message;
                idCardError.classList.remove("d-none");
            } else {
                alert(message);
            }
        }


        // =====================================
        // CLEAR VALIDATION ERROR
        // =====================================

        function clearError() {

            if (idCardError) {
                idCardError.textContent = "";
                idCardError.classList.add("d-none");
            }
        }


        // =====================================
        // GET FILE EXTENSION
        // =====================================

        function getFileExtension(filename) {

            return filename
                .split(".")
                .pop()
                .toLowerCase();
        }


        // =====================================
        // IMAGE FILE SELECTION
        // =====================================

        idCardInput.addEventListener("change", function () {

            const file = this.files[0];

            clearError();

            if (!file) {
                clearPreview();
                return;
            }

            const extension = getFileExtension(file.name);

            // Validate extension and MIME type.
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

            // Create image preview.
            currentPreviewUrl = URL.createObjectURL(file);

            idCardPreview.onerror = function () {

                clearPreview();

                showError(
                    "Unable to preview this image. Please select another file."
                );
            };

            idCardPreview.src = currentPreviewUrl;

            previewContainer.classList.remove("d-none");

            // Display selected filename.
            if (idCardFileName) {
                idCardFileName.textContent = file.name;
            }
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
                currentPreviewUrl = null;
            }
        });

    }

});
