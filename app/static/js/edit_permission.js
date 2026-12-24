

document.addEventListener("DOMContentLoaded", function () {

    const description = document.getElementById("description");
    const counter = document.getElementById("descriptionCount");

    function updateCounter() {
        counter.textContent = description.value.length;
    }

    description.addEventListener("input", updateCounter);
    updateCounter();

});