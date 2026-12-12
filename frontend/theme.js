/* Theme switch: light, dark and Christmas. One small icon button at the top of every page cycles through them; the
   choice is kept in localStorage. `?theme=dark` (or light, christmas) in the URL sets it too, handy for the demo.
   Loaded as a classic script in <head>, so the theme is set before the first paint (no flash of the light page).
   Colours live in theme.css; this file only sets `data-theme` on <html>, adds the button and, at Christmas, the
   decorations drawn as inline SVG: snow, the bulbs of the string of lights, Santa's sleigh, a snowy landscape along
   the bottom and a "Merry Christmas" banner (removed again when the theme changes). */
(() => {
  const THEMES = ['light', 'dark', 'christmas'];
  const KEY = 'visitlens-theme';
  const NAMES = { light: 'Light', dark: 'Dark', christmas: 'Christmas' };
  const ICONS = {
    light: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6 6 6M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"/></svg>',
    dark: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z"/></svg>',
    christmas: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2.5 13 5l2.6.2-2 1.7.6 2.6L12 8.1 9.8 9.5l.6-2.6-2-1.7L11 5Z" fill="currentColor"/><path d="m12 9.5-4.5 5h2.5L6 19h12l-4-4.5h2.5Z"/><path d="M12 19v2.5"/></svg>',
  };

  function stored() {
    try { return localStorage.getItem(KEY); } catch { return null; }
  }

  function initial() {
    const asked = new URLSearchParams(location.search).get('theme');
    if (THEMES.includes(asked)) return asked;
    const saved = stored();
    if (THEMES.includes(saved)) return saved;
    return matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }

  const BAR = { light: '#f7f7f5', dark: '#0e1117', christmas: '#c8102e' };  // browser UI colour (meta theme-color)

  function paint() {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', BAR[theme]);
  }

  let theme = initial();
  paint();

  function snow(on) {
    let layer = document.querySelector('.theme-snow');
    if (!on) { layer?.remove(); return; }
    if (layer || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    layer = document.createElement('div');
    layer.className = 'theme-snow';
    layer.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < 46; i += 1) {
      const flake = document.createElement('span');
      const isFlake = i % 3 === 0;  // every third one is a six-pointed flake, the rest are soft dots
      const size = isFlake ? 11 + Math.random() * 9 : 3 + Math.random() * 5;
      if (isFlake) { flake.className = 'flake'; flake.textContent = '\u2744'; flake.style.fontSize = `${size}px`; }
      else flake.style.cssText = `width:${size}px;height:${size}px;`;
      flake.style.left = `${Math.random() * 100}%`;
      flake.style.animationDuration = `${10 + Math.random() * 10}s,${3 + Math.random() * 3}s`;
      flake.style.animationDelay = `${-Math.random() * 20}s,${-Math.random() * 3}s`;
      flake.style.opacity = String(0.55 + Math.random() * 0.45);
      layer.append(flake);
    }
    document.body.append(layer);
  }

  // one bulb about every 40 px along the top bar or the board header; refilled when the header changes width
  function fillLights(string, host) {
    const count = Math.max(6, Math.round((host.clientWidth - 60) / 40));
    if (string.childElementCount !== count) string.replaceChildren(...Array.from({ length: count }, () => document.createElement('i')));
  }

  function lights(host) {
    if (!host) return;
    const string = document.createElement('div');
    string.className = 'theme-lights';
    string.setAttribute('aria-hidden', 'true');
    host.append(string);
    fillLights(string, host);
    if ('ResizeObserver' in window) new ResizeObserver(() => fillLights(string, host)).observe(host);
  }

  const TREE = (x, y, k) => `<g transform="translate(${x} ${y}) scale(${k})"><rect x="-5" y="-12" width="10" height="12" fill="#8a5a33"/><polygon points="0,-80 18,-56 -18,-56" fill="#2f9a55"/><polygon points="0,-66 26,-36 -26,-36" fill="#278a4b"/><polygon points="0,-48 34,-12 -34,-12" fill="#1f7a40"/><path d="M-12 -56q6 3 12 0q6 3 12 0M-18 -36q9 4 18 0q9 4 18 0M-26 -12q13 4 26 0q13 4 26 0" stroke="#fff" stroke-width="3" fill="none" stroke-linecap="round"/><circle cx="-6" cy="-46" r="2.8" fill="#ff3b3b"/><circle cx="9" cy="-30" r="2.8" fill="#ffc83d"/><circle cx="-14" cy="-22" r="2.8" fill="#4fc3f7"/><circle cx="15" cy="-18" r="2.8" fill="#ff3b3b"/><polygon points="0,-90 2.5,-83 9,-83 4,-79 6,-72 0,-76 -6,-72 -4,-79 -9,-83 -2.5,-83" fill="#ffd23f"/></g>`;
  const GIFT = (x, y, w, h, box, band) => `<g transform="translate(${x} ${y})"><rect x="0" y="${-h}" width="${w}" height="${h}" rx="1.5" fill="${box}"/><rect x="${w / 2 - 2}" y="${-h}" width="4" height="${h}" fill="${band}"/><rect x="0" y="${-h / 2 - 2}" width="${w}" height="4" fill="${band}"/><path d="M${w / 2} ${-h} q-7 -8 -9 -1 q2 3 9 1 q7 -8 9 -1 q-2 3 -9 1" fill="${band}"/></g>`;
  const SNOWMAN = (x, y) => `<g transform="translate(${x} ${y})" stroke="#c9d5e2" stroke-width="1.2"><circle cy="-15" r="15" fill="#fff"/><circle cy="-38" r="11" fill="#fff"/><circle cy="-56" r="8" fill="#fff"/><path d="M-10 -40 l-14 -9 M10 -40 l14 -10" stroke="#6b4a2b" stroke-width="2"/><rect x="-7" y="-73" width="14" height="10" fill="#222" stroke="none"/><rect x="-10" y="-64" width="20" height="3" fill="#222" stroke="none"/><path d="M-8 -49 q8 4 16 0 l1 4 q-9 4 -18 0z M4 -47 l3 9 l3 -1 l-2 -9z" fill="#c8102e" stroke="none"/><circle cx="-3" cy="-58" r="1.2" fill="#222" stroke="none"/><circle cx="3" cy="-58" r="1.2" fill="#222" stroke="none"/><path d="M0 -55 l9 2 l-9 2z" fill="#f57c00" stroke="none"/><circle cy="-36" r="1.4" fill="#222" stroke="none"/><circle cy="-31" r="1.4" fill="#222" stroke="none"/></g>`;
  const GROUND = `<svg class="ground-hills" viewBox="0 0 1440 46" preserveAspectRatio="none"><path d="M0 20 C160 4 300 18 460 14 S760 2 920 14 S1200 22 1440 10 V46 H0Z" fill="#eef3f9"/><path d="M0 28 C200 14 340 30 520 24 S860 12 1040 24 S1300 30 1440 22 V46 H0Z" fill="#fff" stroke="#d3dde8" stroke-width="1.5"/></svg>`
    + `<svg class="ground-left" viewBox="0 0 280 90">${TREE(48, 86, 0.95)}${TREE(118, 88, 0.62)}${GIFT(146, 86, 24, 19, '#c8102e', '#ffd23f')}${GIFT(172, 86, 17, 13, '#1e88e5', '#fff')}<g transform="translate(232 84) scale(1.15)">${SNOWMAN(0, 0)}</g></svg>`
    + `<svg class="ground-right" viewBox="0 0 280 90">${GIFT(34, 86, 19, 15, '#1b7f3b', '#ff3b3b')}${GIFT(56, 86, 26, 21, '#ffd23f', '#c8102e')}${TREE(130, 88, 0.62)}${TREE(200, 86, 0.95)}${TREE(255, 88, 0.7)}</svg>`;
  const REINDEER = (x, y, nose) => `<g transform="translate(${x} ${y})"><path d="M24 -21 l-4 -10 M21 -27 l-5 -2 M27 -21 l2 -10 M29 -27 l5 -2" stroke="#5b3a22" stroke-width="1.8" stroke-linecap="round"/><path d="M-14 5 l-9 9 M-8 6 l-4 12 M10 6 l7 10 M15 5 l11 7" stroke="#6e4428" stroke-width="3" stroke-linecap="round"/><ellipse rx="20" ry="8.5" fill="#8d5a35"/><path d="M13 -4 L21 -17 L28 -14 L20 3Z" fill="#8d5a35"/><ellipse cx="27" cy="-17" rx="7.5" ry="5" fill="#8d5a35"/><path d="M22 -20 l-5 -3 l4 -1z" fill="#6e4428"/><circle cx="29" cy="-18.5" r="1.1" fill="#111"/><circle cx="34.5" cy="-16" r="2.8" fill="${nose}"/><circle cx="-20" cy="-3" r="3.2" fill="#fff"/><path d="M14 -5 q6 6 10 -6" stroke="#c8102e" stroke-width="2.4" fill="none"/><circle cx="19" cy="-1" r="2" fill="#ffd23f"/></g>`;
  const SLEIGH = `<svg viewBox="0 -16 300 100"><g fill="#ffd23f" opacity=".75"><circle cx="8" cy="44" r="1.6"/><circle cx="18" cy="36" r="1.2"/><circle cx="4" cy="30" r="1"/><circle cx="22" cy="52" r="1.3"/></g>`
    + `<path d="M116 38 Q165 26 205 47 M205 47 Q236 36 262 46" stroke="#d4a017" stroke-width="1.6" fill="none"/>`
    + REINDEER(205, 52, '#3b2416') + REINDEER(262, 48, '#ff2a2a')
    + `<circle cx="296.5" cy="32" r="5" fill="#ff2a2a" opacity=".25"/>`
    + `<ellipse cx="56" cy="24" rx="14" ry="12" fill="#7a4a2a"/><rect x="47" y="6" width="11" height="9" fill="#1e88e5"/><rect x="57" y="9" width="9" height="8" fill="#3ddc84"/>`
    + `<circle cx="86" cy="27" r="13" fill="#d7192f"/><rect x="74" y="28" width="25" height="4" fill="#222"/><rect x="84" y="27.5" width="5" height="5" fill="none" stroke="#ffd23f" stroke-width="1.2"/>`
    + `<path d="M93 24 Q104 26 112 35" stroke="#d7192f" stroke-width="6" stroke-linecap="round" fill="none"/><circle cx="113" cy="36" r="3" fill="#222"/>`
    + `<circle cx="90" cy="8" r="7" fill="#f5c9a5"/><path d="M83 9 Q89 24 98 9 Q90 13 83 9Z" fill="#fff"/><circle cx="93" cy="6.5" r="1" fill="#222"/><circle cx="95.5" cy="9" r="1.6" fill="#e8998a"/>`
    + `<path d="M82 4 Q85 -10 101 -5 L98 -1 Q93 -3 97 4Z" fill="#d7192f"/><rect x="81" y="1.5" width="17" height="4.5" rx="2.2" fill="#fff"/><circle cx="101" cy="-5" r="3.2" fill="#fff"/>`
    + `<path d="M40 30 Q40 58 70 60 L118 60 Q128 60 126 46 L122 34 Q110 40 96 38 L70 38 Q60 26 48 24 Q40 24 40 30Z" fill="#c8102e" stroke="#8e0a1d" stroke-width="1.5"/>`
    + `<path d="M45 34 Q50 52 72 54 L119 54" stroke="#ffd23f" stroke-width="2" fill="none"/>`
    + `<path d="M24 64 Q22 70 30 70 L120 70 Q134 70 134 60 M52 60 L48 70 M102 60 L102 70" stroke="#ffd23f" stroke-width="3" stroke-linecap="round" fill="none"/></svg>`;

  function festive(on) {
    document.querySelectorAll('.theme-sleigh, .theme-ground, .theme-greeting').forEach((node) => node.remove());
    if (!on) return;
    const add = (tag, cls, html, parent, before = null) => {
      const node = document.createElement(tag);
      node.className = cls;
      node.setAttribute('aria-hidden', 'true');
      node.innerHTML = html;
      parent.insertBefore(node, before);
      return node;
    };
    add('div', 'theme-ground', GROUND, document.body);
    add('div', 'theme-sleigh', SLEIGH, document.body);
    const title = document.querySelector('.board-top h1');
    const bar = document.querySelector('.topbar-inner');
    const text = '\u2605 Merry Christmas \u2605';
    if (title) add('span', 'theme-greeting', text, title.parentElement, title.nextSibling);
    else if (bar) add('span', 'theme-greeting', text, bar);
  }

  function render(button) {
    const next = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
    button.innerHTML = ICONS[theme];
    button.title = `Theme: ${NAMES[theme]}. Click for ${NAMES[next]}.`;
    button.setAttribute('aria-label', `Theme: ${NAMES[theme]}. Switch to ${NAMES[next]}`);
  }

  function apply(next, button) {
    theme = next;
    paint();
    try { localStorage.setItem(KEY, theme); } catch { /* private mode: the choice lasts for this page only */ }
    render(button);
    snow(theme === 'christmas');
    festive(theme === 'christmas');
  }

  function mount() {
    paint();  // the meta tag comes after this script in <head>
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'theme-toggle';
    button.addEventListener('click', () => apply(THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length], button));
    render(button);
    // the visit page's top bar, the board's header; otherwise a small fixed button in the top right corner
    const host = document.querySelector('.topbar-inner') || document.querySelector('.board-top');
    if (host) host.append(button);
    else { button.classList.add('theme-toggle-fixed'); document.body.append(button); }
    lights(host);
    snow(theme === 'christmas');
    festive(theme === 'christmas');
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();
