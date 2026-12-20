const title = document.querySelector('#screen-title');
const body = document.querySelector('#screen-body');
const status = document.querySelector('#status');
const footer = document.querySelector('#screen-footer');
const announcement = document.querySelector('#cursor-announcement');
// Ragged QWERTY rows; the cursor clamps to each row's length.
const pickerRows = [
  [...'QWERTYUIOP'],
  [...'ASDFGHJKL'],
  [...'ZXCVBNM'],
  [' ', '-', "'", 'Del', 'Done'],
];
// Forms joins the detail tabs only when the species has real varieties.
function tabsFor(species) {
  const tabs = ['Overview', 'Stats', 'Evolution'];
  if (species.forms.length > 1) tabs.push('Forms');
  return tabs;
}
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
const keyboard = new Map([
  ['ArrowUp', 'up'], ['ArrowDown', 'down'], ['ArrowLeft', 'left'], ['ArrowRight', 'right'],
  ['Enter', 'a'], ['Escape', 'b'],
]);

const screens = [{ kind: 'start' }];
const current = () => screens.at(-1);
const picker = (kind) => ({ kind, text: '', row: 1, col: 0 }); // Start on A.
let pending = false;
let message = '';

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function choice(tag, label, selected) {
  const item = element(tag, label, 'choice');
  if (selected) item.dataset.selected = 'true';
  return item;
}

function spriteImg(speciesId, className) {
  const img = element('img', undefined, className);
  // Reduced motion swaps the animated GIF for its still first frame.
  img.src = reducedMotion.matches
    ? `/api/v1/sprite/${speciesId}.png`
    : `/api/v1/sprite/${speciesId}.gif`;
  img.alt = '';
  return img;
}

function typeChip(type) {
  const name = type.toLowerCase();
  const chip = element('span', undefined, 'type-chip');
  chip.dataset.type = name;
  // Masked span, not an <img>: the glyph inherits the chip ink.
  const icon = element('span', undefined, 'type-icon');
  icon.style.setProperty('--icon-url', `url(/static/icons/types/${name}.svg)`);
  chip.append(icon, document.createTextNode(type));
  return chip;
}

function rows(items, cursor, { sprites = false } = {}) {
  const list = element('ul', undefined, 'rows');
  const start = Math.max(0, cursor - 4);
  items.slice(start, start + 5).forEach((item, i) => {
    const itemRow = choice('li', undefined, start + i === cursor);
    if (sprites && item.id !== undefined) {
      const img = spriteImg(item.id, 'result-sprite');
      // Graceful fallback: a missing sprite never breaks the row.
      img.addEventListener('error', () => img.remove(), { once: true });
      itemRow.append(img);
    }
    itemRow.append(document.createTextNode(item.name));
    list.append(itemRow);
  });
  body.append(list);
}

function render() {
  const screen = current();
  body.replaceChildren();
  footer.textContent = 'A Select  B Back';
  switch (screen.kind) {
    case 'start':
      title.textContent = 'Starting Pokédex';
      if (message && !pending) footer.textContent = 'A Retry';
      break;
    case 'name':
    case 'search': {
      title.textContent = screen.kind === 'name' ? 'Your name' : 'Search Pokémon';
      body.append(element('p', screen.text || ' ', 'picker-value'));
      const grid = element('div', undefined, 'picker');
      pickerRows.forEach((rowKeys, r) => {
        const row = element('div', undefined, 'picker-row');
        rowKeys.forEach((key, c) => {
          row.append(choice('span', key === ' ' ? '_' : key, r === screen.row && c === screen.col));
        });
        grid.append(row);
      });
      body.append(grid);
      break;
    }
    case 'favorite':
      title.textContent = 'Favorite Pokémon';
      rows(screen.items, screen.cursor);
      break;
    case 'results':
      title.textContent = 'Catalog results';
      if (screen.items.length) rows(screen.items, screen.cursor, { sprites: true });
      else body.append(element('p', 'No Pokémon found'));
      break;
    case 'menu':
      title.textContent = 'Menu';
      rows(screen.items, screen.cursor);
      break;
    case 'home': {
      title.textContent = `HI, ${screen.nickname.toUpperCase()}`;
      const hero = element('div', undefined, 'hero');
      const img = spriteImg(screen.species.id, 'portrait');
      img.alt = reducedMotion.matches
        ? `Portrait of ${screen.species.name}`
        : `Animated portrait of ${screen.species.name}`;
      img.addEventListener('error', () => {
        img.replaceWith(element('p', `No. ${String(screen.species.id).padStart(3, '0')}`, 'dex-number'));
      }, { once: true });
      hero.append(img);
      hero.append(element('p', screen.species.name.toUpperCase(), 'hero-name'));
      const chips = element('p', undefined, 'type-chips');
      screen.species.types.forEach((type) => chips.append(typeChip(type)));
      hero.append(chips);
      const strip = element('div', undefined, 'stat-strip');
      ['HP', 'Attack', 'Speed'].forEach((label) => {
        const value = screen.species.stats[label];
        const cell = element('div', undefined, 'stat-cell');
        cell.append(element('span', label.toUpperCase(), 'stat-label'));
        cell.append(element('span', String(value), 'stat-value'));
        const bar = element('span', undefined, 'stat-bar');
        const fill = element('span', undefined, 'stat-fill');
        fill.dataset.stat = label.toLowerCase();
        fill.style.inlineSize = `${Math.min(100, (value / 255) * 100)}%`;
        bar.append(fill);
        cell.append(bar);
        strip.append(cell);
      });
      hero.append(strip);
      body.append(hero);
      footer.textContent = 'A Menu';
      break;
    }
    case 'detail': {
      const { species } = screen;
      if (!species) {
        // Placeholder while the detail fetch is in flight or failed: the
        // parent screen stays on the stack underneath, cursor intact.
        title.textContent = 'Pokémon';
        body.append(
          element('p', screen.error ? 'Could not load. A Retry' : 'Loading…')
        );
        if (screen.error) footer.textContent = 'A Retry  B Back';
        break;
      }
      title.textContent = species.name;
      // Noninteractive status indicators, not an ARIA tab widget: the
      // LCD has no tabpanels and focus stays on the device controls.
      const tabs = element('div', undefined, 'tabs');
      tabsFor(species).forEach((tab, i) => {
        const item = element('span', tab, 'choice');
        if (i === screen.tab) {
          item.dataset.active = 'true';
          item.setAttribute('aria-current', 'true');
        }
        tabs.append(item);
      });
      body.append(tabs);
      if (screen.tab === 0) {
        const overview = element('div', undefined, 'overview');
        const top = element('div', undefined, 'overview-top');
        const spriteBox = element('div', undefined, 'overview-sprite');
        const img = spriteImg(species.id, 'detail-sprite');
        img.alt = reducedMotion.matches
          ? `Portrait of ${species.name}`
          : `Animated portrait of ${species.name}`;
        // The box keeps its size; only the image is swapped for a fallback.
        img.addEventListener('error', () => img.replaceWith(element('p', 'No image')), { once: true });
        spriteBox.append(img);
        const factsCol = element('div', undefined, 'overview-facts');
        factsCol.append(
          element('p', `No. ${String(species.id).padStart(3, '0')}`, 'dex-number')
        );
        const facts = element('dl', undefined, 'facts');
        facts.append(
          element('dt', 'HEIGHT'), element('dd', `${species.height_m} m`),
          element('dt', 'WEIGHT'), element('dd', `${species.weight_kg} kg`),
        );
        factsCol.append(facts);
        top.append(spriteBox, factsCol);
        const typesRow = element('p', undefined, 'overview-types');
        typesRow.append(
          element('span', species.types.length === 1 ? 'TYPE' : 'TYPES', 'types-label')
        );
        const chips = element('span', undefined, 'type-chips');
        species.types.forEach((type) => chips.append(typeChip(type)));
        typesRow.append(chips);
        overview.append(top, typesRow);
        body.append(overview);
      } else if (screen.tab === 1) {
        const stats = species.stats;
        const order = [
          ['HP', 'HP'], ['ATTACK', 'Attack'], ['DEFENSE', 'Defense'],
          ['SP.ATK', 'Sp. Atk'], ['SP.DEF', 'Sp. Def'], ['SPEED', 'Speed'],
        ];
        const statRows = element('div', undefined, 'stat-rows');
        order.forEach(([label, key]) => {
          const value = stats[key];
          const statRow = element('p', undefined, 'stat-row');
          statRow.append(
            element('span', label, 'stat-label'),
            element('span', String(value), 'stat-value'),
          );
          // Bars supplement the exact numbers: fill = clamp(value/255, 0, 1).
          const bar = element('span', undefined, 'stat-bar');
          const fill = element('span', undefined, 'stat-fill');
          fill.style.inlineSize = `${Math.min(1, Math.max(0, value / 255)) * 100}%`;
          bar.append(fill);
          statRow.append(bar);
          statRows.append(statRow);
        });
        body.append(statRows);
        body.append(element('p', 'WEAK TO', 'weak-heading'));
        const weak = species.weak_to;
        if (!weak.length) {
          body.append(element('p', 'No weaknesses'));
        } else {
          // Two columns, up to two rows; a cursor scrolls the window when
          // more than four weaknesses exist.
          const scrollable = weak.length > 4;
          const start = scrollable
            ? Math.max(0, Math.min(screen.weakCursor - 3, weak.length - 4))
            : 0;
          const list = element('ul', undefined, 'weak-list');
          weak.slice(start, start + 4).forEach((w, i) => {
            list.append(
              choice('li', `${w.type} ×${w.multiplier}`, scrollable && start + i === screen.weakCursor)
            );
          });
          body.append(list);
        }
      } else {
        // Tabs 2 (Evolution) and 3 (Forms) share the search-result row
        // look: small sprite plus name, cursor inverts the row. The API
        // family is a flattened list; arrows would falsely imply ancestry.
        const formsTab = screen.tab === 3;
        const items = formsTab ? species.forms : species.evolution;
        body.append(element('p', formsTab ? 'FORMS' : 'FAMILY', 'family-heading'));
        if (!items.length) {
          body.append(element('p', formsTab ? 'No form data' : 'No family data'));
        } else {
          const start = Math.max(0, Math.min(screen.cursor - 3, items.length - 4));
          const list = element('ul', undefined, 'rows');
          items.slice(start, start + 4).forEach((member, i) => {
            const item = choice('li', undefined, start + i === screen.cursor);
            const img = spriteImg(member.id, 'result-sprite');
            // Graceful fallback: a missing sprite never breaks the row.
            img.addEventListener('error', () => img.remove(), { once: true });
            item.append(img, document.createTextNode(member.name));
            list.append(item);
          });
          body.append(list);
        }
        footer.textContent = 'A Open  B Back';
      }
      if (screen.tab < 2) footer.textContent = 'Left/Right Tab  B Back';
      break;
    }
  }
  const feedback = pending ? 'Please wait…' : message;
  if (status.textContent !== feedback) status.textContent = feedback;
  const selected = body.querySelector('[data-selected="true"]');
  const label = selected?.textContent === '_' ? 'Space' : selected?.textContent;
  let summary;
  if (screen.kind === 'detail') {
    if (!screen.species) {
      summary = ['Pokémon', screen.error ? 'Could not load. A Retry' : 'Loading…'].join('. ');
    } else {
      // Announce the active tab and how to move between tabs; include the
      // cursor position on the Stats (scrollable weaknesses), Evolution
      // and Forms tabs.
      const tabs = tabsFor(screen.species);
      summary = [
        `${title.textContent}. ${tabs[screen.tab]} tab, tab ${screen.tab + 1} of ${tabs.length}. Use Left and Right to change tabs.`,
        screen.tab !== 0 ? label : undefined,
      ].filter(Boolean).join('. ');
    }
  } else {
    summary = [title.textContent, label, screen.text].filter(Boolean).join('. ');
  }
  if (announcement.textContent !== summary) announcement.textContent = summary;
}

async function api(path, options) {
  const response = await fetch(`/api/v1/${path}`, {
    ...options, cache: 'no-store', signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) throw new Error('Local API error', { cause: response.status });
  return response.json();
}

async function run(action) {
  pending = true;
  render();
  try {
    await action();
  } catch (error) {
    if (error.cause === 422) message = 'Check your name and favorite';
    else if (error.cause) message = 'Pokédex server error';
    else message = "Can't reach Pokédex server";
  } finally {
    pending = false;
    render();
  }
}

function home(nickname, species) {
  screens.splice(0, screens.length, { kind: 'home', nickname, species });
}

function start() {
  return run(async () => {
    const { profile } = await api('profile');
    if (profile) {
      const species = await api(`pokemon/${profile.favorite_id}`);
      home(profile.nickname, species);
    } else {
      screens[0] = picker('name');
    }
  });
}

function move(currentIndex, key, columnCount, length) {
  const column = currentIndex % columnCount;
  if (key === 'left' && column > 0) return currentIndex - 1;
  if (key === 'right' && column < columnCount - 1 && currentIndex + 1 < length) return currentIndex + 1;
  if (key === 'up' && currentIndex >= columnCount) return currentIndex - columnCount;
  if (key === 'down' && currentIndex - column + columnCount < length) {
    return Math.min(currentIndex + columnCount, length - 1);
  }
  return currentIndex;
}

function pickerMove(screen, key) {
  if (key === 'up') screen.row = Math.max(0, screen.row - 1);
  if (key === 'down') screen.row = Math.min(pickerRows.length - 1, screen.row + 1);
  if (key === 'left') screen.col = Math.max(0, screen.col - 1);
  if (key === 'right') screen.col += 1;
  screen.col = Math.min(screen.col, pickerRows[screen.row].length - 1);
}

async function loadDetail(screen) {
  pending = true;
  render(); // 'Loading…' while the fetch is in flight
  try {
    screen.species = await api(`pokemon/${screen.speciesId}`);
    screen.error = false;
  } catch {
    screen.error = true;
  } finally {
    pending = false;
    render();
  }
}

function openDetail(speciesId) {
  // Push the placeholder first so a failed fetch keeps the parent screen
  // and cursor underneath, ready for A Retry or B Back.
  const screen = {
    kind: 'detail', speciesId, species: null, error: false,
    tab: 0, cursor: 0, weakCursor: 0,
  };
  screens.push(screen);
  return loadDetail(screen);
}

function handle(key) {
  if (pending) return;
  const screen = current();
  if (screen.kind === 'start' && key !== 'a') return;
  message = '';
  if (key === 'b') {
    if (screens.length > 1) screens.pop();
  } else if (screen.kind === 'start') {
    return start();
  } else if (screen.kind === 'home' && key === 'a') {
    screens.push({
      kind: 'menu',
      items: [{ name: 'Search Pokémon' }, { name: 'Card catalog' }],
      cursor: 0,
    });
  } else if (screen.kind === 'menu') {
    if (key === 'a') {
      if (screen.cursor === 0) screens.push(picker('search'));
      else message = 'Available in Phase 2';
    } else {
      screen.cursor = move(screen.cursor, key, 1, screen.items.length);
    }
  } else if (screen.kind === 'name' || screen.kind === 'search') {
    if (key !== 'a') {
      pickerMove(screen, key);
    } else {
      const key_ = pickerRows[screen.row][screen.col];
      if (key_ === 'Del') screen.text = screen.text.slice(0, -1);
      else if (key_ === 'Done') {
        if (screen.kind === 'name' && !screen.text.trim()) message = 'Pick a name';
        else return run(async () => {
          const searching = screen.kind === 'search';
          const path = searching ? `pokemon?${new URLSearchParams({ q: screen.text })}` : 'pokemon';
          const { items } = await api(path);
          screens.push({ kind: searching ? 'results' : 'favorite', items, cursor: 0 });
        });
      } else if (screen.text.length < 16) screen.text += key_;
      else message = '16 characters max';
    }
  } else if (screen.kind === 'favorite' || screen.kind === 'results') {
    const item = screen.items[screen.cursor];
    if (key === 'a' && item) {
      if (screen.kind === 'results') return openDetail(item.id);
      return run(async () => {
        const { profile } = await api('profile', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ nickname: screens[0].text, favorite_id: item.id }),
        });
        const species = await api(`pokemon/${item.id}`);
        home(profile.nickname, species);
      });
    }
    screen.cursor = move(screen.cursor, key, 1, screen.items.length);
  } else if (screen.kind === 'detail') {
    if (!screen.species) {
      // Placeholder: only A Retry (after a failure) is live; B already
      // popped above. Left/Right wait for real content.
      if (key === 'a' && screen.error) return loadDetail(screen);
    } else if (key === 'left' || key === 'right') {
      const tabs = tabsFor(screen.species);
      const next = Math.min(tabs.length - 1, Math.max(0, screen.tab + (key === 'right' ? 1 : -1)));
      if (next >= 2 && next !== screen.tab) {
        // Entering Evolution or Forms lands the cursor on the opened entry.
        const list = next === 3 ? screen.species.forms : screen.species.evolution;
        screen.cursor = Math.max(0, list.findIndex((member) => member.id === screen.species.id));
      }
      screen.tab = next;
    } else if (screen.tab === 1 && (key === 'up' || key === 'down')) {
      const weak = screen.species.weak_to;
      if (weak.length > 4) screen.weakCursor = move(screen.weakCursor, key, 1, weak.length);
    } else if (screen.tab === 2 || screen.tab === 3) {
      const list = screen.tab === 3 ? screen.species.forms : screen.species.evolution;
      if (key === 'a') {
        const member = list[screen.cursor];
        if (member && member.id !== screen.species.id) return openDetail(member.id);
      } else {
        screen.cursor = move(screen.cursor, key, 1, list.length);
      }
    }
  }
  render();
}

document.addEventListener('keydown', (event) => {
  const key = keyboard.get(event.key);
  if (!key || event.altKey || event.ctrlKey || event.metaKey) return;
  // Let a focused button handle Enter natively, without repeating on hold.
  if (key === 'a' && event.target instanceof HTMLButtonElement && !event.repeat) return;
  event.preventDefault();
  if (!(event.repeat && key === 'a')) handle(key);
});

document.querySelectorAll('[data-key]').forEach((button) => {
  button.addEventListener('click', () => handle(button.dataset.key));
});

// Swap the hero portrait when the motion preference changes mid-session.
reducedMotion.addEventListener('change', render);

start();
