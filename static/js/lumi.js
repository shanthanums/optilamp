/* Lumi, the OptiLamp guide.
   Shows for a user's first 3 sign-ins, unless they tap "Stop automatic tips".
   The sign-in count comes from the user's account in OptiLamp's database
   (syncLogins); this browser remembers it so Lumi knows before sign-in.
   Admins control Lumi from /admin: window.OPTILAMP.lumi holds their settings. */
window.Lumi = (() => {
  const KEY = 'optilamp.lumi';
  const MAX = 3;
  const CONF = (window.OPTILAMP && window.OPTILAMP.lumi) || {};
  // the admin console sets the version; Lumi announces each new one once
  const VERSION = String(CONF.version || '2.0');

  const load = () => {
    try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { return {}; }
  };
  const save = s => {
    try { localStorage.setItem(KEY, JSON.stringify(s)); } catch (e) { }
  };
  const state = () => {
    const s = load();
    s.logins = s.logins || {};
    // "Show the tour again to everyone" in the admin console
    if (CONF.tour_epoch && s.epoch !== CONF.tour_epoch) {
      const first = s.epoch === undefined;
      s.epoch = CONF.tour_epoch;
      if (!first) { s.logins = {}; s.off = false; }
      save(s);
    }
    return s;
  };

  // the server knows the real count; keep this browser in step with it
  function syncLogins(user, n) {
    const s = state();
    s.logins[user] = Math.max(1, Number(n) || 1);
    s.last = user;
    save(s);
  }

  function recordLogin(user) {
    const s = state();
    s.logins[user] = (s.logins[user] || 0) + 1;
    s.last = user;
    save(s);
    return s.logins[user];
  }

  // before sign in we don't know who it is yet, so go by the last user on this browser
  function showOnLogin() {
    const s = state();
    if (s.off || CONF.tour === false) return false;
    return !s.last || (s.logins[s.last] || 0) < MAX;
  }

  function showOnPage() {
    const s = state();
    if (s.off || CONF.tour === false) return false;
    return !!s.last && (s.logins[s.last] || 0) <= MAX;
  }

  function info() {
    const s = state();
    return { user: s.last || null, logins: s.last ? s.logins[s.last] || 0 : 0, max: MAX, off: !!s.off };
  }

  // a release this user hasn't been told about yet
  function newUpdate() {
    const s = state();
    if (CONF.announce === false) return false;
    return s.seen !== VERSION;
  }
  function markUpdateSeen() {
    const s = state(); s.seen = VERSION; save(s);
  }

  function reset() {
    try { localStorage.removeItem(KEY); } catch (e) { }
  }

  const SVG = `
  <svg viewBox="0 0 74 92" aria-hidden="true">
    <path class="lumi-glass" d="M37 4C19 4 6 17 6 34c0 11 6 19 12 25 3 3 5 7 5 11h28c0-4 2-8 5-11 6-6 12-14 12-25C68 17 55 4 37 4z"/>
    <ellipse class="lumi-shine" cx="22" cy="22" rx="5" ry="8" transform="rotate(30 22 22)"/>
    <g class="lumi-face">
      <ellipse class="lumi-eye" cx="27" cy="34" rx="6.5" ry="7.5"/>
      <ellipse class="lumi-eye" cx="47" cy="34" rx="6.5" ry="7.5"/>
      <g class="lumi-pupils">
        <circle class="lumi-pupil" cx="27" cy="35" r="3.4"/>
        <circle class="lumi-pupil" cx="47" cy="35" r="3.4"/>
      </g>
      <ellipse class="lumi-cheek" cx="18" cy="46" rx="4" ry="2.5"/>
      <ellipse class="lumi-cheek" cx="56" cy="46" rx="4" ry="2.5"/>
      <path class="lumi-mouth" d="M31 47q6 5 12 0"/>
    </g>
    <rect class="lumi-base" x="23" y="70" width="28" height="16" rx="4"/>
    <line class="lumi-base-line" x1="24" y1="75" x2="50" y2="75"/>
    <line class="lumi-base-line" x1="24" y1="80" x2="50" y2="80"/>
    <rect class="lumi-base" x="30" y="86" width="14" height="5" rx="2.5"/>
  </svg>`;

  function start(steps, opts = {}) {
    const root = document.createElement('div');
    root.className = 'lumi';
    root.innerHTML = `
      <div class="lumi-bubble" role="dialog" aria-live="polite" aria-label="Lumi, your OptiLamp guide">
        <div class="lumi-name">Lumi <span class="lumi-count"></span></div>
        <div class="lumi-text"></div>
        <div class="lumi-row">
          <button type="button" class="lumi-btn lumi-skip">Skip</button>
          <span class="sp"></span>
          <button type="button" class="lumi-btn lumi-back">Back</button>
          <button type="button" class="lumi-btn go lumi-next">Next</button>
        </div>
        <button type="button" class="lumi-never">Stop automatic tips</button>
      </div>
      <button type="button" class="lumi-bot" aria-label="Ask Lumi for help">${SVG}</button>`;
    const spot = document.createElement('div');
    spot.className = 'lumi-spot';
    document.body.append(spot, root);

    const $ = s => root.querySelector(s);
    const text = $('.lumi-text'), next = $('.lumi-next'), back = $('.lumi-back'),
      count = $('.lumi-count'), bot = $('.lumi-bot'), pupils = $('.lumi-pupils');

    let i = -1, target = null, look = null, cleanup = null, open = false;

    const el = t => typeof t === 'function' ? t() : t ? document.querySelector(t) : null;

    function place() {
      if (!target || !open) { spot.classList.remove('on'); root.classList.remove('top'); return; }
      const r = target.getBoundingClientRect();
      if (!r.width) { spot.classList.remove('on'); return; }
      const pad = 6;
      Object.assign(spot.style, {
        top: r.top - pad + 'px', left: r.left - pad + 'px',
        width: r.width + pad * 2 + 'px', height: r.height + pad * 2 + 'px'
      });
      spot.classList.add('on');
      // move to the top of the screen when I'd be covering the thing I'm pointing at
      const narrow = innerWidth <= 600;
      const low = narrow ? r.top + r.height / 2 > innerHeight * 0.45
        : r.bottom > innerHeight - 260 && r.right > innerWidth - 420;
      root.classList.toggle('top', low);
    }

    function eyes() {
      const t = look || target;
      if (!t) { pupils.style.transform = ''; return; }
      const a = t.getBoundingClientRect(), b = bot.getBoundingClientRect();
      const dx = a.left + a.width / 2 - (b.left + b.width / 2);
      const dy = a.top + a.height / 2 - (b.top + b.height * 0.38);
      const d = Math.hypot(dx, dy) || 1;
      pupils.style.transform = `translate(${(dx / d) * 3}px, ${(dy / d) * 3}px)`;
    }

    function go(n) {
      if (cleanup) { cleanup(); cleanup = null; }
      if (n >= steps.length) { close(); return; }
      i = Math.max(0, n);
      const st = steps[i];
      target = el(st.target);
      look = null;
      text.innerHTML = st.text;
      count.textContent = `${i + 1} of ${steps.length}`;
      back.hidden = i === 0;
      next.hidden = !!st.until && !st.nextToo;
      next.textContent = i === steps.length - 1 ? 'Got it' : 'Next';
      if (target && st.scroll !== false) target.scrollIntoView({ behavior: 'smooth', block: 'center' });
      if (st.until) cleanup = st.until(() => go(i + 1));
      if (st.onShow) st.onShow();
      requestAnimationFrame(() => { place(); eyes(); });
      setTimeout(() => { place(); eyes(); }, 450);
    }

    let show = function (from = 0) {
      open = true;
      root.classList.remove('mini');
      root.classList.add('in');
      setTimeout(() => root.classList.add('talk'), 450);
      go(from);
    };

    function close() {
      open = false;
      if (cleanup) { cleanup(); cleanup = null; }
      root.classList.remove('talk');
      root.classList.add('mini');
      target = null;
      place();
      if (opts.onClose) opts.onClose();
    }

    // hop back in from the side of the page (after the loader jumps out) and talk
    function popIn(from = 0) {
      if (cleanup) { cleanup(); cleanup = null; }
      open = false; target = null; place();
      root.classList.remove('in', 'talk', 'mini');
      void root.offsetWidth;
      setTimeout(() => show(from), 120);
    }

    next.addEventListener('click', () => go(i + 1));
    back.addEventListener('click', () => go(i - 1));
    $('.lumi-skip').addEventListener('click', close);
    $('.lumi-never').addEventListener('click', () => {
      const s = state(); s.off = true; save(s);
      close(); // Lumi stays in the corner, only the automatic tips stop
    });
    bot.addEventListener('click', () => open ? close() : show(0));

    // eyes follow whatever box you're typing in
    document.addEventListener('focusin', e => {
      if (e.target.matches('input, textarea, select') && !root.contains(e.target)) { look = e.target; eyes(); }
    });
    document.addEventListener('focusout', () => { look = null; eyes(); });
    addEventListener('resize', () => { place(); eyes(); });
    addEventListener('scroll', () => { place(); eyes(); }, true);

    // the admin can hide the help bulb; Lumi then only appears for tours and news
    if (CONF.help === false && opts.mini) root.style.display = 'none';
    const reveal = () => { root.style.display = ''; };
    if (CONF.help === false) { const sh = show; show = f => { reveal(); sh(f); }; }
    if (opts.mini) { root.classList.add('in', 'mini'); }
    else setTimeout(() => show(0), opts.delay ?? 600);
    return { go, close, show: f => show(f), popIn, get open() { return open; } };
  }

  // tip text an admin wrote for a page replaces the first help step
  function tips(page, steps) {
    const t = CONF.tips && CONF.tips[page];
    if (!t || !steps.length) return steps;
    const esc = String(t).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
      .replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
    return [{ ...steps[0], text: esc }, ...steps.slice(1)];
  }
  const news = () => (CONF.news || []).map(String);

  return { start, recordLogin, syncLogins, showOnLogin, showOnPage, info, reset, newUpdate, markUpdateSeen, tips, news, conf: CONF, MAX, VERSION };
})();
