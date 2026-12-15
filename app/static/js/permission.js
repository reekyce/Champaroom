document.addEventListener("DOMContentLoaded", function () {

    const description = document.getElementById("description");
    const counter = document.getElementById("descriptionCount");

    function updateCount() {
        counter.textContent = description.value.length;
    }

    description.addEventListener("input", updateCount);

    updateCount();

});