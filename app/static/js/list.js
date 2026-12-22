
document.addEventListener("DOMContentLoaded", function () {

    /* =====================================
       ROOM FILTER
    ===================================== */

    const filterForm = document.getElementById("roomFilterForm");

    if (filterForm) {

        const floorInput = document.getElementById("floorFilterValue");
        const statusInput = document.getElementById("statusFilterValue");

        const desktopFloor = document.getElementById("desktopFloor");
        const desktopStatus = document.getElementById("desktopStatus");

        // Desktop floor filter
        if (desktopFloor && floorInput) {
            desktopFloor.addEventListener("change", function () {
                floorInput.value = this.value;
            });
        }

        // Desktop status filter
        if (desktopStatus && statusInput) {
            desktopStatus.addEventListener("change", function () {
                statusInput.value = this.value;
            });
        }

        // Mobile dropdown filters
        filterForm.querySelectorAll("[data-filter]").forEach(function (button) {

            button.addEventListener("click", function () {

                const filter = this.dataset.filter;
                const value = this.dataset.value;

                if (filter === "floor" && floorInput) {
                    floorInput.value = value;
                }

                if (filter === "status" && statusInput) {
                    statusInput.value = value;
                }

                filterForm.requestSubmit();
            });

        });
    }


    /* =====================================
       MODAL ELEMENTS
    ===================================== */

    const viewModalElement = document.getElementById("viewRoomModal");
    const editModalElement = document.getElementById("editRoomModal");

    if (!viewModalElement || !editModalElement || typeof bootstrap === "undefined") {
        console.error("Room modal elements or Bootstrap JS are missing.");
        return;
    }

    const viewModal = bootstrap.Modal.getOrCreateInstance(viewModalElement);
    const editModal = bootstrap.Modal.getOrCreateInstance(editModalElement);


    /* =====================================
       FORM AND BUTTON ELEMENTS
    ===================================== */

    const deleteRoomForm = document.getElementById("deleteRoomForm");
    const deleteRoomButton = deleteRoomForm
    ? deleteRoomForm.querySelector('button[type="submit"]')
    : null;
    const editRoomForm = document.getElementById("editRoomForm");

    const openEditButton = document.getElementById("openEditRoom");
    const bookingButton = document.getElementById("bookingAction");

    let selectedRoom = null;


    /* =====================================
       LANGUAGE
    ===================================== */

    function getLanguage() {
        return document.documentElement.lang === "km" ? "km" : "en";
    }

    const translations = {
        en: {
            floor: "Floor",
            capacity: "people",
            noDescription: "No description available",
            available: "Available",
            occupied: "Occupied",
            maintenance: "Maintenance",
            bookRoom: "Book Room",
            bookingInformation: "Booking Information",
            selectRoom: "Please select a room first.",
            cannotBook: "This room cannot be booked."
        },

        km: {
            floor: "ជាន់ទី",
            capacity: "នាក់",
            noDescription: "មិនមានការពិពណ៌នា",
            available: "ទំនេរ",
            occupied: "មានអ្នកជួល",
            maintenance: "កំពុងជួសជុល",
            bookRoom: "កក់បន្ទប់",
            bookingInformation: "ព័ត៌មានការកក់",
            selectRoom: "សូមជ្រើសរើសបន្ទប់ជាមុនសិន។",
            cannotBook: "បន្ទប់នេះមិនអាចកក់បានទេ។"
        }
    };

    function t(key) {
        return translations[getLanguage()][key] || key;
    }


    /* =====================================
       HELPER FUNCTIONS
    ===================================== */

    function getElement(id) {
        return document.getElementById(id);
    }

    function setText(id, value) {
        const element = getElement(id);

        if (element) {
            element.textContent = value ?? "";
        }
    }

    function setValue(id, value) {
        const element = getElement(id);

        if (element) {
            element.value = value ?? "";
        }
    }

    function money(value) {
        const number = Number(value || 0);

        return "$" + number.toLocaleString("en-US", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        });
    }

    function getStatusLabel(status) {
        const labels = {
            Available: "available",
            Occupied: "occupied",
            Maintenance: "maintenance"
        };

        return t(labels[status] || "available");
    }


    /* =====================================
       SWITCH MODAL
    ===================================== */

    function switchModal(currentModalElement, nextModal) {

        currentModalElement.addEventListener(
            "hidden.bs.modal",
            function () {
                nextModal.show();
            },
            { once: true }
        );

        const currentModal =
            bootstrap.Modal.getOrCreateInstance(currentModalElement);

        currentModal.hide();
    }


    /* =====================================
       BOOKING BUTTON
    ===================================== */

    function updateBookingButton(room) {

        if (!bookingButton) return;

        const bookingText = document.getElementById("bookingActionText");
        const bookingIcon = document.getElementById("bookingActionIcon");

        bookingButton.style.display = "none";
        bookingButton.removeAttribute("href");

        if (room.status === "Available" && room.bookingCreateUrl) {

            bookingButton.href = room.bookingCreateUrl;
            bookingButton.className = "btn btn-primary";

            if (bookingText) {
                bookingText.textContent = t("bookRoom");
            }

            if (bookingIcon) {
                bookingIcon.className = "bi bi-calendar-plus me-1";
            }

            bookingButton.style.display = "inline-block";

        } else if (room.status === "Occupied" && room.bookingDetailUrl) {

            bookingButton.href = room.bookingDetailUrl;
            bookingButton.className = "btn btn-danger";

            if (bookingText) {
                bookingText.textContent = t("bookingInformation");
            }

            if (bookingIcon) {
                bookingIcon.className = "bi bi-info-circle me-1";
            }

            bookingButton.style.display = "inline-block";
        }
    }

    /* =====================================
    DELETE BUTTON VISIBILITY
    ===================================== */

    function updateDeleteButton(room) {

        if (!deleteRoomForm) return;

        // Hide Delete when room is occupied
        const canDelete = room.status !== "Occupied";

        deleteRoomForm.style.display = canDelete ? "" : "none";

    }

    /* =====================================
       OPEN VIEW ROOM MODAL
    ===================================== */

    viewModalElement.addEventListener("show.bs.modal", function (event) {

        const button = event.relatedTarget;

        if (!button || !button.classList.contains("room-card")) {
            return;
        }

        selectedRoom = {
            id: button.dataset.roomId,
            number: button.dataset.roomNumber,
            name: button.dataset.roomName,
            floor: button.dataset.floor,
            capacity: button.dataset.capacity,
            rent: button.dataset.rent,
            water: button.dataset.water,
            electricity: button.dataset.electricity,
            status: button.dataset.status,
            description: button.dataset.description,
            bookingCreateUrl: button.dataset.bookingCreateUrl,
            bookingDetailUrl: button.dataset.bookingDetailUrl
        };

        // Room information
        setText("viewRoomNumber", selectedRoom.number);
        setText("viewNumber", selectedRoom.number);

        setText(
            "viewFloor",
            t("floor") + " " + selectedRoom.floor
        );

        setText("viewRent", money(selectedRoom.rent));

        setText(
            "viewCapacity",
            selectedRoom.capacity + " " + t("capacity")
        );

        setText("viewWater", selectedRoom.water + " m³");
        setText("viewElectricity", selectedRoom.electricity + " kWh");

        setText(
            "viewStatus",
            getStatusLabel(selectedRoom.status)
        );

        setText(
            "viewDescription",
            selectedRoom.description || t("noDescription")
        );

        // Delete URL
        if (deleteRoomForm) {
            deleteRoomForm.action =
                "/rooms/delete/" + encodeURIComponent(selectedRoom.id);
        }

        // Update Delete button visibility
        updateDeleteButton(selectedRoom);

        // Update booking action
        updateBookingButton(selectedRoom);

    });


    /* =====================================
       OPEN EDIT ROOM MODAL
    ===================================== */

    if (openEditButton) {

        openEditButton.addEventListener("click", function () {

            if (!selectedRoom) return;

            if (editRoomForm) {
                editRoomForm.action =
                    "/rooms/edit/" + encodeURIComponent(selectedRoom.id);
            }

            setValue("editRoomNumber", selectedRoom.number);
            setValue("editRoomName", selectedRoom.name);
            setValue("editFloor", selectedRoom.floor);
            setValue("editRent", selectedRoom.rent);
            setValue("editCapacity", selectedRoom.capacity);
            setValue("editWater", selectedRoom.water);
            setValue("editElectricity", selectedRoom.electricity);
            setValue("editStatus", selectedRoom.status);
            setValue("editDescription", selectedRoom.description);

            switchModal(viewModalElement, editModal);

        });
    }


    /* =====================================
       LANGUAGE CHANGE
    ===================================== */

    document.addEventListener("room-rental:language-changed", function () {

        if (!selectedRoom) return;

        setText(
            "viewFloor",
            t("floor") + " " + selectedRoom.floor
        );

        setText(
            "viewCapacity",
            selectedRoom.capacity + " " + t("capacity")
        );

        setText(
            "viewStatus",
            getStatusLabel(selectedRoom.status)
        );

        setText(
            "viewDescription",
            selectedRoom.description || t("noDescription")
        );

        updateBookingButton(selectedRoom);
    });

});
