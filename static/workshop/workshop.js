// Seat stepper and live total (with the first-booking discount). The server recalculates everything.
document.addEventListener('DOMContentLoaded', function () {
    const form = document.getElementById('bookForm');
    if (!form) {
        return;
    }
    const input = document.getElementById('seats');
    const total = document.getElementById('total');
    const price = parseInt(form.dataset.price, 10) || 0;
    const discount = parseInt(form.dataset.discount, 10) || 0;
    const max = parseInt(input.max, 10) || 1;
    function update() {
        let n = parseInt(input.value, 10) || 1;
        n = Math.min(Math.max(n, 1), max);
        input.value = n;
        const value = Math.round(price * n * (100 - discount) / 100);
        total.textContent = value ? value.toLocaleString('en-US').replace(/,/g, '٬') + ' ج.م' : 'مجانًا';
    }
    form.querySelectorAll('[data-step]').forEach(function (button) {
        button.addEventListener('click', function () {
            input.value = (parseInt(input.value, 10) || 1) + parseInt(button.dataset.step, 10);
            update();
        });
    });
    input.addEventListener('input', update);
    update();
});
