(() => {
  'use strict';
  const dialog = document.getElementById('info-dialog');
  const title = document.getElementById('dialog-title');
  const description = document.getElementById('dialog-description');
  const status = document.getElementById('auth-status');
  const content = {
    help: {
      title: 'Поможем подключиться',
      paragraphs: ['Если страница входа не открывается, попробуйте следующее:'],
      steps: ['Проверьте, что выбрана гостевая сеть Кофемании.', 'Откройте страницу в обычном браузере телефона и выберите способ входа.', 'Для входа через Telegram проверьте, что приложение установлено. Можно также воспользоваться сайтом TeaVPN.'],
      note: 'Если не получилось, обратитесь к сотруднику Кофемании.',
    },
    terms: {
      title: 'Гостевой Wi-Fi',
      paragraphs: ['Подключение бесплатно для гостей Кофемании. Для доступа потребуется войти в аккаунт TeaVPN или зарегистрироваться удобным способом.', 'Уважайте других гостей и используйте сеть для законных целей. Качество соединения зависит от загрузки сети.', 'Если возникают сложности с подключением, обратитесь к сотруднику заведения.'],
    },
  };
  let previousFocus;
  function paragraph(text) {
    const element = document.createElement('p');
    element.textContent = text;
    return element;
  }
  document.querySelectorAll('[data-dialog]').forEach(button => {
    button.addEventListener('click', () => {
      const item = content[button.dataset.dialog];
      if (!item) return;
      previousFocus = button;
      title.textContent = item.title;
      description.replaceChildren(...item.paragraphs.map(paragraph));
      if (item.steps) {
        const list = document.createElement('ol');
        item.steps.forEach(text => {
          const li = document.createElement('li');
          li.textContent = text;
          list.appendChild(li);
        });
        description.appendChild(list);
      }
      if (item.note) description.appendChild(paragraph(item.note));
      dialog.showModal();
    });
  });
  dialog.querySelectorAll('.dialog-close, .dialog-done').forEach(button => {
    button.addEventListener('click', () => dialog.close());
  });
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const bounds = dialog.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) dialog.close();
  });
  dialog.addEventListener('close', () => previousFocus?.focus());
  document.querySelectorAll('[data-provider]').forEach(link => {
    link.addEventListener('click', () => {
      const telegram = link.dataset.provider === 'telegram';
      status.replaceChildren(paragraph(telegram
        ? 'Telegram откроется в отдельном окне. Если приложение не открылось, попробуйте вход через сайт TeaVPN.'
        : 'Сайт TeaVPN откроется в отдельном окне. Здесь можно войти или создать аккаунт.'));
      status.hidden = false;
    });
  });
})();
