const clock = document.getElementById('clock');
const dbStatus = document.getElementById('db-status');
const timeFormat = new Intl.DateTimeFormat('de-DE', { timeStyle: 'medium' });
const dayFormat = new Intl.DateTimeFormat('de-DE', { weekday: 'long' });
const dateFormat = new Intl.DateTimeFormat('de-DE', {
    day: '2-digit', month: '2-digit', year: 'numeric'
});

function updateClocks() {
    const now = new Date();
    clock.textContent = document.getElementById('startpage-clock').textContent = timeFormat.format(now);
    document.getElementById('startpage-day').textContent = dayFormat.format(now);
    document.getElementById('startpage-date').textContent = dateFormat.format(now);
}

const swiper = new Swiper('.swiper', {
    direction: 'horizontal',
    loop: true,
    pagination: { el: '.swiper-pagination', clickable: true }
});
function updateClockVisibility() {
    clock.hidden = swiper.slides[swiper.activeIndex].classList.contains('startpage-slide');
}
swiper.on('slideChange', updateClockVisibility);
updateClockVisibility();
updateClocks();
setInterval(updateClocks, 1000);

async function fetchJSON(path) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
        const response = await fetch(path, { cache: 'no-store', signal: controller.signal });
        if (!response.ok) throw new Error('HTTP ' + response.status);
        return await response.json();
    } finally {
        clearTimeout(timeout);
    }
}

function showNotice(message) {
    if (dbStatus.textContent !== message) dbStatus.textContent = message;
    dbStatus.hidden = !message;
}

function updateSensors(states) {
    document.querySelectorAll('[data-sensor]').forEach(dot => {
        const status = String(states[dot.dataset.sensor] || '').toLowerCase();
        const color = ['online', 'offline'].includes(status) ? status : 'unknown';
        const label = color === 'unknown' ? 'Status unbekannt' : color;
        dot.className = 'sensor-status-dot sensor-' + color;
        dot.title = label;
        dot.setAttribute('aria-label', label);
    });
}

async function updateDashboard() {
    try {
        const data = await fetchJSON('/api/dashboard');
        document.querySelectorAll('[data-section]').forEach(element => {
            const { section, key, field, unit } = element.dataset;
            const entry = data[section][key];
            const value = field ? entry?.[field] : entry;
            element.textContent = value == null ? '–' : String(value) + unit;
        });
        dbStatus.dataset.updatedAt = data.database.updated_at || '';
        showNotice(data.database.message);
        updateSensors(data.database.state === 'ok' ? data.sensoren : {});
    } catch {
        const last = dbStatus.dataset.updatedAt;
        const suffix = last ? ' Letzter erfolgreicher Abruf: ' + new Date(last).toLocaleString('de-DE') + '.' : '';
        showNotice('Keine Verbindung zum Panel.' + suffix);
        updateSensors({});
    } finally {
        setTimeout(updateDashboard, 6000);
    }
}

async function updateServices() {
    let services = {};
    try {
        services = await fetchJSON('/api/services');
    } catch {
        // Unbekannter Status, wenn der Browser das Panel nicht erreichen kann.
    }
    document.querySelectorAll('[data-service]').forEach(box => {
        const service = services[box.dataset.service];
        const status = box.querySelector('.box-value');
        const icon = status.querySelector('.emoji');
        const label = status.querySelector('[data-service-state]');
        const detail = box.querySelector('.box-sub');
        if (!service) {
            icon.textContent = '🔴';
            label.textContent = 'Fehler';
            status.style.color = '';
            detail.textContent = 'Status unbekannt';
            return;
        }
        icon.textContent = service.online ? '🟢' : '🔴';
        label.textContent = service.online ? 'Online' : 'Offline';
        status.style.color = service.online ? '#4caf50' : '#f44336';
        detail.textContent = service.code == null ? 'Nicht erreichbar' : 'HTTP ' + service.code;
    });
    setTimeout(updateServices, 60000);
}

// Die erste Ansicht enthält bereits den serverseitig gelesenen Stand.
setTimeout(updateDashboard, 6000);
updateServices();

async function updateCar() {
    let car = {};
    try {
        car = await fetchJSON('/api/auto');
    } catch {
        // Keine alten Zustandsangaben bei einem Verbindungsfehler anzeigen.
    }
    document.querySelectorAll('[data-car]').forEach(node => {
        const value = car[node.dataset.car];
        node.textContent = typeof value === 'boolean' ? (value ? 'Ja' : 'Nein') : (value ?? '–');
    });
    setTimeout(updateCar, 30000);
}
updateCar();
document.addEventListener('keydown', event => {
    if (event.key === 'ArrowRight') swiper.slideNext();
    if (event.key === 'ArrowLeft') swiper.slidePrev();
});
