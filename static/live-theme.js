/* The room screen's look: turns a saved design (event_design.py) into colours,
   type, backdrop and section graphics. Shared by the live screen, the hall
   player and the Screen design page, so a preview is the real thing.

   Whatever a design asks for, the result stays dark and readable: backgrounds
   are darkened and accents lightened here until they meet contrast. */
(function () {
  'use strict';
  // common.js declares EM as a script constant, which is not a window property.
  const shared = typeof EM === 'undefined' ? (window.EM ||= {}) : EM;

  // ── colour ──
  const parse = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
  const format = rgb => '#' + rgb.map(v => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')).join('');
  const mix = (a, b, amount) => { const x = parse(a), y = parse(b); return format(x.map((v, i) => v + (y[i] - v) * amount)); };
  const luminance = hex => { const [r, g, b] = parse(hex).map(v => { v /= 255; return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * r + .7152 * g + .0722 * b; };
  const contrast = (a, b) => { const [x, y] = [luminance(a), luminance(b)].sort((m, n) => n - m); return (x + .05) / (y + .05); };
  function until(color, target, ok) {
    for (let step = 0; step < 20 && !ok(color); step++) color = mix(color, target, .08);
    return ok(color) ? color : target;
  }
  const DARKEST = .022;

  const FALLBACK = {template: 'midnight', background: '#05070d', accent: '#3d9bff', accent2: '#34d6a4', backdrop: 'aurora', font: 'system',
    corners: 'soft', graphics: 'illustrated', motion: true, logo_size: 'medium', show: {clock: true, progress: true, next: true}, sections: []};

  function palette(design) {
    const bg = until(design.background, '#000000', c => luminance(c) <= DARKEST);
    const surface = mix(bg, '#ffffff', .085), raised = mix(mix(bg, design.accent, .16), '#ffffff', .07);
    const readable = c => until(c, '#ffffff', x => contrast(x, surface) >= 4.5 && contrast(x, raised) >= 4.5);
    const accent = readable(design.accent), accent2 = readable(design.accent2);
    return {'--bg1': bg, '--bg2': mix(bg, design.accent, .2), '--glass': surface, '--glass2': raised, '--line': mix(bg, '#ffffff', .2),
      '--ink': '#f7f7f9', '--mut': until(mix(bg, '#ffffff', .68), '#ffffff', c => contrast(c, surface) >= 5.5 && contrast(c, raised) >= 5.5), '--c1': accent, '--c2': accent2,
      '--c4': mix(accent, accent2, .5), '--on1': contrast('#0a0a0c', accent) > contrast('#ffffff', accent) ? '#0a0a0c' : '#ffffff'};
  }

  const FONTS = {
    system: ['-apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", system-ui, sans-serif', 700, '-.035em', 1],
    grotesk: ['"EM Grotesk", system-ui, sans-serif', 700, '-.035em', 1],
    serif: ['"EM Serif", Georgia, serif', 400, '-.012em', 1.06],
    condensed: ['"EM Condensed", "Arial Narrow", system-ui, sans-serif', 700, '-.005em', 1.24],
    rounded: ['"EM Rounded", ui-rounded, system-ui, sans-serif', 600, '-.012em', 1.02]
  };
  const RADIUS = {soft: 22, round: 44, square: 3};
  const LOGO = {small: .72, medium: 1, large: 1.4};

  // ── section graphics ──
  // One set of flat shapes in the theme's own colours. a and b are the accents,
  // i the ink, d the background, s a soft shade laid over any of them.
  const S = 'fill="#000" opacity=".2"';
  const ART = {
    arrival: '<path d="M150 40h20l30 70 30-70h20l-34 84h-32z" fill="var(--b)"/><rect x="92" y="112" width="216" height="248" rx="26" fill="var(--a)"/><rect x="92" y="112" width="216" height="62" rx="26" fill="var(--i)"/><rect x="92" y="150" width="216" height="26" fill="var(--i)"/><rect x="172" y="126" width="56" height="14" rx="7" fill="var(--d)"/><circle cx="200" cy="232" r="32" fill="var(--d)"/><path d="M142 318c4-34 28-48 58-48s54 14 58 48z" fill="var(--d)"/><rect x="132" y="332" width="136" height="10" rx="5" fill="var(--d)" opacity=".45"/>',
    welcome: '<path d="M84 360V150a116 116 0 0 1 232 0v210z" fill="var(--a)"/><path d="M118 360V154a82 82 0 0 1 164 0v206z" fill="var(--d)"/><path d="M118 154a82 82 0 0 1 82-82v288h-82z" fill="var(--b)"/><path d="M200 72l54 34v254h-54z" ' + S + '/><circle cx="182" cy="232" r="8" fill="var(--d)"/><path d="M118 360l-48 20h260l-48-20z" fill="var(--i)"/><g fill="var(--i)"><circle cx="248" cy="190" r="6"/><circle cx="262" cy="150" r="4"/><circle cx="236" cy="138" r="5"/></g>',
    keynote: '<rect x="146" y="58" width="108" height="176" rx="54" fill="var(--i)"/><path d="M146 146h108v34a54 54 0 0 1-108 0z" fill="var(--a)"/><path d="M200 58a54 54 0 0 1 54 54v68a54 54 0 0 1-54 54z" ' + S + '/><g stroke="var(--d)" stroke-width="7" stroke-linecap="round"><path d="M168 96h28M168 118h28"/></g><path d="M112 164v16a88 88 0 0 0 176 0v-16" fill="none" stroke="var(--b)" stroke-width="16" stroke-linecap="round"/><path d="M200 268v64" stroke="var(--b)" stroke-width="16"/><rect x="134" y="328" width="132" height="22" rx="11" fill="var(--b)"/>',
    panel: '<path d="M52 92a26 26 0 0 1 26-26h108a26 26 0 0 1 26 26v52a26 26 0 0 1-26 26h-60l-34 30v-30H78a26 26 0 0 1-26-26z" fill="var(--a)"/><path d="M234 128a22 22 0 0 1 22-22h70a22 22 0 0 1 22 22v36a22 22 0 0 1-22 22h-12v26l-28-26h-30a22 22 0 0 1-22-22z" fill="var(--b)"/><g fill="var(--d)"><circle cx="98" cy="118" r="10"/><circle cx="132" cy="118" r="10"/><circle cx="166" cy="118" r="10"/></g><g fill="var(--i)"><circle cx="106" cy="256" r="30"/><circle cx="200" cy="244" r="34"/><circle cx="294" cy="256" r="30"/><path d="M52 360c0-44 22-64 54-64s54 20 54 64zM240 360c0-44 22-64 54-64s54 20 54 64z"/></g><path d="M138 360c0-50 26-72 62-72s62 22 62 72z" fill="var(--a)"/><path d="M40 354h320v16H40z" fill="var(--b)"/>',
    workshop: '<path d="M70 250l98-98 46 46-98 98a32 32 0 0 1-46-46z" fill="var(--b)"/><path d="M144 178l24-24 46 46-24 24z" ' + S + '/><path d="M160 132l58-58c22-22 58-26 92-8l-46 40 26 28 14 14-20 20-14-14-32 32z" fill="var(--i)"/><path d="M300 334L190 224l32-32 110 110a23 23 0 0 1-32 32z" fill="var(--a)"/><path d="M190 224l32-32-34-34a56 56 0 0 0-70-72l34 34-6 36-36 6-34-34a56 56 0 0 0 72 70z" fill="var(--a)"/><circle cx="310" cy="312" r="8" fill="var(--d)"/>',
    coffee: '<g fill="none" stroke="var(--b)" stroke-width="13" stroke-linecap="round" class="lt-steam"><path d="M142 116c-16-20 16-34 0-58"/><path d="M194 116c-16-20 16-34 0-58"/><path d="M246 116c-16-20 16-34 0-58"/></g><path d="M282 184h20a46 46 0 0 1 0 92h-30" fill="none" stroke="var(--a)" stroke-width="20"/><path d="M92 146h204v96a84 84 0 0 1-84 84h-36a84 84 0 0 1-84-84z" fill="var(--a)"/><path d="M194 146h102v96a84 84 0 0 1-84 84h-18z" ' + S + '/><ellipse cx="194" cy="148" rx="102" ry="20" fill="var(--i)"/><ellipse cx="194" cy="150" rx="82" ry="12" fill="var(--d)"/><rect x="66" y="336" width="256" height="20" rx="10" fill="var(--i)"/>',
    lunch: '<circle cx="200" cy="208" r="128" fill="var(--i)"/><circle cx="200" cy="208" r="92" fill="var(--d)" opacity=".16"/><path d="M200 136c44 0 74 30 74 72h-148c0-42 30-72 74-72z" fill="var(--a)"/><path d="M118 208h164a82 82 0 0 1-164 0z" fill="var(--b)"/><path d="M200 208h82a82 82 0 0 1-82 82z" ' + S + '/><g fill="var(--i)"><circle cx="176" cy="172" r="6"/><circle cx="206" cy="160" r="6"/><circle cx="232" cy="180" r="6"/></g><g fill="var(--a)"><path d="M34 84h10v62h10V84h10v62h10V84h10v74a25 25 0 0 1-17 24v148a8 8 0 0 1-16 0V182a25 25 0 0 1-17-24z"/><path d="M342 84c22 20 30 60 24 116h-12v130a8 8 0 0 1-16 0V92a8 8 0 0 1 4-8z"/></g>',
    networking: '<g stroke="var(--i)" stroke-width="9" opacity=".55"><path d="M200 196L96 112M200 196l112-76M200 196l-86 116M200 196l100 104M96 112l216 8M114 312l186-12"/></g><circle cx="200" cy="196" r="58" fill="var(--a)"/><circle cx="200" cy="180" r="19" fill="var(--d)"/><path d="M164 230c2-22 16-30 36-30s34 8 36 30a58 58 0 0 1-72 0z" fill="var(--d)"/><circle cx="96" cy="112" r="40" fill="var(--b)"/><circle cx="312" cy="120" r="34" fill="var(--i)"/><circle cx="114" cy="312" r="34" fill="var(--i)"/><circle cx="300" cy="300" r="44" fill="var(--b)"/><g fill="var(--d)"><circle cx="96" cy="102" r="12"/><path d="M74 134c2-14 10-18 22-18s20 4 22 18z"/><circle cx="300" cy="288" r="13"/><path d="M276 324c2-15 11-20 24-20s22 5 24 20z"/></g>',
    quiz: '<rect x="54" y="66" width="220" height="150" rx="30" fill="var(--a)"/><path d="M96 208v46l52-46z" fill="var(--a)"/><path d="M142 122c2-18 14-26 28-26 16 0 28 10 28 24 0 20-26 20-26 40" fill="none" stroke="var(--d)" stroke-width="14" stroke-linecap="round"/><circle cx="172" cy="184" r="9" fill="var(--d)"/><rect x="190" y="196" width="156" height="146" rx="30" fill="var(--b)"/><path d="M228 270l28 28 52-58" fill="none" stroke="var(--d)" stroke-width="18" stroke-linecap="round" stroke-linejoin="round"/><path d="M320 66l9 25 25 9-25 9-9 25-9-25-25-9 25-9z" fill="var(--i)"/><path d="M110 288l7 19 19 7-19 7-7 19-7-19-19-7 19-7z" fill="var(--i)"/>',
    vote: '<path d="M70 210h260v134a16 16 0 0 1-16 16H86a16 16 0 0 1-16-16z" fill="var(--a)"/><path d="M200 210h130v134a16 16 0 0 1-16 16H200z" ' + S + '/><path d="M52 184h296v36H52z" fill="var(--i)"/><rect x="128" y="194" width="144" height="14" rx="7" fill="var(--d)"/><g transform="rotate(-8 200 120)"><path d="M136 46h128v152H136z" fill="var(--b)"/><path d="M168 114l24 24 44-50" fill="none" stroke="var(--d)" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/></g><path d="M52 200h296v20H52z" fill="var(--i)"/>',
    question: '<path d="M58 88a30 30 0 0 1 30-30h180a30 30 0 0 1 30 30v104a30 30 0 0 1-30 30H168l-62 52v-52H88a30 30 0 0 1-30-30z" fill="var(--a)"/><g fill="var(--d)"><rect x="98" y="104" width="160" height="14" rx="7"/><rect x="98" y="134" width="120" height="14" rx="7"/><rect x="98" y="164" width="76" height="14" rx="7"/></g><path d="M196 246h102a22 22 0 0 0 22-22v-44h4a26 26 0 0 1 26 26v84a26 26 0 0 1-26 26h-6v42l-50-42h-72a26 26 0 0 1-26-26v-18z" fill="var(--b)"/><g fill="var(--i)"><circle cx="226" cy="282" r="9"/><circle cx="258" cy="282" r="9"/><circle cx="290" cy="282" r="9"/></g>',
    pitch: '<path d="M200 34c58 46 74 116 54 202H146c-20-86-4-156 54-202z" fill="var(--i)"/><path d="M200 34c58 46 74 116 54 202h-54z" ' + S + '/><path d="M200 34c20 16 35 35 45 57h-90c10-22 25-41 45-57z" fill="var(--a)"/><circle cx="200" cy="144" r="28" fill="var(--d)"/><circle cx="200" cy="144" r="17" fill="var(--b)"/><path d="M144 176l-52 62v52l58-36zM256 176l52 62v52l-58-36z" fill="var(--a)"/><path d="M152 240h96l-10 26h-76z" fill="var(--b)"/><path d="M168 274h64c0 44-14 74-32 98-18-24-32-54-32-98z" fill="var(--a)" class="lt-flame"/><path d="M184 274h32c0 24-6 42-16 56-10-14-16-32-16-56z" fill="var(--i)" class="lt-flame"/>',
    judging: '<rect x="82" y="74" width="210" height="280" rx="24" fill="var(--i)"/><path d="M187 74h81a24 24 0 0 1 24 24v232a24 24 0 0 1-24 24h-81z" ' + S + '/><rect x="140" y="50" width="94" height="46" rx="16" fill="var(--a)"/><g fill="var(--d)" opacity=".85"><rect x="150" y="142" width="104" height="13" rx="6"/><rect x="150" y="204" width="104" height="13" rx="6"/><rect x="150" y="266" width="70" height="13" rx="6"/></g><g fill="none" stroke="var(--d)" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"><path d="M108 148l10 11 18-22M108 210l10 11 18-22"/></g><path d="M288 210l21 46 50 6-37 34 10 50-44-25-44 25 10-50-37-34 50-6z" fill="var(--b)"/>',
    awards: '<path d="M112 92H60c0 62 24 94 74 98M288 92h52c0 62-24 94-74 98" fill="none" stroke="var(--b)" stroke-width="18"/><path d="M106 56h188c0 116-26 190-94 190S106 172 106 56z" fill="var(--a)"/><path d="M200 56h94c0 116-26 190-94 190z" ' + S + '/><path d="M184 240h32v56h-32z" fill="var(--a)"/><path d="M148 292h104l12 28H136z" fill="var(--b)"/><rect x="112" y="320" width="176" height="36" rx="8" fill="var(--i)"/><path d="M200 92l14 31 34 4-25 23 7 33-30-17-30 17 7-33-25-23 34-4z" fill="var(--i)"/>',
    music: '<path d="M150 92l176-40v204a44 34 0 1 1-28-32V120l-120 27v148a44 34 0 1 1-28-32z" fill="var(--a)"/><path d="M150 92l176-40v44L150 136z" fill="var(--b)"/><g fill="none" stroke="var(--i)" stroke-width="12" stroke-linecap="round"><path d="M58 126v48M86 104v92M58 220v10"/><path d="M356 292v44M334 318v18"/></g>',
    photo: '<path d="M138 116l20-40h84l20 40z" fill="var(--i)"/><rect x="50" y="110" width="300" height="212" rx="32" fill="var(--a)"/><path d="M200 110h118a32 32 0 0 1 32 32v148a32 32 0 0 1-32 32H200z" ' + S + '/><circle cx="200" cy="218" r="78" fill="var(--i)"/><circle cx="200" cy="218" r="56" fill="var(--d)"/><circle cx="200" cy="218" r="36" fill="var(--b)"/><circle cx="186" cy="204" r="10" fill="var(--i)"/><rect x="286" y="134" width="38" height="24" rx="8" fill="var(--b)"/>',
    travel: '<path d="M200 44c66 0 112 46 112 108 0 78-78 150-112 206-34-56-112-128-112-206C88 90 134 44 200 44z" fill="var(--a)"/><path d="M200 44c66 0 112 46 112 108 0 78-78 150-112 206z" ' + S + '/><circle cx="200" cy="152" r="50" fill="var(--i)"/><path d="M176 152l18 18 32-36" fill="none" stroke="var(--d)" stroke-width="13" stroke-linecap="round" stroke-linejoin="round"/><path d="M118 322c-34 6-56 16-56 28 0 20 62 30 138 30s138-10 138-30c0-12-22-22-56-28" fill="none" stroke="var(--b)" stroke-width="13" stroke-linecap="round"/>',
    closing: '<path d="M96 54v306" stroke="var(--i)" stroke-width="18" stroke-linecap="round"/><path d="M104 68c60-34 108 30 206-8v150c-98 38-146-26-206 8z" fill="var(--a)"/><g fill="var(--d)" opacity=".85"><path d="M104 68c18-10 35-12 52-10v50c-17-2-34 0-52 10zM208 72c17 5 34 7 52 4v50c-18 3-35 1-52-4z"/><path d="M156 108c17 2 34 9 52 14v50c-18-5-35-12-52-14zM260 126c16-2 32-8 50-16v50c-18 8-34 14-50 16z"/><path d="M104 168c18-10 35-12 52-10v50c-17-2-34 0-52 10zM208 172c17 5 34 7 52 4v48c-18 1-35-3-52-6z"/></g><path d="M60 360h112" stroke="var(--b)" stroke-width="18" stroke-linecap="round"/><path d="M314 254l8 22 22 8-22 8-8 22-8-22-22-8 22-8z" fill="var(--b)"/>',
    star: '<path d="M200 48l44 98 106 12-79 72 22 106-93-54-93 54 22-106-79-72 106-12z" fill="var(--a)"/><path d="M200 48l44 98 106 12-79 72 22 106-93-54z" ' + S + '/><path d="M322 44l10 28 28 10-28 10-10 28-10-28-28-10 28-10z" fill="var(--b)"/><path d="M72 290l8 22 22 8-22 8-8 22-8-22-22-8 22-8z" fill="var(--i)"/>'
  };
  // The same subjects as single-stroke marks, for lists and the icons-only style.
  const MARK = {
    arrival: 'M7 8h10a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1zM9 3l3 5 3-5M12 15a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM9 18h6',
    welcome: 'M5 21V11a7 7 0 0 1 14 0v10M3 21h18M12 4v17M9.5 13h.01', keynote: 'M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7',
    panel: 'M4 4h9v6H8l-2 2v-2H4zM15 7h5v5h-1v2l-2-2h-2zM7 21v-2a2 2 0 0 1 4 0v2M14 21v-2a2 2 0 0 1 4 0v2', workshop: 'M14.5 6.5a4 4 0 0 0-5 5L3.5 17.5l3 3 6-6a4 4 0 0 0 5-5l-2.5 2.5-3-3z',
    coffee: 'M4 9h13v5a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5zM17 10h1.5a2.5 2.5 0 0 1 0 5H17M8 3v2.5M12 3v2.5', lunch: 'M5 3v6a2.5 2.5 0 0 0 5 0V3M7.500 3v18M17 21v-8M17 13c-2 0-3-1.500-3-4.500S15.500 3 17 3z',
    networking: 'M12 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM5 21a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5zM19 21a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5zM10.500 8.500L6.200 16.300M13.500 8.500l4.300 7.800M7.500 18.500h9', quiz: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.500 9.500a2.500 2.500 0 1 1 3.500 2.300c-.6.300-1 .8-1 1.500M12 16.500h.01',
    vote: 'M4 12v8h16v-8M2.500 12h19M8 12V4h8v8M10 8l1.500 1.500L14.500 6.500', question: 'M4 5h16v11h-8l-4 4v-4H4zM8 9h8M8 12h5', pitch: 'M12 2.500c3.500 2.800 4.500 7 3.300 12.500H8.700C7.500 9.500 8.500 5.300 12 2.500zM12 10.500a1.500 1.500 0 1 0 0-3 1.500 1.500 0 0 0 0 3zM8.300 12L5 16v3l4-2M15.700 12L19 16v3l-4-2M12 18v3.500',
    judging: 'M6 5h12v16H6zM9 3h6v4H9zM9 12l1.500 1.500L13 11M9 17h6', awards: 'M8 4h8v5a4 4 0 0 1-8 0zM8 6H4a3 3 0 0 0 4 4M16 6h4a3 3 0 0 1-4 4M12 13v4M8 21h8M9 17h6', music: 'M9 18V6l11-2.500v12M9 18a2.500 2 0 1 1-5 0 2.500 2 0 0 1 5 0zM20 15.500a2.500 2 0 1 1-5 0 2.500 2 0 0 1 5 0z',
    photo: 'M4 7h4l1.500-3h5L16 7h4v13H4zM12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z', travel: 'M12 21c-4-4.500-7-8-7-11.500a7 7 0 0 1 14 0c0 3.500-3 7-7 11.500zM12 12a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5z', closing: 'M5 21V4c4-2 7 2 14 0v10c-7 2-10-2-14 0', star: 'M12 3l2.600 5.300 5.900.9-4.300 4.100 1 5.800L12 16.300 6.800 19l1-5.800L3.500 9.200l5.900-.9z'
  };

  // A section without a chosen graphic gets one from the words in its title.
  const GUESS = [
    [/\b(lunch|dinner|breakfast|supper|meal|buffet|food)\b/, 'lunch'], [/\b(regist\w*|check.?in|arriv\w*|badge|doors)\b/, 'arrival'],
    [/\b(coffee|tea|break|refreshments?|interval)\b/, 'coffee'], [/\b(award\w*|winners?|prizes?|podium|ceremony|trophy)\b/, 'awards'],
    [/\b(quiz|trivia)\b/, 'quiz'], [/\b(vote|voting|poll|ballot|survey)\b/, 'vote'], [/\b(q ?& ?a|questions?|ask)\b/, 'question'],
    [/\b(pitch\w*|demo\w*|final|finals|finalists?|launch|startup\w*)\b/, 'pitch'], [/\b(judg\w*|scor\w*|deliberat\w*|review)\b/, 'judging'],
    [/\b(network\w*|mingle|meet|social|drinks|mixer|reception)\b/, 'networking'], [/\b(panel|discussion|fireside|debate|round ?table)\b/, 'panel'],
    [/\b(workshop\w*|hands.on|lab|training|breakout\w*|exercise|prepar\w*|briefing|build)\b/, 'workshop'], [/\b(music|band|concert|dj|party|dance)\b/, 'music'],
    [/\b(photo\w*|picture)\b/, 'photo'], [/\b(travel|transfer|bus|coach|tour|walk)\b/, 'travel'],
    [/\b(clos\w*|wrap.?up|goodbye|farewell|next steps|thank\w*)\b/, 'closing'], [/\b(keynote|talk|speaker|speech|presentation|session|address|lecture)\b/, 'keynote'],
    [/\b(welcome|opening|open|intro\w*|kick.?off|start)\b/, 'welcome']
  ];
  const guess = title => (GUESS.find(([words]) => words.test(String(title || '').toLowerCase())) || [0, 'star'])[1];

  function section(design, item, index, scene) {
    const saved = (Array.isArray(design?.sections) ? design.sections[index] : null) || {};
    const icon = ART[saved.icon] ? saved.icon : guess(item?.title);
    let layout = ['hero', 'agenda', 'countdown', 'programme'].includes(saved.layout) ? saved.layout : '';
    if (!layout) layout = ['coffee', 'lunch', 'networking'].includes(icon) && item?.min ? 'countdown' :
      scene === 'message' || (item?.do || []).length < 2 ? 'hero' : 'agenda';
    if (layout === 'countdown' && !item?.min) layout = 'hero';
    return {icon, layout};
  }
  const TONES = '--a:var(--c1);--b:var(--c2);--i:var(--ink);--d:var(--bg1)';
  const mark = name => '<svg class="lt-mark" aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' + (MARK[name] || MARK.star) + '"/></svg>';
  function art(name, style = 'illustrated') {
    if (style === 'none') return '';
    if (style === 'icons') return '<span class="lt-art lt-art-mark">' + mark(name) + '</span>';
    return '<span class="lt-art" style="' + TONES + '"><svg aria-hidden="true" focusable="false" viewBox="0 0 400 400"><circle cx="200" cy="200" r="196" fill="var(--a)" opacity=".13"/><g class="lt-lift">' + (ART[name] || ART.star) + '</g></svg></span>';
  }

  // ── backdrops ── plain gradients and vectors, so venue laptops stay cool.
  function seeded(seed) { return () => (seed = seed * 16807 % 2147483647) / 2147483647; }
  const svg = (box, body, extra = '') => '<svg aria-hidden="true" focusable="false" viewBox="' + box + '" preserveAspectRatio="xMidYMid slice"' + extra + '>' + body + '</svg>';
  const BACKDROP = {
    plain: () => '',
    aurora: () => '<i class="lt-glow a"></i><i class="lt-glow b"></i><i class="lt-glow c"></i>',
    spotlight: () => '<i class="lt-beam"></i><i class="lt-floor"></i>',
    waves: () => svg('0 0 1600 900', Array.from({length: 9}, (_, n) => {
      const y = 470 + n * 52, h = 90 - n * 5;
      return '<path d="M-200 ' + y + 'C200 ' + (y - h) + ' 420 ' + (y + h) + ' 800 ' + y + 'S1400 ' + (y - h) + ' 1800 ' + y + 'V1000H-200z" fill="var(' + (n % 2 ? '--c2' : '--c1') + ')" opacity="' + (.035 + n * .004) + '"/>';
    }).join(''), ' class="lt-drift"'),
    grid: () => '<i class="lt-horizon"></i>' + svg('0 0 1600 900', '<g stroke="var(--c1)" stroke-width="2" opacity=".34">' +
      Array.from({length: 25}, (_, n) => '<path d="M' + (800 + (n - 12) * 34) + ' 600L' + (800 + (n - 12) * 260) + ' 900"/>').join('') +
      Array.from({length: 8}, (_, n) => '<path d="M0 ' + (600 + 300 * (n / 8) ** 2) + 'H1600"/>').join('') + '</g>'),
    rings: () => svg('0 0 1600 900', '<g fill="none" stroke="var(--c1)">' + Array.from({length: 11}, (_, n) =>
      '<circle cx="1600" cy="900" r="' + (120 + n * 92) + '" stroke-width="' + (n % 3 ? 1.5 : 4) + '" opacity="' + (.3 - n * .022).toFixed(3) + '"/>').join('') +
      '</g><g fill="none" stroke="var(--c2)">' + Array.from({length: 5}, (_, n) => '<circle cx="60" cy="0" r="' + (90 + n * 70) + '" stroke-width="1.500" opacity=".16"/>').join('') + '</g>'),
    confetti: () => {
      const next = seeded(4242), colour = ['--c1', '--c2', '--ink', '--c4'];
      return svg('0 0 1600 900', Array.from({length: 74}, (_, n) => {
        // Kept to the edges, where nothing has to be read.
        const edge = next(), x = edge < .56 ? next() * 1600 : (edge < .78 ? next() * 44 : 1556 + next() * 44), y = edge < .56 ? (edge < .28 ? next() * 30 : 874 + next() * 26) : next() * 900;
        const at = 'transform="translate(' + x.toFixed(0) + ' ' + y.toFixed(0) + ') rotate(' + (next() * 180).toFixed(0) + ')" fill="var(' + colour[n % 4] + ')" opacity="' + (.4 + next() * .5).toFixed(2) + '"';
        return n % 3 === 0 ? '<circle r="' + (6 + next() * 9).toFixed(0) + '" ' + at + '/>' : n % 3 === 1 ? '<rect x="-14" y="-5" width="28" height="10" rx="3" ' + at + '/>' : '<path d="M0-13L12 9H-12z" ' + at + '/>';
      }).join(''));
    }
  };

  function vars(design) {
    const [family, weight, tracking, scale] = FONTS[design.font] || FONTS.system;
    return {...palette(design), '--font-head': family, '--head-weight': weight, '--head-track': tracking, '--head-scale': scale,
      '--round': (RADIUS[design.corners] ?? 22) + 'px', '--logo-scale': LOGO[design.logo_size] || 1};
  }

  let applied = '';
  function apply(design, {backdrop, reduced = false} = {}) {
    design = {...FALLBACK, ...design};
    const key = JSON.stringify([design, reduced]);
    if (key === applied) return design;
    applied = key;
    const root = document.documentElement;
    for (const [name, value] of Object.entries(vars(design))) root.style.setProperty(name, value);
    root.dataset.graphics = design.graphics;
    root.dataset.motion = design.motion && !reduced ? 'on' : 'off';
    if (backdrop) { backdrop.dataset.backdrop = design.backdrop; backdrop.innerHTML = (BACKDROP[design.backdrop] || BACKDROP.plain)(); }
    return design;
  }

  shared.liveTheme = {apply, vars, palette, art, mark, guess, section, contrast, luminance, fallback: FALLBACK, icons: Object.keys(ART),
    backdrop: name => (BACKDROP[name] || BACKDROP.plain)()};
})();
