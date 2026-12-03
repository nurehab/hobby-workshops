// «اختار هوايتك»: each answer adds points to some fields; the top three are shown at the end.
document.addEventListener('DOMContentLoaded', function () {
    const quiz = document.getElementById('quiz');
    if (!quiz) {
        return;
    }
    const steps = Array.from(quiz.querySelectorAll('.q-step'));
    const result = document.getElementById('quizResult');
    const picks = document.getElementById('quizPicks');
    const bar = document.getElementById('quizBar');
    let scores = {};
    let current = 0;

    function show(index) {
        steps.forEach(function (step, i) { step.hidden = i !== index; });
        result.hidden = index < steps.length;
        bar.style.width = (index / steps.length * 100) + '%';
        if (index >= steps.length) {
            finish();
        }
    }
    function finish() {
        const ranked = Object.keys(scores).sort(function (a, b) { return scores[b] - scores[a]; }).filter(function (id) { return scores[id] > 0; }).slice(0, 3);
        picks.innerHTML = '';
        (ranked.length ? ranked : Object.keys(scores).slice(0, 3)).forEach(function (id, i) {
            const tile = document.querySelector('[data-field-id="' + id + '"]');
            if (!tile) { return; }
            const link = document.createElement('a');
            link.href = tile.getAttribute('href');
            link.className = 'q-pick ' + Array.from(tile.classList).filter(function (c) { return c.indexOf('f-') === 0; }).join(' ');
            link.innerHTML = '<span class="ic"><i class="fas ' + tile.dataset.icon + '"></i></span><b></b><small>' + (i === 0 ? 'الأنسب ليك' : 'ممكن تعجبك') + ' · شوف الورش</small>';
            link.querySelector('b').textContent = tile.dataset.name;
            picks.appendChild(link);
        });
    }
    quiz.addEventListener('click', function (event) {
        const button = event.target.closest('.q-btn');
        if (!button) { return; }
        JSON.parse(button.dataset.yes || '[]').forEach(function (id) { scores[id] = (scores[id] || 0) + 2; });
        JSON.parse(button.dataset.no || '[]').forEach(function (id) { scores[id] = (scores[id] || 0) - 1; });
        current += 1;
        show(current);
    });
    document.getElementById('quizAgain').addEventListener('click', function () {
        scores = {};
        JSON.parse(quiz.dataset.fields).forEach(function (id) { scores[id] = 0; });
        current = 0;
        show(0);
    });
    JSON.parse(quiz.dataset.fields).forEach(function (id) { scores[id] = 0; });
    show(0);
});
