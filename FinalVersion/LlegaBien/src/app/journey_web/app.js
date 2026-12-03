"use strict";

const $ = id => document.getElementById(id);
const direction = {ida: "Ida al trabajo", vuelta: "Vuelta a casa"};
const transport = {
    transporte_empresa: "Transporte de la empresa", autobus: "Autobús", auto: "Auto", otro: "Otro",
};
const transportPhrase = {
    transporte_empresa: "transporte de la empresa", autobus: "autobús", auto: "auto", otro: "otro medio",
};
const incidentKind = {accidente: "Accidente", averia: "Avería", bloqueo: "Bloqueo vial", otro: "Otro incidente"};
const tripStatus = {activo: "En curso", finalizado: "Finalizado", sin_cierre: "Sin cierre"};
const reviewStatus = {pendiente: "Pendiente", en_revision: "En revisión", atendido: "Atendido"};
const surveyFeedback = {
    todo_bien: "Todo bien", espera_larga: "Espera larga", parada_insegura: "Parada insegura", no_paso: "El transporte no pasó",
};
const actionStatus = {pendiente: "Pendiente", en_curso: "En curso", evaluada: "Evaluada"};
const defaultNames = {"demo-01": "Ana Pérez", "demo-02": "Luis Torres"};
const clock = new Intl.DateTimeFormat("es-MX", {hour: "2-digit", minute: "2-digit"});
const dateTime = new Intl.DateTimeFormat("es-MX", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});
const dateOnly = new Intl.DateTimeFormat("es-MX", {day: "numeric", month: "short", year: "numeric"});
const number = new Intl.NumberFormat("es-MX", {maximumFractionDigits: 1});
const pesos = new Intl.NumberFormat("es-MX", {style: "currency", currency: "MXN"});
const state = {
    token: "", session: null, journey: null, watch: null, locationTrip: null, lastSend: null, positionPending: false,
    overview: null, selected: null, polling: false, listKey: null, detailKey: null, pointsKey: null,
    incidentKey: null, reviewDirty: false, workerBusy: false,
    planRequest: 0, groupsKey: null, actionsKey: null, actionBusy: false,
};

class ApiError extends Error {
    constructor(message, status) {
        super(message);
        this.status = status;
    }
}

function accessToken() {
    const fromLink = new URLSearchParams(location.hash.slice(1)).get("session");
    if (fromLink) {
        history.replaceState(null, "", location.pathname + location.search);
        try { sessionStorage.setItem("llegabien_session", fromLink); } catch { /* Token lives in memory for this page. */ }
        return fromLink;
    }
    try { return sessionStorage.getItem("llegabien_session") || ""; } catch { return ""; }
}

async function api(path, data, options = {}) {
    const headers = {Authorization: `Bearer ${state.token}`};
    const init = {headers, credentials: "omit", cache: "no-store", ...options};
    if (data !== undefined) {
        headers["Content-Type"] = "application/json";
        init.method = "POST";
        init.body = JSON.stringify(data);
    }
    let response;
    try {
        response = await fetch(`/api/${path}`, init);
    } catch {
        throw new ApiError("No se pudo conectar con LlegaBien. Verifica que la demostración siga abierta.", 0);
    }
    const result = await response.json();
    if (!response.ok) throw new ApiError(result.error || "No se pudo completar la solicitud.", response.status);
    return result;
}

function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
}

function feedback(id, message, error = false) {
    const target = $(id);
    target.textContent = message;
    target.dataset.error = String(error);
    target.hidden = !message;
}

function duration(minutes) {
    return Number.isFinite(minutes) ? `${number.format(minutes)} min` : "—";
}

function tripLabel(trip) {
    return `${direction[trip.direction]} · ${transport[trip.transport]}`;
}

function scopeLabel({route, stop, shift}) {
    return [route, stop, shift].filter(Boolean).join(" · ");
}

function workerName(id) {
    return state.overview?.worker_names?.[id] || defaultNames[id] || id;
}

function writeTag(id, text, tone) {
    const tag = $(id);
    tag.textContent = text;
    tag.className = tone ? `tag tag-${tone}` : "tag";
    tag.hidden = !text;
}

function locationMessage(message) {
    $("location-status").textContent = message;
}

function shouldRefreshWorker(error) {
    return [400, 409].includes(error.status);
}

function renderWorker() {
    const trip = state.journey;
    $("start-form").hidden = Boolean(trip);
    $("active-trip").hidden = !trip;
    $("demo-controls").hidden = !state.session.demo;
    const sharing = state.locationTrip !== null;
    $("gps-on").hidden = sharing;
    $("gps-off").hidden = !sharing;
    $("demo-position").disabled = sharing;
    if (trip) {
        const scope = scopeLabel(trip);
        $("trip-description").textContent = [tripLabel(trip), scope, `Inicio ${clock.format(new Date(trip.started_at))}`]
            .filter(Boolean).join(" · ");
    }
}

function setWorkerTrip(trip) {
    if (state.journey?.id !== trip?.id) {
        if (state.locationTrip !== null) stopLocalWatch();
        if ($("arrival-dialog").open) $("arrival-dialog").close();
        $("incident-form").reset();
        locationMessage("Ubicación sin compartir.");
    }
    state.journey = trip;
    renderWorker();
}

function stopLocalWatch() {
    if (state.watch !== null) navigator.geolocation.clearWatch(state.watch);
    state.watch = null;
    state.locationTrip = null;
    state.lastSend = null;
    renderWorker();
}

async function pauseLocation(keepalive = false) {
    const tripId = state.locationTrip;
    if (tripId === null) return;
    stopLocalWatch();
    locationMessage("Dejaste de compartir. Recursos Humanos conserva el último punto recibido durante el periodo de la demostración.");
    await api("location", {enabled: false, journey_id: tripId}, {keepalive});
}

async function sendLocation(geo, tripId) {
    if (state.locationTrip !== tripId || state.positionPending) return;
    const {latitude, longitude, accuracy} = geo.coords;
    const now = Date.now();
    const elapsed = now - (state.lastSend?.time ?? 0);
    const moved = state.lastSend && Math.hypot(latitude - state.lastSend.lat, longitude - state.lastSend.lon) >= 0.0001;
    if (elapsed < 12_000 || (!moved && elapsed < 55_000)) return;

    state.positionPending = true;
    try {
        const result = await api("position", {journey_id: tripId, lat: latitude, lon: longitude, accuracy});
        if (state.locationTrip !== tripId) return;
        state.lastSend = {time: now, lat: latitude, lon: longitude};
        setWorkerTrip(result.journey);
        locationMessage(`Último punto compartido a las ${clock.format(now)} · Mantén esta página abierta para actualizarlo.`);
    } catch (error) {
        if (state.locationTrip !== tripId) return;
        if (shouldRefreshWorker(error)) {
            stopLocalWatch();
            refreshWorker().catch(() => {});
        }
        locationMessage(error.message);
    } finally {
        state.positionPending = false;
    }
}

async function enableLocation() {
    if (!window.isSecureContext || !navigator.geolocation) {
        locationMessage("Este navegador requiere una conexión segura para compartir ubicación. Puedes enviar avisos y reportes.");
        return;
    }
    const tripId = state.journey.id;
    await api("location", {enabled: true, journey_id: tripId});
    if (state.journey?.id !== tripId) return;
    state.locationTrip = tripId;
    renderWorker();
    locationMessage("Esperando permiso y señal de ubicación…");
    state.watch = navigator.geolocation.watchPosition(
        geo => sendLocation(geo, tripId),
        error => {
            if (state.locationTrip !== tripId) return;
            if (error.code === 1) {
                pauseLocation().catch(() => {});
                locationMessage("El navegador denegó el permiso. Puedes habilitarlo en sus ajustes o seguir sin compartir ubicación.");
            } else {
                locationMessage("Señal de ubicación no disponible. Mantén la página abierta o deja de compartir.");
            }
        },
        {enableHighAccuracy: false, maximumAge: 10_000, timeout: 20_000},
    );
}

async function refreshWorker() {
    const {journey} = await api("current");
    setWorkerTrip(journey);
}

async function workerAction(button, action, feedbackId = "worker-feedback") {
    if (button.disabled || state.workerBusy) return;
    state.workerBusy = true;
    button.disabled = true;
    feedback(feedbackId, "");
    try {
        await action();
    } catch (error) {
        if (shouldRefreshWorker(error)) await refreshWorker().catch(() => {});
        const target = feedbackId === "arrival-error" && !$("arrival-dialog").open ? "worker-feedback" : feedbackId;
        feedback(target, error.message, true);
    } finally {
        state.workerBusy = false;
        button.disabled = false;
        renderWorker();
    }
}

function arrivalEvents() {
    const dialog = $("arrival-dialog");
    const wait = $("wait-minutes");
    $("finish-trip").addEventListener("click", () => {
        if (state.workerBusy || !state.journey) return;
        $("arrival-form").reset();
        feedback("arrival-error", "");
        dialog.showModal();
    });
    dialog.addEventListener("cancel", event => { if (state.workerBusy) event.preventDefault(); });
    $("arrival-form").addEventListener("submit", event => event.preventDefault());
    $("cancel-arrival").addEventListener("click", () => { if (!state.workerBusy) dialog.close(); });
    const answerButtons = [...dialog.querySelectorAll("[data-arrival-feedback]"), $("skip-arrival")];
    for (const button of answerButtons) {
        button.addEventListener("click", () => {
            const answer = button.dataset.arrivalFeedback || null;
            if (answer && !wait.reportValidity()) return;
            const waitMinutes = answer && wait.value !== "" ? wait.valueAsNumber : null;
            workerAction(button, async () => {
                await api("finish", {journey_id: state.journey.id, feedback: answer, wait_minutes: waitMinutes});
                setWorkerTrip(null);
                $("start-form").querySelector("input:checked").focus();
                const message = answer ? "Recursos Humanos recibió tu aviso de llegada y tu respuesta."
                    : "Recursos Humanos recibió tu aviso de llegada.";
                feedback("worker-feedback", message);
            }, "arrival-error");
        });
    }
}

function workerEvents() {
    $("start-form").addEventListener("submit", event => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        workerAction(event.submitter || event.currentTarget.querySelector("button"), async () => {
            const {journey} = await api("start", Object.fromEntries(form));
            setWorkerTrip(journey);
            $("gps-on").focus();
            feedback("worker-feedback", "Avisaste a Recursos Humanos que subiste a tu transporte.");
        });
    });
    $("incident-form").addEventListener("submit", event => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        workerAction(event.submitter || event.currentTarget.querySelector("button"), async () => {
            const {journey} = await api("incident", {...Object.fromEntries(form), journey_id: state.journey.id});
            setWorkerTrip(journey);
            $("incident-form").reset();
            feedback("worker-feedback", "Incidente reportado en el panel de Recursos Humanos.");
        });
    });
    arrivalEvents();
    $("gps-on").addEventListener("click", event => workerAction(event.currentTarget, enableLocation));
    $("gps-off").addEventListener("click", event => workerAction(event.currentTarget, () => pauseLocation()));
    $("demo-position").addEventListener("click", event => workerAction(event.currentTarget, async () => {
        const trip = state.journey;
        const offset = trip.points.filter(point => point.simulated).length;
        const step = (trip.direction === "ida" ? 1 : -1) * offset;
        const lat = 21.1214 + 0.0011 * step;
        const lon = -101.6585 - 0.0018 * step;
        const {journey} = await api("position", {journey_id: trip.id, lat, lon, accuracy: 25, simulated: true});
        setWorkerTrip(journey);
        feedback("worker-feedback", "Punto simulado enviado. El panel lo marca como demostración.");
    }));
    window.addEventListener("pagehide", () => pauseLocation(true).catch(() => {}));
    document.addEventListener("visibilitychange", () => {
        if (!document.hidden && !state.workerBusy && !state.positionPending) refreshWorker().catch(() => {});
    });
}

function tripButton(trip) {
    const button = element("button", undefined, "trip-button");
    const title = element("span", undefined, "between");
    const incidents = trip.incidents.length;
    button.type = "button";
    button.dataset.trip = trip.id;
    button.setAttribute("aria-pressed", String(state.selected === trip.id));
    title.append(element("strong", workerName(trip.worker)));
    if (incidents) {
        const label = incidents === 1 ? "1 reporte" : `${incidents} reportes`;
        title.append(element("span", label, `tag tag-${trip.review_status || "incident"}`));
    }
    const status = trip.status === "activo" ? "" : `${tripStatus[trip.status]} · `;
    button.append(title, element("span", tripLabel(trip), "subtle"),
        element("span", `${status}${dateTime.format(new Date(trip.started_at))}`, "subtle"));
    button.addEventListener("click", () => {
        state.selected = trip.id;
        paintSelection();
    });
    return button;
}

function paintTripLists(active, recent) {
    const lists = [["active-list", active, "Por ahora no hay traslados activos."],
        ["recent-list", recent, "Aún no hay traslados recientes."]];
    const signature = JSON.stringify(lists.map(([, trips]) => trips.map(trip => [
        trip.id, trip.status, trip.incidents.length, trip.review_status,
    ])));
    if (state.listKey === signature) return;
    state.listKey = signature;
    const focused = document.activeElement?.dataset.trip;
    for (const [id, trips, empty] of lists) {
        const nodes = trips.length ? trips.map(tripButton) : [element("p", empty, "subtle")];
        $(id).replaceChildren(...nodes);
    }
    if (focused) {
        const rendered = Array.from(document.querySelectorAll(".trip-button"));
        rendered.find(item => item.dataset.trip === focused)?.focus();
    }
}

function drawRoute(points) {
    const canvas = $("route-plot");
    const context = canvas.getContext("2d");
    if (!context) return;
    const {width, height} = canvas;
    const scaleLon = Math.cos(points.at(-1).lat * Math.PI / 180);
    const coords = points.map(point => ({x: point.lon * scaleLon, y: point.lat, simulated: point.simulated}));
    const minX = Math.min(...coords.map(point => point.x));
    const maxX = Math.max(...coords.map(point => point.x));
    const minY = Math.min(...coords.map(point => point.y));
    const maxY = Math.max(...coords.map(point => point.y));
    const size = Math.max((maxX - minX) / (width - 56), (maxY - minY) / (height - 56), 0.0000001);
    const plot = coords.map(point => ({
        x: width / 2 + (point.x - (minX + maxX) / 2) / size,
        y: height / 2 - (point.y - (minY + maxY) / 2) / size,
        simulated: point.simulated,
    }));

    context.clearRect(0, 0, width, height);
    context.strokeStyle = "#d9e8e5";
    context.lineWidth = 1;
    context.beginPath();
    for (let x = 24; x < width; x += 28) {
        context.moveTo(x, 0);
        context.lineTo(x, height);
    }
    for (let y = 24; y < height; y += 28) {
        context.moveTo(0, y);
        context.lineTo(width, y);
    }
    context.stroke();

    plot.forEach((point, index) => {
        const previous = plot[index - 1];
        if (!previous || previous.simulated !== point.simulated) return;
        context.beginPath();
        context.strokeStyle = point.simulated ? "#5d4796" : "#006d65";
        context.setLineDash(point.simulated ? [6, 4] : []);
        context.lineWidth = 3.5;
        context.moveTo(previous.x, previous.y);
        context.lineTo(point.x, point.y);
        context.stroke();
    });
    context.setLineDash([]);
    plot.forEach((point, index) => {
        const endpoint = index === 0 || index === plot.length - 1;
        context.fillStyle = point.simulated ? "#5d4796" : "#006d65";
        context.beginPath();
        context.arc(point.x, point.y, endpoint ? 7 : 3, 0, Math.PI * 2);
        context.fill();
    });
    const last = plot.at(-1);
    context.font = "bold 14px Segoe UI, sans-serif";
    context.textAlign = last.x > width - 110 ? "right" : "left";
    context.fillText("Último punto", last.x, last.y - 12);
}

function pointDescription(point) {
    const origin = point.simulated ? "Simulado" : "Ubicación compartida";
    return `${dateTime.format(new Date(point.recorded_at))} · ${origin} · ${point.lat.toFixed(5)}, ${point.lon.toFixed(5)}`;
}

function paintRoute(trip) {
    const {points} = trip;
    const last = points.at(-1);
    $("route-plot").hidden = !last;
    $("route-points").hidden = !last;
    if (last) {
        const stale = trip.status === "activo" && Date.now() - Date.parse(last.recorded_at) > 120_000;
        const label = last.simulated ? "Último punto simulado" : "Última ubicación";
        writeTag("gps-recency", stale ? `${label} · Sin señal reciente` : label, stale ? "stale" : "active");
        $("route-description").textContent = `${pointDescription(last)}. El trazo indica los puntos recibidos en orden.`;
    } else {
        writeTag("gps-recency", "Ubicación sin datos");
        $("route-description").textContent = "Este traslado todavía no tiene puntos de ubicación disponibles.";
    }
    const signature = JSON.stringify([trip.id, points]);
    if (state.pointsKey === signature) return;
    state.pointsKey = signature;
    if (last) drawRoute(points);
    $("point-list").replaceChildren(...points.map(point => element("li", pointDescription(point), "subtle")));
}

function paintIncidents(trip) {
    const signature = JSON.stringify([trip.id, trip.incidents]);
    if (state.incidentKey === signature) return;
    state.incidentKey = signature;
    const reports = trip.incidents.map(incident => {
        const article = element("article", undefined, "incident");
        const header = element("p", undefined, "between");
        header.append(element("strong", incidentKind[incident.kind]),
            element("span", dateTime.format(new Date(incident.recorded_at)), "subtle"));
        article.append(header);
        if (incident.note) article.append(element("p", incident.note, "incident-note"));
        if (Number.isFinite(incident.lat) && Number.isFinite(incident.lon)) {
            const origin = incident.simulated ? "Último punto simulado" : "Último punto antes del reporte";
            article.append(element("p", `${origin} · ${incident.lat.toFixed(5)}, ${incident.lon.toFixed(5)}`, "subtle"));
        }
        return article;
    });
    $("incident-list").replaceChildren(...(reports.length ? reports : [element("p", "Sin reportes en este traslado.", "subtle")]));
}

function paintSelection() {
    const trip = [...state.overview.active, ...state.overview.recent].find(item => item.id === state.selected);
    $("no-selection").hidden = Boolean(trip);
    $("trip-details").hidden = !trip;
    document.querySelectorAll(".trip-button").forEach(button => {
        button.setAttribute("aria-pressed", String(button.dataset.trip === String(state.selected)));
    });
    if (!trip) return;
    if (state.detailKey !== trip.id) {
        state.detailKey = trip.id;
        state.reviewDirty = false;
        $("route-points").open = false;
    }
    $("detail-worker").textContent = workerName(trip.worker);
    $("detail-trip").textContent = `${tripLabel(trip)} · Inicio ${dateTime.format(new Date(trip.started_at))}`;
    const scope = scopeLabel(trip);
    $("detail-scope").textContent = scope;
    $("detail-scope").hidden = !scope;
    writeTag("detail-status", tripStatus[trip.status], trip.status === "activo" ? "active" : "");
    paintRoute(trip);
    paintIncidents(trip);
    writeTag("review-status", reviewStatus[trip.review_status] || "", trip.review_status);
    $("review-form").hidden = trip.incidents.length === 0;
    if (!state.reviewDirty) $("review-note").value = trip.review_note || "";
}

function paintStats(stats) {
    $("stat-active").textContent = stats.active_count;
    $("stat-open").textContent = stats.open_incident_count;
    $("stat-completed").textContent = stats.completed_count;
    $("stat-completed-label").textContent = `Finalizados en ${stats.window_days} días`;
    $("stat-duration").textContent = duration(stats.average_duration_min);
    $("stat-response").textContent = duration(stats.average_first_response_min);
    const expired = stats.expired_count ? ` · ${stats.expired_count} sin cierre` : "";
    const reports = stats.incident_count === 1 ? "1 reporte" : `${stats.incident_count} reportes`;
    $("stats-period").textContent = `Últimos ${stats.window_days} días · ${reports}${expired}`;
    const groups = [...stats.by_segment];
    const rows = groups.map(group => {
        const row = element("tr");
        for (const item of [tripLabel(group), group.trip_count, group.incident_count, duration(group.average_duration_min)]) {
            row.append(element("td", item));
        }
        return row;
    });
    if (!rows.length) {
        const row = element("tr");
        const cell = element("td", "Los indicadores se llenarán al registrar traslados.", "subtle");
        cell.colSpan = 4;
        row.append(cell);
        rows.push(row);
    }
    $("segment-rows").replaceChildren(...rows);

    groups.sort((a, b) => b.incident_count - a.incident_count || b.trip_count - a.trip_count);
    const group = groups[0];
    const segment = group ? `los viajes de ${group.direction} en ${transportPhrase[group.transport]}` : "";
    let recommendation = "Registra idas y vueltas durante el piloto para decidir dónde ajustar el transporte o los turnos.";
    if (group?.incident_count > 0) {
        const action = group.transport === "transporte_empresa"
            ? "revisa paradas y horarios con el proveedor"
            : "consulta si conviene ajustar el turno o brindar otra opción de transporte";
        recommendation = `Para ${segment}, ${action}. Compara reportes y duración del traslado la semana siguiente.`;
    } else if (group) {
        recommendation = `Usa ${segment} como referencia. Compara duración media y reportes al cambiar una ruta, parada u horario.`;
    }
    $("recommendation").textContent = recommendation;
}

function openActionEditor(group) {
    $("action-form").reset();
    feedback("action-form-error", "");
    if (group) {
        $("action-direction").value = group.direction;
        $("action-route").value = group.route;
        $("action-stop").value = group.stop || "";
        $("action-shift").value = group.shift || "";
    }
    $("action-dialog").showModal();
}

function problemCard(group) {
    const card = element("article", undefined, "action-card card-stack tight");
    const heading = element("div", undefined, "between");
    heading.append(element("h4", scopeLabel(group)),
        element("span", direction[group.direction] || "Ida y vuelta", "tag"));
    const issueLabel = group.issues === 1 ? "1 dificultad" : `${group.issues} dificultades`;
    const counts = Object.entries(group.issue_counts)
        .filter(([code, count]) => code !== "todo_bien" && count > 0 && surveyFeedback[code])
        .map(([code, count]) => `${surveyFeedback[code]} (${count})`);
    const button = element("button", "Crear acción", "secondary");
    button.type = "button";
    button.addEventListener("click", () => openActionEditor(group));
    const buttons = element("div", undefined, "button-row");
    buttons.append(button);
    card.append(heading,
        element("p", `${issueLabel} · ${group.responses} de ${group.trips} llegadas con respuesta`, "subtle"),
        element("p", counts.join(" · "), "subtle"), buttons);
    return card;
}

function formattedDate(value) {
    return dateOnly.format(new Date(value));
}

function rate(count, trips) {
    return trips ? number.format(100 * count / trips) : "—";
}

function actionComparison({before, after}, isEvaluated) {
    const comparison = element("section", undefined, "card-stack tight action-comparison");
    const scroll = element("div", undefined, "table-scroll");
    scroll.tabIndex = 0;
    scroll.setAttribute("aria-label", "Comparación antes y después");
    const table = element("table");
    table.append(element("caption", "Comparación antes y después"));
    const head = table.createTHead().insertRow();
    const metric = element("th", "Indicador");
    metric.scope = "col";
    head.append(metric);
    for (const [label, period] of [["Antes", before], ["Después", after]]) {
        const header = element("th", label);
        header.scope = "col";
        header.append(element("span", `${formattedDate(period.from_at)} al ${formattedDate(period.to_at)}`));
        head.append(header);
    }
    const rows = [
        ["Traslados registrados", period => period.trips],
        ["Llegadas confirmadas", period => period.trips ? `${period.completed} de ${period.trips}` : "—"],
        ["Encuestas respondidas", period => period.completed ? `${period.responses} de ${period.completed}` : "—"],
        ["Dificultades por cada 100 traslados", period => period.responses ? rate(period.issues, period.trips) : "—"],
        ["Incidentes por cada 100 traslados", period => rate(period.incidents, period.trips)],
        ["Espera media informada", period => period.wait_samples ? `${duration(period.average_wait_min)} (${period.wait_samples})` : "—"],
    ];
    const body = table.createTBody();
    for (const [label, value] of rows) {
        const row = body.insertRow();
        const header = element("th", label);
        header.scope = "row";
        row.append(header, element("td", value(before)), element("td", value(after)));
    }
    scroll.append(table);
    const note = !before.trips || !after.trips
        ? "Faltan traslados registrados en uno de los periodos para comparar."
        : "Consulta cuántos viajes respondieron antes de interpretar las dificultades. Entre paréntesis se muestra cuántas esperas se informaron.";
    comparison.append(scroll, element("p", note, "subtle"));
    if (!isEvaluated) {
        comparison.append(element("p", "El periodo posterior se actualiza durante los primeros 14 días. Puedes guardar la evaluación cuando tengas datos suficientes.", "subtle"));
    }
    return comparison;
}

function openEvaluation(action) {
    const dialog = $("evaluation-dialog");
    $("evaluation-form").reset();
    dialog.dataset.actionId = action.id;
    $("evaluation-action-name").textContent = action.title;
    $("evaluation-cost").value = action.cost_mxn ?? "";
    feedback("evaluation-error", "");
    dialog.showModal();
}

function actionCard(action) {
    const card = element("article", undefined, "action-card card-stack tight");
    card.dataset.actionId = action.id;
    const heading = element("div", undefined, "between");
    heading.append(element("h4", action.title),
        element("span", actionStatus[action.status], `tag tag-${action.status}`));
    const location = action.stop_after ? scopeLabel({...action, stop: ""}) : scopeLabel(action);
    const scope = `${direction[action.direction] || "Ida y vuelta"} · ${location}`;
    const date = formattedDate(`${action.due_date}T12:00:00`);
    const cost = Number.isFinite(action.cost_mxn) ? `${pesos.format(action.cost_mxn)} MXN` : "Sin costo registrado";
    card.append(heading,
        element("p", scope, "subtle"),
        element("p", `Responsable ${action.owner} · Fecha compromiso ${date} · ${cost}`, "subtle"),
        element("p", action.measure, "action-outcome"));
    if (action.stop_after) {
        card.append(element("p", `Parada anterior ${action.stop} · Nueva parada ${action.stop_after}`, "subtle"));
    }
    if (action.applied_at) card.append(element("p", `Aplicada el ${dateTime.format(new Date(action.applied_at))}`, "subtle"));
    if (action.comparison) card.append(actionComparison(action.comparison, action.status === "evaluada"));
    if (action.outcome) card.append(element("p", action.outcome, "action-outcome"));

    if (action.status !== "evaluada") {
        const pending = action.status === "pendiente";
        const button = element("button", pending ? "Registrar aplicación" : "Evaluar acción", "secondary");
        button.type = "button";
        button.addEventListener("click", () => {
            if (pending) {
                saveAction(button, "action-status", {action_id: action.id, status: "en_curso"},
                    "Aplicación registrada. Ya puedes consultar el antes y el después.");
            } else {
                openEvaluation(action);
            }
        });
        const buttons = element("div", undefined, "button-row");
        buttons.append(button);
        card.append(buttons);
    }
    return card;
}

async function refreshActionPlan() {
    const request = ++state.planRequest;
    try {
        const {window_days: days, groups, actions} = await api("actions");
        if (request !== state.planRequest) return;
        $("problem-period").textContent = `Encuestas de llegada de los últimos ${days} días.`;
        const groupsKey = JSON.stringify(groups);
        if (state.groupsKey !== groupsKey) {
            state.groupsKey = groupsKey;
            const cards = groups.filter(group => group.issues > 0).map(problemCard);
            $("problem-groups").replaceChildren(...(cards.length ? cards : [
                element("p", "Los problemas aparecerán aquí cuando se registren encuestas en viajes con ruta.", "subtle"),
            ]));
        }
        const actionsKey = JSON.stringify(actions, (key, value) => key === "to_at" ? formattedDate(value) : value);
        if (state.actionsKey !== actionsKey) {
            state.actionsKey = actionsKey;
            $("action-list").replaceChildren(...(actions.length ? actions.map(actionCard) : [
                element("p", "Aún no hay acciones registradas.", "subtle"),
            ]));
        }
    } catch {
        if (request !== state.planRequest) return;
        $("problem-period").textContent = "No se pudo actualizar el plan de acción.";
        if (state.groupsKey === null) $("problem-groups").replaceChildren();
        if (state.actionsKey === null) $("action-list").replaceChildren();
    }
}

async function saveAction(button, path, data, message, dialog = null, errorId = "action-feedback") {
    if (state.actionBusy) return;
    state.actionBusy = true;
    button.disabled = true;
    feedback(errorId, "");
    try {
        await api(path, data);
        if (dialog) dialog.close();
        await refreshActionPlan();
        feedback("action-feedback", message);
        $("action-feedback").focus({preventScroll: true});
    } catch (error) {
        feedback(errorId, error.message, true);
    } finally {
        state.actionBusy = false;
        button.disabled = false;
    }
}

function actionEvents() {
    $("new-action").addEventListener("click", () => openActionEditor());
    for (const [dialogId, cancelId] of [["action-dialog", "cancel-action"], ["evaluation-dialog", "cancel-evaluation"]]) {
        const dialog = $(dialogId);
        $(cancelId).addEventListener("click", () => { if (!state.actionBusy) dialog.close(); });
        dialog.addEventListener("cancel", event => { if (state.actionBusy) event.preventDefault(); });
    }
    $("action-form").addEventListener("submit", event => {
        event.preventDefault();
        const data = Object.fromEntries(new FormData(event.currentTarget));
        data.cost_mxn = data.cost_mxn === "" ? null : Number(data.cost_mxn);
        const button = event.submitter || event.currentTarget.querySelector("[type=submit]");
        saveAction(button, "action", data, "Acción guardada.", $("action-dialog"), "action-form-error");
    });
    $("evaluation-form").addEventListener("submit", event => {
        event.preventDefault();
        const dialog = $("evaluation-dialog");
        const cost = $("evaluation-cost");
        const data = {action_id: Number(dialog.dataset.actionId), status: "evaluada",
            outcome: $("evaluation-note").value, cost_mxn: cost.value === "" ? null : cost.valueAsNumber};
        const button = event.submitter || event.currentTarget.querySelector("[type=submit]");
        saveAction(button, "action-status", data, "Evaluación guardada.", dialog, "evaluation-error");
    });
}

function announceChanges(previous, current) {
    if (!previous) return;
    const before = [...previous.active, ...previous.recent];
    const after = [...current.active, ...current.recent];
    const oldTrips = new Map(before.map(trip => [trip.id, trip.status]));
    const oldReports = new Set(before.flatMap(trip => trip.incidents.map(item => `${trip.id}:${item.id}`)));
    const newTrips = after.filter(trip => !oldTrips.has(trip.id));
    const incidentMessages = after.flatMap(trip => trip.incidents
        .filter(item => !oldReports.has(`${trip.id}:${item.id}`))
        .map(item => `Reporte de ${incidentKind[item.kind].toLowerCase()} de ${workerName(trip.worker)}`));
    const arrivals = after.filter(trip => oldTrips.get(trip.id) === "activo" && trip.status === "finalizado");
    const messages = [
        ...incidentMessages,
        ...newTrips.map(trip => `Aviso de abordaje de ${workerName(trip.worker)}`),
        ...arrivals.map(trip => `Aviso de llegada de ${workerName(trip.worker)}`),
    ];
    if (messages.length) {
        const extra = messages.length > 3 ? ` · ${messages.length - 3} avisos más` : "";
        const message = `${messages.slice(0, 3).join(" · ")}${extra}`;
        feedback("new-alerts", message, incidentMessages.length > 0);
        $("live-alerts").textContent = message;
    }
}

async function refreshRH() {
    if (state.polling) return;
    state.polling = true;
    const plan = refreshActionPlan();
    try {
        const previous = state.overview;
        const overview = await api("overview");
        state.overview = overview;
        const trips = [...overview.active, ...overview.recent];
        if (!trips.some(trip => trip.id === state.selected)) state.selected = trips[0]?.id ?? null;
        paintTripLists(overview.active, overview.recent);
        paintSelection();
        paintStats(overview.stats);
        announceChanges(previous, overview);
        $("connection-state").textContent = `Actualizado a las ${clock.format(Date.now())}`;
    } catch (error) {
        $("connection-state").textContent = error.status === 401 ? "Sesión vencida · Vuelve a abrir el panel" : "Sin conexión · Últimos datos recibidos";
    } finally {
        await plan;
        state.polling = false;
    }
}

function rhEvents() {
    $("refresh-panel").addEventListener("click", refreshRH);
    actionEvents();
    $("review-note").addEventListener("input", () => { state.reviewDirty = true; });
    $("review-form").addEventListener("submit", async event => {
        event.preventDefault();
        const form = event.currentTarget;
        const buttons = [...form.querySelectorAll("button")];
        for (const button of buttons) button.disabled = true;
        const id = state.selected;
        const note = $("review-note").value;
        try {
            await api("review", {journey_id: id, status: event.submitter.value, note});
            if (id === state.selected && note === $("review-note").value) state.reviewDirty = false;
            feedback("rh-feedback", "Seguimiento guardado.");
            await refreshRH();
        } catch (error) {
            feedback("rh-feedback", error.message, true);
        } finally {
            for (const button of buttons) button.disabled = false;
        }
    });
    window.setInterval(refreshRH, 5_000);
    document.addEventListener("visibilitychange", () => {
        if (!document.hidden) refreshRH();
    });
}

async function main() {
    state.token = accessToken();
    try {
        state.session = await api("session");
        const demo = state.session.demo ? " · Demostración local" : "";
        if (state.session.role === "worker") {
            $("role-label").textContent = `Trabajador${demo}`;
            $("worker-greeting").textContent = `Hola, ${state.session.name}. Comparte el avance de tu ida o vuelta.`;
            workerEvents();
            await refreshWorker();
            $("worker-view").hidden = false;
        } else if (state.session.role === "rh") {
            $("role-label").textContent = `Recursos Humanos${demo}`;
            rhEvents();
            $("rh-view").hidden = false;
            await refreshRH();
        } else {
            throw new ApiError("Sesión desconocida.", 401);
        }
        $("welcome").hidden = true;
    } catch (error) {
        $("welcome-message").textContent = error.status === 401
            ? "Abre la vista del trabajador o de Recursos Humanos desde el menú Traslados de LlegaBien."
            : error.message;
    }
}

main();
