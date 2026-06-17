const state = {
  data: null,
  selectedMatrix: 'main',
  selectedDay: 'all',
  selectedLeader: 'all',
  query: ''
};

const elements = {
  title: document.querySelector('#camp-title'),
  subtitle: document.querySelector('#camp-subtitle'),
  location: document.querySelector('#camp-location'),
  dates: document.querySelector('#camp-dates'),
  nextTitle: document.querySelector('#next-title'),
  nextDetail: document.querySelector('#next-detail'),
  matrixFilter: document.querySelector('#matrix-filter'),
  dayFilter: document.querySelector('#day-filter'),
  leaderFilter: document.querySelector('#leader-filter'),
  searchFilter: document.querySelector('#search-filter'),
  announcements: document.querySelector('#announcements'),
  scheduleTitle: document.querySelector('#schedule-title'),
  schedule: document.querySelector('#schedule'),
  tasks: document.querySelector('#tasks'),
  staff: document.querySelector('#staff'),
  emptyTemplate: document.querySelector('#empty-state-template')
};

const typeLabels = {
  logistika: 'Logistika',
  porada: 'Porada',
  program: 'Program',
  režim: 'Režim',
  služba: 'Služba',
  survival: 'Survival',
  zdravie: 'Zdravie'
};

async function loadData() {
  const response = await fetch('data/camp-data.json');
  if (!response.ok) {
    throw new Error('Nepodarilo sa načítať dáta tábora.');
  }
  return response.json();
}

function activeMatrix() {
  return state.data.matrices.find((matrix) => matrix.id === state.selectedMatrix) || state.data.matrices[0];
}

function leaderById(id) {
  return state.data.leaders.find((leader) => leader.id === id);
}

function leaderName(idOrName) {
  if (!idOrName) return '';
  return leaderById(idOrName)?.name || idOrName;
}

function formatDate(value) {
  if (!value) return '';
  return new Intl.DateTimeFormat('sk-SK', {
    weekday: 'long',
    day: 'numeric',
    month: 'long'
  }).format(new Date(`${value}T12:00:00`));
}

function normalize(value) {
  return String(value || '').toLocaleLowerCase('sk-SK');
}

function activityMatches(activity, day) {
  const selectedLeader = state.selectedLeader;
  const activityPeople = [activity.ownerId, ...(activity.helperIds || []), day.kitchenId].filter(Boolean);
  const leaderMatch = selectedLeader === 'all' || activityPeople.includes(selectedLeader);
  const dayMatch = state.selectedDay === 'all' || day.id === state.selectedDay;
  const searchable = [
    activity.title,
    activity.type,
    activity.place,
    activity.notes,
    activity.owner,
    ...(activity.helpers || []),
    activity.assignmentTitle,
    day.label,
    day.date,
    day.theme,
    day.kitchen
  ].join(' ');
  const queryMatch = !state.query || normalize(searchable).includes(normalize(state.query));

  return leaderMatch && dayMatch && queryMatch;
}

function taskMatches(item) {
  const leaderMatch = state.selectedLeader === 'all' || item.ownerId === state.selectedLeader;
  const searchable = [item.title, item.owner, item.status, item.horizon, item.details].join(' ');
  const queryMatch = !state.query || normalize(searchable).includes(normalize(state.query));
  return leaderMatch && queryMatch;
}

function staffRoleMatches(item) {
  const leaderMatch = state.selectedLeader === 'all' || (item.personIds || []).includes(state.selectedLeader);
  const searchable = [item.title, item.details, ...(item.people || [])].join(' ');
  const queryMatch = !state.query || normalize(searchable).includes(normalize(state.query));
  return leaderMatch && queryMatch;
}

function getFilteredDays() {
  return activeMatrix().days
    .map((day) => ({
      ...day,
      items: day.items.filter((activity) => activityMatches(activity, day))
    }))
    .filter((day) => day.items.length > 0);
}

function renderCampInfo() {
  const { camp } = state.data;
  elements.title.textContent = camp.name;
  elements.subtitle.textContent = camp.subtitle;
  elements.location.textContent = camp.location;
  elements.dates.textContent = camp.dateRange;
}

function renderFilters() {
  elements.matrixFilter.innerHTML = state.data.matrices
    .map((matrix) => `<option value="${matrix.id}">${matrix.title}</option>`)
    .join('');

  elements.leaderFilter.innerHTML = [
    '<option value="all">Všetci vedúci</option>',
    ...state.data.leaders.map((leader) => `<option value="${leader.id}">${leader.name}</option>`)
  ].join('');

  renderDayFilter();
}

function renderDayFilter() {
  elements.dayFilter.innerHTML = [
    '<option value="all">Všetky dni</option>',
    ...activeMatrix().days.map((day) => `<option value="${day.id}">${day.label} ${day.date ? `(${formatDate(day.date)})` : ''}</option>`)
  ].join('');
  elements.dayFilter.value = state.selectedDay;
}

function renderAnnouncements() {
  elements.announcements.innerHTML = state.data.announcements
    .map((announcement) => `<article><span>Info</span><p>${announcement}</p></article>`)
    .join('');
}

function renderNextActivity() {
  const firstActivity = activeMatrix().days.flatMap((day) => day.items.map((item) => ({ day, item })))[0];
  if (!firstActivity) {
    elements.nextTitle.textContent = '-';
    elements.nextDetail.textContent = 'V tejto matici nie je program.';
    return;
  }

  elements.nextTitle.textContent = firstActivity.item.title;
  elements.nextDetail.textContent = `${activeMatrix().title} | ${firstActivity.day.label}, ${firstActivity.item.time}-${firstActivity.item.end}`;
}

function renderTasks() {
  const filtered = (state.data.tasks || []).filter(taskMatches);

  if (!filtered.length) {
    elements.tasks.replaceChildren(elements.emptyTemplate.content.cloneNode(true));
    return;
  }

  elements.tasks.innerHTML = filtered.map((item) => `
    <article class="task-card">
      <div class="responsibility-topline">
        <strong>${item.title}</strong>
        <span>${item.status}</span>
      </div>
      <dl>
        <div><dt>Owner</dt><dd>${item.owner || '-'}</dd></div>
        <div><dt>Typ</dt><dd>${item.horizon || '-'}</dd></div>
      </dl>
      ${item.details ? `<p>${item.details}</p>` : ''}
    </article>
  `).join('');
}

function renderStaff() {
  const roleItems = (state.data.staffRoles || []).filter(staffRoleMatches);
  const availabilityItems = state.selectedLeader === 'all'
    ? state.data.availability || []
    : (state.data.availability || []).filter((item) => {
      const leader = state.data.leaders.find((person) => person.id === state.selectedLeader);
      return leader && normalize(leader.name) === normalize(item.name);
    });

  if (!roleItems.length && !availabilityItems.length) {
    elements.staff.replaceChildren(elements.emptyTemplate.content.cloneNode(true));
    return;
  }

  elements.staff.innerHTML = [
    ...roleItems.map((item) => `
      <article class="staff-card">
        <strong>${item.title}</strong>
        <p>${item.people.join(', ')}</p>
        ${item.details ? `<span>${item.details}</span>` : ''}
      </article>
    `),
    ...availabilityItems.map((item) => `
      <article class="staff-card availability-card">
        <strong>${item.name}</strong>
        <p>${item.range}</p>
        <span>Čiastočná účasť</span>
      </article>
    `)
  ].join('');
}

function renderSchedule() {
  const matrix = activeMatrix();
  const days = getFilteredDays();
  elements.scheduleTitle.textContent = matrix.title;

  if (!days.length) {
    elements.schedule.replaceChildren(elements.emptyTemplate.content.cloneNode(true));
    return;
  }

  elements.schedule.innerHTML = days.map((day) => `
    <article class="day-block">
      <header>
        <div>
          <span>${formatDate(day.date)}</span>
          <h3>${day.label}</h3>
        </div>
        <p>${[day.theme, `Kuchyňa: ${day.kitchen || 'nepriradené'}`].filter(Boolean).join(' | ')}</p>
      </header>
      <div class="activity-list">
        ${day.items.map((activity) => renderActivity(activity, day)).join('')}
      </div>
    </article>
  `).join('');
}

function renderActivity(activity, day) {
  const chips = [
    activity.place,
    activity.owner ? `Vedie: ${activity.owner}` : '',
    activity.helpers?.length ? `Pomoc: ${activity.helpers.join(', ')}` : ''
  ].filter(Boolean);

  return `
    <article class="activity-card type-${activity.type}">
      <time>${activity.time || '-'}<span>${activity.end || ''}</span></time>
      <div class="activity-body">
        <div class="activity-heading">
          <span>${typeLabels[activity.type] || activity.type}</span>
          <strong>${activity.title}</strong>
        </div>
        ${activity.notes ? `<p>${activity.notes}</p>` : ''}
        <div class="chips">
          ${chips.map((chip) => `<span>${chip}</span>`).join('')}
        </div>
      </div>
    </article>
  `;
}

function render() {
  renderNextActivity();
  renderSchedule();
  renderTasks();
  renderStaff();
}

function bindEvents() {
  elements.matrixFilter.addEventListener('change', (event) => {
    state.selectedMatrix = event.target.value;
    state.selectedDay = 'all';
    renderDayFilter();
    render();
  });

  elements.dayFilter.addEventListener('change', (event) => {
    state.selectedDay = event.target.value;
    render();
  });

  elements.leaderFilter.addEventListener('change', (event) => {
    state.selectedLeader = event.target.value;
    render();
  });

  elements.searchFilter.addEventListener('input', (event) => {
    state.query = event.target.value.trim();
    render();
  });
}

async function init() {
  try {
    state.data = await loadData();
    state.selectedMatrix = state.data.matrices[0]?.id || 'main';
    renderCampInfo();
    renderFilters();
    renderAnnouncements();
    render();
    bindEvents();
  } catch (error) {
    document.body.innerHTML = `<main class="shell"><section class="panel error"><h1>Chyba načítania</h1><p>${error.message}</p></section></main>`;
  }
}

init();
