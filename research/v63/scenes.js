// Original geometric campus landscapes. All coordinates live in a 660 × 188 view.
let serial = 0;
const loop = (n, fn) => Array.from({ length: n }, (_, i) => fn(i)).join('');
const tree = (x, y, h, shade = 0) => `<g transform="translate(${x} ${y}) scale(${h / 100})">
  <path d="M-28-40Q-31-62-12-92Q1-112 15-86Q32-56 27-35Q19-16-3-18Q-26-17-28-40Z" fill="${['#42a58b', '#86c898', '#478fab', '#328184'][shade]}"/>
  <path d="M-2 0V-67M-2-30l-12-16M-2-47l12-15" fill="none" stroke="#236578" stroke-width="3.3" stroke-linecap="round"/>
</g>`;
const cloud = (x, y, k = 1) =>
  `<path transform="translate(${x} ${y}) scale(${k})" fill="#fff" opacity=".92" d="M0 0q-1-8 14-9q5-10 15-7q12-32 38-15q8 4 9 17q14-3 19 7q15-2 18 7Z"/>`;
const hall = (x, y, w, h, c, r, style = 0) => `<g transform="translate(${x} ${y})">
  <path d="M0 0v-${h}h${w}V0" fill="${c}"/>
  <path d="M${w} 0v-${h}l17 4V0" fill="${r}"/>
  <path d="M-3-${h}h${w + 6}" fill="none" stroke="#fff" stroke-width="3"/>
  ${loop(Math.max(1, Math.floor((h - 7) / 13)), (j) => loop(Math.max(1, Math.floor((w - 6) / 12)), (i) => `<rect x="${6 + i * 12}" y="${6 + j * 13 - h}" width="${style ? 5 : 7}" height="8" rx=".7" fill="${r}"/>`))}
</g>`;

function skyline(id, wet) {
  return `<defs>
    <linearGradient id="sky${id}" x2="0" y2="1"><stop stop-color="${wet ? '#a4bddb' : '#9acffe'}"/><stop offset="1" stop-color="#fdf6de"/></linearGradient>
    <linearGradient id="haze${id}"><stop stop-color="#e8f2ff"/><stop offset=".28" stop-color="#e8f2ff"/><stop offset=".46" stop-color="#e8f2ff" stop-opacity=".95"/><stop offset=".68" stop-color="#e8f2ff" stop-opacity="0"/></linearGradient>
    <linearGradient id="pool${id}" x2=".25" y2="1"><stop stop-color="#88e1f2"/><stop offset="1" stop-color="#409ce9"/></linearGradient>
    <linearGradient id="grass${id}" x2="0" y2="1"><stop stop-color="#addeb4"/><stop offset="1" stop-color="#76c5a1"/></linearGradient>
  </defs>
  <rect width="660" height="188" fill="url(#sky${id})"/>
  ${wet ? '' : `<circle cx="494" cy="50" r="31" fill="#fff0ce" opacity=".3"/><circle cx="494" cy="50" r="23" fill="#ffca71"/>`}
  ${cloud(331, 47, 0.82)}${cloud(538, 33, 0.6)}${cloud(446, 68, 0.49)}
  <g fill="#a2c8e5"><path d="M180 94V56h108v23h51V62h19v9h33v-8h56v19h59V59h40v21h57V61h57v45Z"/></g>
  ${hall(383, 102, 49, 38, '#ffe2bd', '#e9ae89')}
  ${hall(539, 104, 77, 54, '#edf3f7', '#93b3cd', 1)}
  ${hall(514, 100, 31, 37, '#ffe0bb', '#df9671')}
  ${hall(607, 105, 70, 36, '#adc9e1', '#809bc0')}
  <path d="M350 101H660" stroke="#6aa9a1" stroke-width="8"/>
  ${loop(19, (i) => tree(304 + i * 20, 104, 24 + ((i * 7) % 18), i % 3))}
  <g fill="none" stroke="#50769d" stroke-width="1.55" stroke-linecap="round">
    <path d="M435 31q5 0 7 4q3-5 9-6m-18-9q4 0 6 3q2-4 7-5m9 26q4 0 6 3q3-4 7-4"/>
  </g>`;
}

function pool(id) {
  const lanes = [
    [193, 157, 435, 113],
    [252, 188, 510, 113],
    [397, 188, 579, 113],
    [548, 188, 644, 113],
  ];
  return `<path fill="#ffdcaf" d="M241 102h419v86H241Z"/>
  <path fill="#f8f2e0" d="M286 108h374v80H248Z"/>
  <path fill="url(#pool${id})" d="M292 113h368v75H275Z"/>
  ${loop(43, (i) => `<path d="M${288 + ((i * 117) % 370)} ${117 + ((i * 29) % 70)}h${5 + ((i * 17) % 25)}" stroke="#fff" stroke-opacity=".48" stroke-width="${1 + (i % 2)}" stroke-linecap="round"/>`)}
  ${lanes
    .map(
      ([x, y, x1, y1]) => `<path d="M${x} ${y}L${x1} ${y1}" stroke="#377bcb" stroke-width="5" opacity=".62"/>
    <path d="M${x} ${y - 2}L${x1} ${y1 - 1}" stroke="#fff" stroke-width="4.1"/>
    <path d="M${x} ${y - 2}L${x1} ${y1 - 1}" stroke="#fc745b" stroke-width="4.3" stroke-dasharray="11 13"/>`,
    )
    .join('')}
  <g transform="translate(520 145) rotate(-11)">
    <ellipse cx="1" cy="6" rx="28" ry="10" fill="#2577bf" opacity=".65"/>
    <ellipse cy="2" rx="21" ry="8" fill="#47b4e9" stroke="#e85848" stroke-width="9"/>
    <ellipse rx="21" ry="8" fill="none" stroke="#ff875c" stroke-width="9"/>
    <ellipse rx="21" ry="8" fill="none" stroke="white" stroke-width="9" stroke-dasharray="9 16.5" stroke-dashoffset="-3"/>
  </g>
  <path d="M610 188l50-70v70Z" fill="#fff5dd"/><path d="M620 188l40-55v55Z" fill="#efb995"/>
  <g fill="none" stroke="#336697" stroke-width="5.5" stroke-linecap="round">
    <path d="M605 176v-42c0-21 20-22 20 0v42m-49-1v-39c0-25 21-23 21-2v24M576 150h29m-29 12h29"/>
  </g>
  <g fill="none" stroke="#e4f9ff" stroke-width="1.8" stroke-linecap="round">
    <path d="M604 175v-41c0-21 20-22 20 0v42m-49-1v-39c0-25 21-23 21-2v23M577 149h25m-25 12h25"/>
  </g>
  ${loop(3, (i) => `<g transform="translate(${484 + 67 * i} 105)"><path d="M0 5L2-5H14L12 5" fill="#d8e5f8"/><path d="M-1-7H16" stroke="#2e67b5" stroke-width="5"/></g>`)}
  <path d="M627 18q-75 59-221 39" stroke="#496994" stroke-width="1.3" fill="none"/>
  ${loop(13, (i) => `<path transform="translate(${416 + i * 16} ${58 + 2.04 * i - 0.37 * i * i}) rotate(${7 - 3.6 * i})" d="M-5 0L0 11L5 0Z" fill="${['#ff805d', '#fffbef', '#386ed4'][i % 3]}"/>`)}`;
}

function park(id) {
  return `<rect x="230" y="101" width="430" height="87" fill="url(#grass${id})"/>
   <path d="M570 101Q598 108 535 122T520 145T622 188H426Q391 140 495 123T556 101" fill="#fff0ce"/>
   <path d="M247 123Q283 92 410 120T510 188H197Z" fill="#66ba9b"/>
   ${tree(445, 127, 77, 0)}${tree(393, 146, 98, 1)}${tree(607, 127, 65, 3)}${tree(652, 147, 113, 0)}
   <path d="M381 188Q350 138 426 153T498 188M605 188Q549 144 667 137V188" fill="#469688"/>
   <g stroke-width="4" stroke="#435674" stroke-linejoin="round" transform="translate(559 138)">
   <path d="M3 10V-13M48 10V-13M8 4V16m45-12v12"/>
   <path d="M0-12h54M0-6h54M4 3h53" stroke="#ee8d59" stroke-width="5"/>
   </g>
   <g fill="#ffe09a">${loop(13, (i) => `<circle cx="${411 + ((i * 73) % 248)}" cy="${159 + ((i * 23) % 28)}" r="2"/>`)}</g>`;
}

function room(wet) {
  return `<path d="M382 0V138H660" fill="none" stroke="#fff" stroke-width="8"/>
    <path d="M523 0V130M389 80H660" stroke="#fff" stroke-width="5"/>
    <path fill="#eeb892" d="M0 130H660V188H0Z"/><path fill="#ffdbac" d="M0 130H660V166H0Z"/>
    ${wet ? loop(29, (i) => `<path d="M${398 + ((i * 43) % 262)} ${(i * 71) % 108}l-4 11" stroke="#fff" stroke-width="1.8" opacity=".7"/>`) : ''}
    <g transform="translate(423 134)"><path d="M0-16h68v32H0Z" fill="#789cd6"/><path d="M-5-24h80v14H-5Z" fill="#f68664"/><path d="M3-20h67M4-10h54m-54 9h59m-59 8h60" stroke="#fff8de" stroke-width="5"/></g>
    <g transform="translate(592 133)"><path fill="#318c7f" d="M-6-15Q-44-28-44-56Q-21-55-5-21Q-34-65-10-91Q8-77 1-37Q6-70 36-82Q47-53 11-38Q25-43 44-40Q41-16 4-13Z"/><path fill="#ff9356" d="M-21-23h45l-7 34h-30Z"/><path d="M-24-23h51" stroke="#ffce86" stroke-width="7"/></g>
    <path d="M441 149Q492 134 525 149Q539 136 597 150L606 169Q550 158 530 170Q498 159 435 168Z" fill="#fffaf0" stroke="#789bc7" stroke-width="2.5"/>
    <path d="M525 149L530 168m-68-17q28-5 48 0m-54 5q34-4 56 0m34-4q13-4 35 0m-36 5q13-4 38 0" fill="none" stroke="#acbcd3" stroke-width="2"/>`;
}

export function scene(kind, wet = false) {
  const id = ++serial;
  const inside = [
    'read',
    'short_read',
    'study',
    'short_study',
    'stretch',
    'music',
    'rest',
    'review',
    'pause',
    'custom',
    'coffee',
    'chat',
  ].includes(kind);
  const draw = kind === 'swim' ? pool(id) : inside ? room(wet) : park(id);
  return `<svg class="scene" viewBox="0 0 660 188" preserveAspectRatio="xMaxYMid slice" aria-hidden="true">
      ${skyline(id, wet)}${draw}<rect width="660" height="188" fill="url(#haze${id})"/>
    </svg>`;
}
