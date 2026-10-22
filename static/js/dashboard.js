// ─── STATE ───────────────────────────────────────────────────────────────────
let SESSION = null;
let telemetryInterval = null;
let fleetInterval = null;
let _serialMsgId = 0;


// ─── PANEL REGISTRY ──────────────────────────────────────────────────────────
// All panels that live inside #userSections
const USER_PANELS = {
  'user-overview':  null,         // overview = the default section (no panel div)
  'user-live':      'panel-user-live',
  'user-lamp':      'panel-user-lamp',
  'user-analytics': 'panel-user-analytics',
  'user-history':   'panel-user-history',
  'user-alerts':    'panel-user-alerts',
  'user-settings':  'panel-user-settings',
};

const PANEL_TITLES = {
  'user-overview':  'My Dashboard',
  'user-live':      'Live Sensor View',
  'user-lamp':      'Lamp Control',
  'user-analytics': 'Analytics',
  'user-history':   'Session History',
  'user-alerts':    'My Alerts',
  'user-settings':  'Settings',
  'admin-overview': 'System Overview',
  'admin-users':    'All Users',
  'admin-devices':  'Device Fleet',
};

let _currentTarget = 'user-overview';

function showPanel(target) {
  _currentTarget = target;

  const isAdmin = target.startsWith('admin-');
  const userSec = document.getElementById('userSections');
  const adminSec = document.getElementById('adminSections');

  if (isAdmin) {
    if (userSec) userSec.style.display = 'none';
    if (adminSec) adminSec.style.display = 'block';
  } else {
    if (userSec) userSec.style.display = 'block';
    if (adminSec) adminSec.style.display = 'none';

    // Hide all sub-panels, then show the right one
    const isOverview = target === 'user-overview';
    // Default overview sections
    const overviewSections = document.querySelectorAll('#userSections > section');
    overviewSections.forEach(s => s.style.display = isOverview ? '' : 'none');

    // Named panel divs
    Object.values(USER_PANELS).forEach(id => {
      if (!id) return;
      const el = document.getElementById(id);
      if (el) el.style.display = 'none';
    });

    if (!isOverview) {
      const panelId = USER_PANELS[target];
      if (panelId) {
        const el = document.getElementById(panelId);
        if (el) el.style.display = 'block';
      }
    }

    // Load panel-specific data
    if (target === 'user-history') loadHistory();
    if (target === 'user-alerts') loadAlerts();
  }

  // Update topbar title
  const titleEl = document.getElementById('topbarTitle');
  if (titleEl) titleEl.textContent = PANEL_TITLES[target] || 'Dashboard';

  // Update nav button active states
  document.querySelectorAll('.nav-btn').forEach(btn => {
    const t = btn.dataset.target;
    if (t === target) {
      btn.className = btn.className
        .replace(/text-\[#5E5A54\]|text-\[#B5B1A8\]|hover:text-\[#141413\]|dark:hover:text-white|hover:bg-\[#EFECE6\]\/70|dark:hover:bg-\[#222026\]/g, '')
        .trim();
      if (!btn.className.includes('bg-[#141413]')) {
        btn.className += ' bg-[#141413] text-white shadow-sm';
      }
    } else {
      btn.className = btn.className
        .replace(/bg-\[#141413\]\s*text-white\s*shadow-sm/g, '')
        .trim();
      if (!btn.className.includes('text-[#5E5A54]')) {
        btn.className += ' text-[#5E5A54] dark:text-[#B5B1A8] hover:text-[#141413] dark:hover:text-white hover:bg-[#EFECE6]/70 dark:hover:bg-[#222026]';
      }
    }
  });
}

// ─── NAVIGATION ──────────────────────────────────────────────────────────────
document.querySelectorAll('.nav-btn').forEach(btn => {
  btn.addEventListener('click', e => {
    e.preventDefault();
    const target = btn.dataset.target;
    if (target) showPanel(target);
  });
});

// ─── CLOCK ───────────────────────────────────────────────────────────────────
function updateClock() {
  const clockEl = document.getElementById('current-clock');
  if (clockEl) {
    const now = new Date();
    clockEl.textContent = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }
}
setInterval(updateClock, 10000);
updateClock();

// ─── DARK THEME ──────────────────────────────────────────────────────────────
function toggleTheme() {
  const isDark = document.documentElement.classList.toggle('dark');
  localStorage.setItem('smart_study_theme', isDark ? 'dark' : 'light');
}
const themeBtn = document.getElementById('theme-btn');
if (themeBtn) themeBtn.addEventListener('click', toggleTheme);
if (localStorage.getItem('smart_study_theme') === 'dark') {
  document.documentElement.classList.add('dark');
}

// ─── REFRESH DATA ────────────────────────────────────────────────────────────
const refreshBtn = document.getElementById('refresh-data-btn');
if (refreshBtn) {
  refreshBtn.addEventListener('click', () => {
    const svg = refreshBtn.querySelector('svg');
    if (svg) svg.classList.add('rotate-180');
    fetchTelemetry();
    if (SESSION && SESSION.is_admin) pollFleet();
    setTimeout(() => { if (svg) svg.classList.remove('rotate-180'); }, 400);
  });
}

// ─── LAMP CONTROLS (dashboard panel) ─────────────────────────────────────────
const brightnessInput = document.getElementById('brightness-range');
const brightnessText  = document.getElementById('brightness-val-text');
const tempInput       = document.getElementById('colortemp-range');
const tempText        = document.getElementById('color-temp-val-text');
const presetButtons   = document.querySelectorAll('.preset-temp-btn');
const toggleModeBtn   = document.getElementById('toggle-lamp-mode');
const modeBadge       = document.getElementById('lamp-mode-label');

if (brightnessInput) {
  const updateBrightnessTrack = (pct) => {
    brightnessInput.style.background = `linear-gradient(to right, #F59E0B 0%, #D97706 ${pct}%, #E6E2D8 ${pct}%, #E6E2D8 100%)`;
  };
  brightnessInput.addEventListener('input', e => {
    const pct = e.target.value;
    if (brightnessText) brightnessText.textContent = `${pct}%`;
    updateBrightnessTrack(pct);
  });
  brightnessInput.addEventListener('change', e => {
    postLamp({ brightness: Number(e.target.value) });
  });
}

function updateTempDisplay(val) {
  if (tempText) tempText.textContent = `${val}K`;
  if (tempInput) tempInput.value = val;
  presetButtons.forEach(btn => {
    if (btn.getAttribute('data-temp') === String(val)) {
      btn.className = 'preset-temp-btn px-2 py-1 rounded-lg border border-amber-400 bg-amber-50 dark:bg-amber-950 text-[11px] font-medium text-amber-900 dark:text-amber-200 text-center';
    } else {
      btn.className = 'preset-temp-btn px-2 py-1 rounded-lg border border-[#E8E5DF] dark:border-[#2A2A2E] text-[11px] font-medium text-[#4A4742] dark:text-[#C5C2BA] hover:bg-[#F5F2EB] dark:hover:bg-[#28282D] text-center';
    }
  });
}
if (tempInput) {
  tempInput.addEventListener('input', e => updateTempDisplay(e.target.value));
  tempInput.addEventListener('change', e => postLamp({ colorTemp: Number(e.target.value) }));
}
presetButtons.forEach(btn => {
  btn.addEventListener('click', () => {
    const val = btn.getAttribute('data-temp');
    updateTempDisplay(val);
    postLamp({ colorTemp: Number(val) });
  });
});
if (toggleModeBtn) {
  toggleModeBtn.addEventListener('click', () => {
    const currentAuto = modeBadge ? modeBadge.textContent.trim() === 'AUTO' : true;
    postLamp({ autoPwm: !currentAuto });
  });
}

function postLamp(payload) {
  fetch('/api/lamp', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  }).then(r => r.json()).then(d => {
    if (modeBadge) {
      modeBadge.textContent = d.autoPwmMode ? 'AUTO' : 'MANUAL';
      modeBadge.className = d.autoPwmMode
        ? 'px-2 py-0.5 rounded-full text-[10px] font-bold tracking-wide bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800'
        : 'px-2 py-0.5 rounded-full text-[10px] font-bold tracking-wide bg-stone-100 text-stone-700 border border-stone-300';
    }
    if (toggleModeBtn) toggleModeBtn.textContent = d.autoPwmMode ? 'Switch to Manual' : 'Switch to Auto';
    syncLampPage(d);
  }).catch(() => { });
}

// ─── LAMP PAGE CONTROLS ───────────────────────────────────────────────────────
function syncLampPage(d) {
  const pct = d.lampBrightness || 75;
  const pwm = Math.round(pct / 100 * 255);
  setText('ctrl-brightness-big', `${pct}%`);
  setText('ctrl-pwm-val', pwm);
  setText('lamp-page-pct', `${pct}%`);
  const sl = document.getElementById('lamp-page-slider');
  if (sl) {
    sl.value = pct;
    sl.style.background = `linear-gradient(to right,#f5a623 ${pct}%,#EAE7DF ${pct}%)`;
  }
  const badge = document.getElementById('ctrl-mode-badge');
  if (badge) badge.textContent = d.autoPwmMode ? 'AUTO (LDR)' : 'MANUAL';
  const tBadge = document.getElementById('ctrl-temp-badge');
  if (tBadge && d.colorTemp) tBadge.textContent = `${d.colorTemp}K`;
  // Lamp glow
  const glow = document.getElementById('lamp-glow');
  if (glow) glow.style.opacity = pct / 100;
}

const lampPageSlider = document.getElementById('lamp-page-slider');
if (lampPageSlider) {
  lampPageSlider.addEventListener('input', e => {
    setText('lamp-page-pct', `${e.target.value}%`);
    e.target.style.background = `linear-gradient(to right,#f5a623 ${e.target.value}%,#EAE7DF ${e.target.value}%)`;
  });
  lampPageSlider.addEventListener('change', e => postLamp({ brightness: Number(e.target.value) }));
}
const lampPageModBtn = document.getElementById('lamp-page-mode-btn');
if (lampPageModBtn) {
  lampPageModBtn.addEventListener('click', () => {
    const badge = document.getElementById('ctrl-mode-badge');
    const isAuto = badge && badge.textContent.includes('AUTO');
    postLamp({ autoPwm: !isAuto });
    lampPageModBtn.textContent = isAuto ? 'Switch to Auto' : 'Switch to Manual';
  });
}
const lampPageTemp = document.getElementById('lamp-page-temp');
if (lampPageTemp) {
  lampPageTemp.addEventListener('change', e => {
    postLamp({ colorTemp: Number(e.target.value) });
    const tBadge = document.getElementById('ctrl-temp-badge');
    if (tBadge) tBadge.textContent = `${e.target.value}K`;
  });
}
document.querySelectorAll('.lamp-temp-preset').forEach(btn => {
  btn.addEventListener('click', () => {
    const val = btn.getAttribute('data-temp');
    postLamp({ colorTemp: Number(val) });
    const tBadge = document.getElementById('ctrl-temp-badge');
    if (tBadge) tBadge.textContent = `${val}K`;
    const ltmp = document.getElementById('lamp-page-temp');
    if (ltmp) ltmp.value = val;
  });
});

// Settings threshold
const threshRange = document.getElementById('thresh-range');
if (threshRange) {
  const updateThreshTrack = (val) => {
    const min = Number(threshRange.min), max = Number(threshRange.max);
    const pct = ((val - min) / (max - min)) * 100;
    threshRange.style.background = `linear-gradient(to right, #F59E0B 0%, #C47F0F ${pct}%, #E6E2D8 ${pct}%, #E6E2D8 100%)`;
  };
  threshRange.addEventListener('input', e => {
    setText('thresh-val', `${e.target.value} cm`);
    updateThreshTrack(e.target.value);
  });
}

// ─── TELEMETRY POLLING ────────────────────────────────────────────────────────
function fetchTelemetry() {
  fetch('/api/telemetry')
    .then(r => r.json())
    .then(d => applyTelemetry(d))
    .catch(() => { });
}

function applyTelemetry(d) {
  // ── Device Live Status ───────────────────────────────────────────
  const statusBadge = document.getElementById('device-status-badge');
  if (statusBadge) {
    if (d.isLiveHardware) {
      statusBadge.textContent = '⚡ Wokwi Live';
      statusBadge.className = 'px-2 py-0.5 text-[10px] font-bold bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300 rounded-full border border-amber-300 animate-pulse';
    } else {
      statusBadge.textContent = 'Online';
      statusBadge.className = 'px-2 py-0.5 text-[10px] font-medium bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300 rounded-full border border-emerald-200 dark:border-emerald-800';
    }
  }

  // ── Main dashboard metrics ────────────────────────────────────────
  setText('metric-distance', d.distance);
  setText('metric-distance-badge', d.distanceStatus);
  setText('metric-drowsiness', d.drowsinessScore);
  setText('metric-drowsiness-badge', d.drowsiness);
  setText('metric-lux', d.ambientLight);
  setText('metric-lux-badge', d.lightStatus);
  setText('metric-focus', d.focusScore);
  setText('cam-dist-text', `📏 ${d.distance} cm`);
  setText('cam-blink-text', `👁 ${d.eyeClosureRate}`);
  setText('posture-score-val', d.postureScore);
  setText('footer-ambient-lux', `${d.ambientLight} lux`);
  setText('footer-pwm-val', `${d.brightnessPwm || Math.round(d.lampBrightness * 2.55)} / 255`);
  if (d.autoPwmMode && brightnessInput) {
    brightnessInput.value = d.lampBrightness;
    if (brightnessText) brightnessText.textContent = `${d.lampBrightness}%`;
  }
  updateDistanceSvg(d.distance);

  // ── Live View panel ───────────────────────────────────────────────
  const buzzerOn = d.buzzerOn || false;
  const poorPosture = d.poorPosture || false;
  const buttonPressed = d.buttonPressed || false;

  // OLED display
  setText('oled-distance', d.distance);
  setText('oled-ldr', d.ambientLight);
  const postureEl = document.getElementById('oled-posture');
  if (postureEl) {
    postureEl.textContent = d.postureDisplay || (poorPosture ? 'POOR' : 'NORMAL');
    postureEl.className = poorPosture ? 'font-bold text-red-400' : 'font-bold text-emerald-300';
  }
  const alertEl = document.getElementById('oled-alert');
  if (alertEl) {
    alertEl.textContent = d.alertDisplay || 'NORMAL';
    alertEl.className = buzzerOn ? 'font-bold text-red-400 animate-pulse' : 'font-bold text-emerald-300';
  }

  // Buzzer LED indicator
  const buzzerLed = document.getElementById('buzzer-led');
  const buzzerStatus = document.getElementById('buzzer-status');
  if (buzzerLed) {
    buzzerLed.className = buzzerOn
      ? 'w-3 h-3 rounded-full bg-red-500 animate-pulse'
      : 'w-3 h-3 rounded-full bg-emerald-500 animate-pulse';
  }
  if (buzzerStatus) buzzerStatus.textContent = `Buzzer: ${buzzerOn ? 'ON' : 'OFF'}`;

  // Sensor cards in Live View
  setText('live-dist', d.distance);
  setText('live-dist-status', d.distanceStatus);
  setBarWidth('live-dist-bar', Math.min(100, d.distance));
  const distBar = document.getElementById('live-dist-bar');
  if (distBar) distBar.style.background = poorPosture ? '#EF4444' : '#10B981';

  setText('live-ldr', d.ambientLight);
  setText('live-ldr-status', d.lightStatus);
  setBarWidth('live-ldr-bar', Math.round(d.ambientLight / 4095 * 100));

  const pwmVal = d.brightnessPwm || Math.round(d.lampBrightness / 100 * 255);
  const pctVal = d.lampBrightness;
  setText('live-pwm', pwmVal);
  setText('live-pwm-pct', `${pctVal}%`);
  setBarWidth('live-pwm-bar', pctVal);

  // Button indicator
  const btnDot = document.getElementById('btn-dot');
  const btnLabel = document.getElementById('btn-label');
  if (btnDot) btnDot.className = buttonPressed ? 'w-3 h-3 rounded-full bg-rose-500' : 'w-3 h-3 rounded-full bg-[#D4CEBF]';
  if (btnLabel) btnLabel.textContent = buttonPressed ? 'PRESSED (Drowsy!)' : 'Not Pressed';

  // Serial monitor
  pushSerial(`Distance: ${d.distance} cm | Light: ${d.ambientLight} | Button: ${buttonPressed ? '0' : '1'} | Posture: ${d.postureDisplay || (poorPosture ? 'POOR' : 'NORMAL')} | Drowsiness: ${d.alertDisplay || 'NORMAL'}`);

  // ── Lamp Control page ─────────────────────────────────────────────
  setText('lamp-ldr-display', d.ambientLight);
  setText('lamp-pwm-display', pwmVal);
  syncLampPage({ lampBrightness: pctVal, autoPwmMode: d.autoPwmMode, colorTemp: d.colorTemp });

  // ── Analytics page ────────────────────────────────────────────────
  setText('analytics-posture', `${d.postureScore}%`);
  setBarWidth('analytics-posture-bar', d.postureScore);
  setText('analytics-focus', `${d.focusScore}%`);
  setBarWidth('analytics-focus-bar', d.focusScore);
}

function pushSerial(msg) {
  const sm = document.getElementById('serial-monitor');
  if (!sm) return;
  _serialMsgId++;
  if (sm.children.length > 30) sm.removeChild(sm.children[1]);
  const p = document.createElement('p');
  p.className = 'text-emerald-400';
  const now = new Date();
  p.textContent = `[${now.toLocaleTimeString()}] ${msg}`;
  sm.appendChild(p);
  sm.scrollTop = sm.scrollHeight;
}

function setText(id, val) {
  const el = document.getElementById(id);
  if (el) el.textContent = val;
}

function setBarWidth(id, pct) {
  const el = document.getElementById(id);
  if (el) el.style.width = `${Math.max(0, Math.min(100, pct))}%`;
}

function updateDistanceSvg(dist) {
  const linePath = document.getElementById('distance-line-path');
  const areaPath = document.getElementById('distance-area-path');
  const dot = document.getElementById('distance-dot');
  const dotHalo = document.getElementById('distance-dot-halo');
  if (!linePath || !areaPath) return;

  // Real chart bounds: 65cm -> y=20, 20cm -> y=200
  const clampedDist = Math.max(15, Math.min(68, dist));
  const yVal = Math.round(Math.max(20, Math.min(195, 200 - ((clampedDist - 20) / 45) * 180)));

  const isPoor = dist > 0 && dist < 25;
  const strokeColor = isPoor ? '#EF4444' : '#059669';
  const areaFill = isPoor ? 'url(#distanceGradientWarning)' : 'url(#distanceGradient)';

  const dLine = `M 40 100 C 60 40, 80 45, 95 65 C 110 85, 125 150, 140 145 C 155 140, 165 20, 180 25 C 195 30, 205 180, 220 185 C 235 190, 240 30, 255 25 C 270 20, 280 110, 295 105 C 310 100, 320 30, 335 35 C 350 40, 360 170, 375 170 C 390 170, 400 15, 415 15 C 430 15, 455 ${yVal}, 490 ${yVal}`;
  linePath.setAttribute('d', dLine);
  linePath.setAttribute('stroke', strokeColor);
  areaPath.setAttribute('d', `${dLine} L 490 200 L 40 200 Z`);
  areaPath.setAttribute('fill', areaFill);

  if (dot) {
    dot.setAttribute('cx', '490');
    dot.setAttribute('cy', yVal);
    dot.setAttribute('fill', strokeColor);
  }
  if (dotHalo) {
    dotHalo.setAttribute('cx', '490');
    dotHalo.setAttribute('cy', yVal);
    dotHalo.setAttribute('stroke', strokeColor);
  }
}

// ─── HISTORY PANEL ────────────────────────────────────────────────────────────
function loadHistory() {
  fetch('/api/history').then(r => r.json()).then(d => {
    const tbody = document.getElementById('history-table-body');
    if (!tbody || !d.history) return;
    tbody.innerHTML = d.history.map(row => {
      const pColor = row.posture >= 85 ? 'text-emerald-600' : row.posture >= 70 ? 'text-amber-600' : 'text-rose-600';
      const fColor = row.focus >= 85 ? 'text-emerald-600' : row.focus >= 70 ? 'text-amber-600' : 'text-rose-600';
      return `<tr class="hover:bg-[#F5F2EB] dark:hover:bg-[#25252A] transition-colors">
        <td class="px-5 py-3 font-medium">${row.date}</td>
        <td class="px-5 py-3">${row.duration}</td>
        <td class="px-5 py-3 font-mono">${row.distance} cm</td>
        <td class="px-5 py-3 font-bold ${pColor}">${row.posture}%</td>
        <td class="px-5 py-3 font-bold ${fColor}">${row.focus}%</td>
        <td class="px-5 py-3">
          <span class="px-2 py-0.5 rounded-full text-[10px] font-bold ${row.alerts === 0 ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-700'}">${row.alerts} alert${row.alerts !== 1 ? 's' : ''}</span>
        </td>
      </tr>`;
    }).join('');
  }).catch(() => { });
}

// ─── ALERTS PANEL ────────────────────────────────────────────────────────────
function loadAlerts() {
  fetch('/api/alerts').then(r => r.json()).then(d => {
    const list = document.getElementById('alerts-full-list');
    if (!list || !d.alerts) return;
    list.innerHTML = d.alerts.map(a => {
      const sev = a.severity || '';
      const colors = sev === 'Critical' ? 'bg-[#FFF8F8] border-rose-200/80'
        : sev === 'Warning' ? 'bg-[#FFFBF0] border-amber-200/80'
        : 'bg-[#F0F7FF] border-sky-200/80';
      const dotColor = sev === 'Critical' ? 'bg-rose-500' : sev === 'Warning' ? 'bg-amber-500' : 'bg-sky-500';
      const badgeColor = sev === 'Critical' ? 'bg-rose-100 text-rose-700' : sev === 'Warning' ? 'bg-amber-100 text-amber-800' : 'bg-sky-100 text-sky-800';
      const badgeText = sev === 'Critical' ? 'HIGH' : sev === 'Warning' ? 'MED' : 'INFO';
      const ts = a.timestamp || '';
      return `<div class="p-3 rounded-2xl ${colors} border flex items-start gap-3">
        <div class="w-2 h-2 rounded-full ${dotColor} mt-1.5 shrink-0"></div>
        <div class="flex-1 min-w-0">
          <div class="flex items-center justify-between">
            <p class="text-xs font-semibold">${a.type}</p>
            <span class="text-[10px] font-mono text-[#7A7670]">${ts}</span>
          </div>
          <p class="text-[11px] text-[#7A7670] mt-0.5">${a.action || ''} · Measured: ${a.value || ''}</p>
        </div>
        <span class="px-1.5 py-0.5 text-[9px] font-bold ${badgeColor} rounded tracking-wider">${badgeText}</span>
      </div>`;
    }).join('');
  }).catch(() => { });
}

// ─── ADMIN FLEET POLLING ──────────────────────────────────────────────────────
function pollFleet() {
  fetch('/api/fleet')
    .then(r => r.json())
    .then(d => {
      renderAdminUserCards(d.fleet);
      renderAdminUserTable(d.fleet);
    })
    .catch(() => { });
}

function renderAdminUserCards(fleet) {
  const usg = document.getElementById('userStatusGrid');
  if (!usg) return;
  usg.innerHTML = fleet.map(u => {
    const isOnline = u.status === 'online';
    const buzzerClass = u.buzzerOn ? 'bg-red-500 animate-pulse' : 'bg-[#D4CEBF]';
    return `<div class="bg-white dark:bg-[#1A1A1E] rounded-2xl p-4 border border-[#E8E5DF] dark:border-[#2A2A2E] shadow-xs">
      <div class="flex items-center gap-3 mb-3">
        <div class="w-8 h-8 rounded-lg bg-[#141413] text-amber-400 font-bold text-xs flex items-center justify-center">${u.avatar}</div>
        <div class="flex-1">
          <h4 class="font-bold text-xs text-[#141413] dark:text-white">${u.name}</h4>
          <span class="text-[10px] text-[#7A7670] dark:text-[#9E9A92] font-mono">${u.device}</span>
        </div>
        <span class="px-2 py-0.5 text-[10px] font-semibold rounded-full ${isOnline ? 'bg-emerald-50 text-emerald-700 border border-emerald-200' : 'bg-amber-50 text-amber-700 border border-amber-200'}">${isOnline ? 'Online' : 'Idle'}</span>
      </div>
      <div class="grid grid-cols-2 gap-2 text-xs">
        <div class="bg-[#F5F2EB] dark:bg-[#25252A] p-2 rounded-lg">
          <span class="text-[9px] font-bold uppercase text-[#7A7670] block">Distance</span>
          <span class="font-bold text-[#141413] dark:text-white ${u.poorPosture ? 'text-rose-600' : ''}">${u.distance ? u.distance + ' cm' : '—'}</span>
        </div>
        <div class="bg-[#F5F2EB] dark:bg-[#25252A] p-2 rounded-lg">
          <span class="text-[9px] font-bold uppercase text-[#7A7670] block">Focus</span>
          <span class="font-bold text-emerald-600">${u.focus}%</span>
        </div>
      </div>
      <div class="flex items-center gap-2 mt-2">
        <div class="w-2 h-2 rounded-full ${buzzerClass}"></div>
        <span class="text-[10px] text-[#7A7670]">Buzzer: ${u.buzzerOn ? 'ON' : 'off'}</span>
      </div>
    </div>`;
  }).join('');
}

function renderAdminUserTable(fleet) {
  const aut = document.getElementById('adminUserTable');
  if (!aut) return;
  aut.innerHTML = fleet.map(u => {
    return `<tr class="hover:bg-[#F5F2EB] dark:hover:bg-[#25252A] transition-colors">
      <td class="py-3 px-2 font-semibold text-[#141413] dark:text-white flex items-center gap-2">
        <div class="w-6 h-6 rounded bg-[#141413] text-amber-400 font-bold text-[10px] flex items-center justify-center">${u.avatar}</div>
        ${u.name}
      </td>
      <td class="py-3 px-2 font-mono text-[11px]">${u.device}</td>
      <td class="py-3 px-2"><span class="px-2 py-0.5 rounded-full text-[10px] font-bold ${u.status === 'online' ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-700'}">${u.status}</span></td>
      <td class="py-3 px-2 font-bold ${u.poorPosture ? 'text-rose-600' : ''}">${u.distance ? u.distance + ' cm' : '—'}</td>
      <td class="py-3 px-2"><span class="px-2 py-0.5 rounded text-[10px] font-semibold ${u.drowsiness === 'Drowsy' ? 'bg-rose-100 text-rose-700' : 'bg-emerald-100 text-emerald-800'}">${u.drowsiness}</span></td>
      <td class="py-3 px-2 font-bold">${u.lamp}%</td>
      <td class="py-3 px-2 font-bold text-emerald-600">${u.focus}%</td>
      <td class="py-3 px-2 text-[#7A7670] text-[11px]">${u.session}</td>
    </tr>`;
  }).join('');
}



// ─── BOOTSTRAP / INITIALIZATION ──────────────────────────────────────────────
fetch('/api/session')
  .then(r => r.json())
  .then(data => {
    if (data.ok) {
      SESSION = data;
      const u = data.user;
      const isAdmin = data.is_admin;

      setText('welcome-user-name', '');
      const wn = document.getElementById('welcome-user-name');
      if (wn) wn.innerHTML = `Welcome, ${u.name} <span class="text-2xl animate-bounce">👋</span>`;
      setText('sbUserName', u.name);
      setText('tbUserName', u.name);
      setText('sbUserRole', isAdmin ? 'Administrator' : 'Student');
      setText('tbUserRole', isAdmin ? 'Admin Console' : 'Active');
      setText('rolePillText', isAdmin ? 'Admin Workstation' : 'Student Workstation');
      setText('sbAvatar', u.avatar);
      setText('tbAvatar', u.avatar);

      if (data.device) {
        setText('sb-ip-val', `IP: ${data.device.ip}`);
        setText('sb-fw-val', `FW: ${data.device.firmware}`);
        setText('sb-up-val', `Up: ${data.device.uptime}`);
      }

      const adminBadge = document.getElementById('adminBadge');
      const adminNav   = document.getElementById('adminNav');
      const userNav    = document.getElementById('userNav');

      if (isAdmin) {
        if (adminBadge) adminBadge.style.display = 'flex';
        if (adminNav)   adminNav.style.display = 'block';
        if (userNav)    userNav.style.display = 'none';
        showPanel('admin-overview');
        pollFleet();
        fleetInterval = setInterval(pollFleet, 4000);
      } else {
        if (adminBadge) adminBadge.style.display = 'none';
        if (adminNav)   adminNav.style.display = 'none';
        if (userNav)    userNav.style.display = 'block';
        showPanel('user-overview');
      }

      fetchTelemetry();
      telemetryInterval = setInterval(fetchTelemetry, 3000);
    }
  })
  .catch(() => {
    showPanel('user-overview');
    fetchTelemetry();
    telemetryInterval = setInterval(fetchTelemetry, 3000);
  });

