
document.addEventListener("DOMContentLoaded", function () {

    const roomSelect = document.getElementById("new_room_id");

    const rentDisplay = document.getElementById("new_room_rent");
    const waterDisplay = document.getElementById("new_room_water");
    const electricityDisplay = document.getElementById("new_room_electricity");

    function updateRoomDetails() {

        const selectedOption = roomSelect.options[roomSelect.selectedIndex];

        if (!selectedOption || !selectedOption.value) {

            rentDisplay.textContent = "--";
            waterDisplay.textContent = "-- m³";
            electricityDisplay.textContent = "-- kWh";

            return;
        }

        const rent = parseFloat(selectedOption.dataset.rent || 0);
        const water = parseFloat(selectedOption.dataset.water || 0);
        const electricity = parseFloat(selectedOption.dataset.electricity || 0);

        rentDisplay.textContent = "$" + rent.toFixed(2);
        waterDisplay.textContent = water.toFixed(3) + " m³";
        electricityDisplay.textContent = electricity.toFixed(3) + " kWh";
    }

    roomSelect.addEventListener("change", updateRoomDetails);

    updateRoomDetails();

});
