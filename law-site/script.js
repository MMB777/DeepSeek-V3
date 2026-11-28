(() => {
  const root = document.documentElement;

  // Theme: remember choice per visitor (falls back silently if storage is blocked)
  try { const t = localStorage.getItem('theme'); if (t) root.dataset.theme = t; } catch (e) {}
  const toggle = document.querySelector('.theme-toggle');
  toggle?.addEventListener('click', () => {
    const dark = root.dataset.theme
      ? root.dataset.theme === 'dark'
      : matchMedia('(prefers-color-scheme: dark)').matches;
    root.dataset.theme = dark ? 'light' : 'dark';
    try { localStorage.setItem('theme', root.dataset.theme); } catch (e) {}
  });

  // Mobile nav
  const navBtn = document.querySelector('.nav-toggle');
  const nav = document.getElementById('nav');
  const setNav = (open) => {
    nav.classList.toggle('open', open);
    navBtn.setAttribute('aria-expanded', String(open));
    navBtn.setAttribute('aria-label', open ? 'إغلاق القائمة' : 'فتح القائمة');
  };
  navBtn.addEventListener('click', () => setNav(!nav.classList.contains('open')));
  nav.querySelectorAll('a').forEach(a => a.addEventListener('click', () => setNav(false)));
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && nav.classList.contains('open')) { setNav(false); navBtn.focus(); }
  });

  document.getElementById('year').textContent = new Date().getFullYear();

  // Consultation form
  const form = document.querySelector('.form');
  const status = form.querySelector('.form-status');
  const rules = {
    'f-name':    v => v.trim().length >= 3 || 'اكتب اسمك الكامل.',
    'f-phone':   v => /^(\+?966|0)?5\d{8}$/.test(v.replace(/[\s-]/g, '')) || 'أدخل رقم جوال سعودي صحيح، مثل 0501234567.',
    'f-email':   v => !v || /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v) || 'البريد الإلكتروني غير صحيح.',
    'f-msg':     v => v.trim().length >= 10 || 'اكتب نبذة قصيرة عن موضوعك (10 أحرف على الأقل).',
  };
  const check = (id) => {
    const el = document.getElementById(id);
    const res = id === 'f-consent'
      ? (el.checked || 'نحتاج موافقتك للتواصل معك.')
      : rules[id](el.value);
    const err = document.getElementById(id + '-err');
    const ok = res === true;
    el.setAttribute('aria-invalid', String(!ok));
    if (ok) el.removeAttribute('aria-describedby'); else el.setAttribute('aria-describedby', id + '-err');
    err.textContent = ok ? '' : res;
    return ok;
  };
  Object.keys(rules).forEach(id => document.getElementById(id).addEventListener('blur', () => check(id)));

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const ids = [...Object.keys(rules), 'f-consent'];
    const results = ids.map(check);
    if (results.includes(false)) {
      document.getElementById(ids[results.indexOf(false)]).focus();
      status.className = 'form-status bad';
      status.textContent = 'راجع الحقول المظللة ثم أعد الإرسال.';
      return;
    }
    if (form.action.includes('REPLACE_ME')) {
      status.className = 'form-status bad';
      status.textContent = 'النموذج غير مربوط بعد: ضع رابط خدمة استقبال النماذج في الحقل action.';
      return;
    }
    const btn = form.querySelector('button[type=submit]');
    btn.disabled = true; btn.textContent = 'جارٍ الإرسال…';
    try {
      const r = await fetch(form.action, { method: 'POST', body: new FormData(form), headers: { Accept: 'application/json' } });
      if (!r.ok) throw new Error();
      form.reset();
      status.className = 'form-status ok';
      status.textContent = 'وصلنا طلبك. سيتواصل معك أحد المحامين قريبًا.';
    } catch {
      status.className = 'form-status bad';
      status.textContent = 'تعذّر الإرسال. حاول مجددًا أو اتصل بنا مباشرة.';
    } finally {
      btn.disabled = false; btn.textContent = 'أرسل الطلب';
    }
  });
})();
