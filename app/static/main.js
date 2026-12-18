const panel = document.querySelector('.stats');
async function refreshStats() {
  if (!panel.open || document.hidden) return;
  try {
    const response = await fetch(panel.dataset.url);
    if (!response.ok) return;
    const counts = await response.json();
    panel.querySelectorAll('[data-branch]').forEach(node => {
      node.textContent = counts[node.dataset.branch];
    });
  } catch {
    // При обрыве связи сохраняем последние значения.
  }
}
panel.addEventListener('toggle', refreshStats);
setInterval(refreshStats, 3000);
document.addEventListener('click', event => {
  if (!panel.contains(event.target)) panel.open = false;
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') panel.open = false;
});
const reset = panel.querySelector('form');
reset.addEventListener('submit', async event => {
  event.preventDefault();
  if (!confirm('Обнулить все счётчики поиска?')) return;
  await fetch(reset.action, {method: 'POST'});
  refreshStats();
});
document.querySelector('#category')?.addEventListener('change', event => {
  event.target.form.requestSubmit();
});
document.querySelectorAll('[data-example]').forEach(button => {
  button.addEventListener('click', () => {
    const input = document.querySelector('#q');
    input.value = button.dataset.example;
    input.focus();
  });
});
const webForm = document.querySelector('.search[method="post"]');
webForm?.addEventListener('submit', () => {
  const button = webForm.querySelector('button');
  button.disabled = true;
  button.textContent = 'Ищем…';
});
window.addEventListener('pageshow', () => {
  if (webForm) {
    const button = webForm.querySelector('button');
    button.disabled = false;
    button.textContent = 'Искать в сети';
  }
});
