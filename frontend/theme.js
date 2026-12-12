/* Theme switch: light, dark and Christmas. One small icon button at the top of every page cycles through them; the
   choice is kept in localStorage. `?theme=dark` (or light, christmas) in the URL sets it too, handy for the demo.
   Loaded as a classic script in <head>, so the theme is set before the first paint (no flash of the light page).
   Colours live in theme.css; this file only sets `data-theme` on <html>, adds the button and, at Christmas, snow. */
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

  const BAR = { light: '#f7f7f5', dark: '#0e1117', christmas: '#fbf7f1' };  // browser UI colour (meta theme-color)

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
    for (let i = 0; i < 36; i += 1) {
      const flake = document.createElement('span');
      const size = 3 + Math.random() * 5;
      flake.style.cssText = `left:${Math.random() * 100}%;width:${size}px;height:${size}px;`
        + `animation-duration:${9 + Math.random() * 10}s,${3 + Math.random() * 3}s;`
        + `animation-delay:${-Math.random() * 18}s,${-Math.random() * 3}s;opacity:${0.45 + Math.random() * 0.5}`;
      layer.append(flake);
    }
    document.body.append(layer);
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
    snow(theme === 'christmas');
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();
