const scene = document.getElementById('scene');
const lampBtn = document.getElementById('lampBtn');
const motesEl = document.getElementById('motes');
const form = document.getElementById('authForm');
const errBox = document.getElementById('authError');
const submitBtn = document.getElementById('submitBtn');

// scatter dust motes once, animation only plays once lit (opacity gated in CSS)
for (let i = 0; i < 26; i++) {
  const m = document.createElement('div');
  m.className = 'mote';
  const left = 20 + Math.random() * 60;
  m.style.left = left + '%';
  m.style.bottom = (Math.random() * 40) + '%';
  m.style.animationDuration = (6 + Math.random() * 8) + 's';
  m.style.animationDelay = (Math.random() * 6) + 's';
  motesEl.appendChild(m);
}

function lightUp() {
  if (scene.classList.contains('lit')) return;
  scene.classList.add('lit');
  setTimeout(() => document.getElementById('username').focus(), 650);
}

lampBtn.addEventListener('click', lightUp);

function showError(msg) {
  errBox.textContent = msg;
  errBox.hidden = false;
  lightUp();
}

function checkClientCredentials(u, p) {
  const lower = (u || '').toLowerCase().trim();
  if ((lower === 'user1' || lower === 'user2' || lower === 'user3') && p === 'user123') {
    sessionStorage.setItem('smart_study_role', 'user');
    sessionStorage.setItem('smart_study_user', lower);
    return { ok: true, redirect: (window.location.protocol === 'file:' ? 'dashboard.html' : '/dashboard') + '?role=user&user=' + lower };
  }
  if (lower === 'admin' && p === 'admin123') {
    sessionStorage.setItem('smart_study_role', 'admin');
    sessionStorage.setItem('smart_study_user', 'admin');
    return { ok: true, redirect: (window.location.protocol === 'file:' ? 'dashboard.html' : '/dashboard') + '?role=admin' };
  }
  return { ok: false, error: 'Invalid User ID or Password. Try user1 / user123 or admin / admin123' };
}

form.addEventListener('submit', function (e) {
  e.preventDefault();
  errBox.hidden = true;
  const username = document.getElementById('username').value.trim();
  const password = document.getElementById('password').value;

  submitBtn.disabled = true;
  submitBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Signing in…';

  // If running directly as a local file (file://), handle client-side mapping directly
  if (window.location.protocol === 'file:') {
    setTimeout(() => {
      const auth = checkClientCredentials(username, password);
      if (auth.ok) {
        window.location.href = auth.redirect;
      } else {
        showError(auth.error);
        submitBtn.disabled = false;
        submitBtn.innerHTML = '<i class="fa-solid fa-right-to-bracket"></i> Sign in';
      }
    }, 300);
    return;
  }

  // If running through Flask (http://)
  fetch('/api/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password })
  })
    .then(async (r) => {
      const data = await r.json();
      if (r.ok && data.ok) {
        window.location.href = data.redirect || '/dashboard';
      } else {
        showError(data.error || 'Sign in failed. Please try again.');
        submitBtn.disabled = false;
        submitBtn.innerHTML = '<i class="fa-solid fa-right-to-bracket"></i> Sign in';
      }
    })
    .catch(() => {
      // If server is not responding, fallback to client credentials check
      const auth = checkClientCredentials(username, password);
      if (auth.ok) {
        window.location.href = auth.redirect;
      } else {
        showError(auth.error);
        submitBtn.disabled = false;
        submitBtn.innerHTML = '<i class="fa-solid fa-right-to-bracket"></i> Sign in';
      }
    });
});
