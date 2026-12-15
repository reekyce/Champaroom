
document.addEventListener("DOMContentLoaded", function () {

    // ==========================================
    // 1. PAYMENT MODAL
    // ==========================================

    const paymentModal = document.getElementById("paymentModal");

    if (paymentModal) {

        const paymentForm = document.getElementById("paymentForm");
        const amountInput = document.getElementById("paymentAmount");

        const modalInvoice = document.getElementById("modalInvoice");
        const modalTenant = document.getElementById("modalTenant");
        const modalRoom = document.getElementById("modalRoom");

        const modalTotal = document.getElementById("modalTotal");
        const modalPaid = document.getElementById("modalPaid");
        const modalBalance = document.getElementById("modalBalance");

        paymentModal.addEventListener("show.bs.modal", function (event) {

            const button = event.relatedTarget;

            if (!button) return;

            const paymentId = button.dataset.paymentId;

            const invoice = button.dataset.invoice;
            const tenant = button.dataset.tenant;
            const room = button.dataset.room;

            const total = Number(button.dataset.total);
            const paid = Number(button.dataset.paid);
            const balance = Number(button.dataset.balance);

            if (modalInvoice) modalInvoice.textContent = invoice;
            if (modalTenant) modalTenant.textContent = tenant;
            if (modalRoom) modalRoom.textContent = room;

            if (modalTotal) {
                modalTotal.textContent = "$" + total.toFixed(2);
            }

            if (modalPaid) {
                modalPaid.textContent = "$" + paid.toFixed(2);
            }

            if (modalBalance) {
                modalBalance.textContent = "$" + balance.toFixed(2);
            }

            if (paymentForm) {
                paymentForm.dataset.paymentId = paymentId;
            }

            if (amountInput) {
                amountInput.value = "";
                amountInput.max = balance.toFixed(2);
                amountInput.placeholder = balance.toFixed(2);
            }

        });

        if (paymentForm && amountInput) {

            paymentForm.addEventListener("submit", function (event) {

                const amount = Number(amountInput.value);
                const maxAmount = Number(amountInput.max);

                if (
                    !Number.isFinite(amount) ||
                    amount <= 0 ||
                    amount > maxAmount
                ) {
                    event.preventDefault();

                    alert(
                        "Please enter a valid amount that does not exceed the remaining balance."
                    );

                    amountInput.focus();
                }

            });

        }

    }


    // ==========================================
    // 2. COMPLETE BOOKING CONFIRMATION
    // ==========================================

    document.querySelectorAll(".complete-booking-form").forEach(function (form) {

        form.addEventListener("submit", function (event) {

            const confirmed = window.confirm(
                "Are you sure you want to complete this booking?\n\n" +
                "This action will release the room."
            );

            if (!confirmed) {
                event.preventDefault();
            }

        });

    });

        // =====================================
    // REVERSE TRANSACTION CONFIRMATION
    // =====================================

    document.querySelectorAll(".reverse-transaction-form").forEach(form => {

        form.addEventListener("submit", function (event) {

            const reason = prompt(
                "Please enter the reason for reversing this payment:"
            );

            if (!reason || !reason.trim()) {
                event.preventDefault();
                return;
            }

            form.querySelector('input[name="reason"]').value = reason.trim();

            if (!confirm("Are you sure you want to reverse this transaction?")) {
                event.preventDefault();
            }

        });

    });

});
