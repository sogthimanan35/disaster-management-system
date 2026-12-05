/*
 * script.js
 * Client-side helpers for sidebar toggle, Bootstrap validation,
 * and delete confirmations.
 */

document.addEventListener("DOMContentLoaded", function () {
    // 1. Mobile sidebar toggle
    const toggleBtn = document.getElementById("sidebarToggle");
    const sidebar = document.getElementById("sidebarMenu");
    if (toggleBtn && sidebar) {
        toggleBtn.addEventListener("click", function () {
            sidebar.classList.toggle("show");
        });
    }

    // 2. Bootstrap 5 form validation
    const forms = document.querySelectorAll(".needs-validation");
    forms.forEach(function (form) {
        form.addEventListener("submit", function (event) {
            if (!form.checkValidity()) {
                event.preventDefault();
                event.stopPropagation();
            }
            form.classList.add("was-validated");
        });
    });

    // 3. Confirmation prompt before deleting a CSV record
    const deleteForms = document.querySelectorAll(".delete-confirm-form");
    deleteForms.forEach(function (form) {
        form.addEventListener("submit", function (event) {
            const label = form.getAttribute("data-record-name") || "this record";
            if (!window.confirm("Are you sure you want to delete " + label + "?")) {
                event.preventDefault();
            }
        });
    });

    // 4. Toggle requested quantity field when a specific resource is selected
    const resourceSelect = document.getElementById("resource_id");
    const qtyGroup = document.getElementById("specificQtyGroup");
    const qtyInput = document.getElementById("quantity");
    if (resourceSelect && qtyGroup && qtyInput) {
        function syncQuantityField() {
            const specificChosen = resourceSelect.value !== "";
            qtyGroup.classList.toggle("d-none", !specificChosen);
            qtyInput.required = specificChosen;
            if (!specificChosen) {
                qtyInput.value = "";
            }
        }
        resourceSelect.addEventListener("change", syncQuantityField);
        syncQuantityField();
    }
});
