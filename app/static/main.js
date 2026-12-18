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
  if (!confirm('Удалить статистику поиска за все дни? Просмотры и оценки сохранятся.')) return;
  try {
    const response = await fetch(reset.action, {method: 'POST'});
    if (!response.ok) throw new Error();
    if (document.querySelector('.dashboard')) location.reload();
    else refreshStats();
  } catch {
    alert('Сбросить статистику не удалось.');
  }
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

const feedback = document.querySelector('.feedback');
feedback?.addEventListener('submit', async event => {
  if (!event.submitter) return;
  event.preventDefault();
  const data = new FormData(feedback);
  data.set('vote', event.submitter.value);
  const buttons = feedback.querySelectorAll('button');
  const message = feedback.querySelector('[role=status]');
  buttons.forEach(button => button.disabled = true);
  try {
    const response = await fetch(feedback.action, {
      method: 'POST', headers: {Accept: 'application/json'}, body: data,
    });
    if (!response.ok) throw new Error();
    const {rating} = await response.json();
    feedback.querySelector('[value=yes]').setAttribute('aria-pressed', rating === 1);
    feedback.querySelector('[value=no]').setAttribute('aria-pressed', rating === 0);
    feedback.querySelector('[value=clear]').hidden = rating === null;
    message.textContent = rating === null ? 'Оценка удалена.' : 'Спасибо! Оценка сохранена.';
  } catch {
    message.textContent = 'Не удалось сохранить оценку. Обновите страницу и повторите попытку.';
  } finally {
    buttons.forEach(button => button.disabled = false);
  }
});
