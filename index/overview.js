(() => {
    const alertList = document.querySelector('.alert-list');
    const situationStrip = document.querySelector('.situation-strip');
    if (!alertList || !situationStrip) return;

    const statusLabels = {
        unverified: 'Unverified',
        review: 'Under review',
        dispatched: 'Response dispatched',
        resolved: 'Resolved',
    };

    const normalizeStatus = value => String(value || 'unverified').toLowerCase();

    function getCitizenReports() {
        return (window.SajagIdentity?.getIncidentReports() || []).map(report => ({
            id: report.id,
            hrefId: report.id,
            source: report.source || 'Citizen report',
            sourceId: report.id,
            sourceType: 'citizen',
            title: report.type || 'Incident report',
            location: report.location || 'Location unavailable',
            description: report.description || 'No additional description was provided.',
            createdAt: report.createdAt,
            severity: report.severity || 'Medium',
            status: normalizeStatus(report.status),
        }));
    }

    async function getCameraDetections() {
        const apiBase = window.SAJAG_API_BASE_URL || window.location.origin;
        const response = await fetch(`${apiBase.replace(/\/$/, '')}/api/detections?limit=100`, {
            cache: 'no-store',
            headers: { Accept: 'application/json' },
        });
        if (!response.ok) throw new Error(`Detection API returned ${response.status}`);
        const payload = await response.json();
        const detections = Array.isArray(payload) ? payload : payload.detections || [];

        return detections.map(detection => {
            const metadata = detection.metadata || {};
            const createdAt = detection.created_at || metadata.timestamp || detection.timestamp;
            const device = detection.device_id || `CAM-0${metadata.cam_id || ''}`;
            const confidence = Number(detection.confidence);
            const confidencePercent = Number.isFinite(confidence)
                ? (confidence <= 1 ? confidence * 100 : confidence)
                : null;
            const title = String(detection.object_class || 'Disaster detected')
                .replace(/[_-]+/g, ' ')
                .replace(/\b\w/g, character => character.toUpperCase());

            return {
                id: `DET-${detection.id ?? `${device}-${createdAt || title}`}`,
                hrefId: `DET-${detection.id ?? `${device}-${createdAt || title}`}`,
                source: 'Camera',
                sourceId: device,
                sourceType: 'camera',
                title,
                location: metadata.location || metadata.location_name || 'Monitoring zone',
                description: confidencePercent === null ? device : `${device} · ${confidencePercent.toFixed(0)}%`,
                createdAt,
                severity: confidencePercent >= 85 ? 'Critical' : confidencePercent >= 65 ? 'High' : 'Medium',
                status: 'unverified',
            };
        });
    }

    function timestamp(alert) {
        const value = new Date(alert.createdAt).getTime();
        return Number.isNaN(value) ? 0 : value;
    }

    function formatTime(value) {
        const date = new Date(value);
        if (Number.isNaN(date.getTime())) return 'Time unavailable';
        return `${new Intl.DateTimeFormat('en-GB', {
            timeZone: 'Asia/Kathmandu', hour: '2-digit', minute: '2-digit',
        }).format(date)} NPT`;
    }

    function renderAlert(alert) {
        const row = document.createElement('a');
        row.href = `incident-detail.html?id=${encodeURIComponent(alert.hrefId)}`;
        row.className = `alert-row${alert.severity.toLowerCase() === 'critical' ? ' urgent' : ''}`;

        const source = document.createElement('div');
        source.className = `alert-source${alert.sourceType === 'citizen' ? ' citizen' : ''}`;
        source.appendChild(document.createElement('i'));
        const sourceName = document.createElement('span');
        sourceName.textContent = alert.source;
        const sourceId = document.createElement('small');
        sourceId.textContent = alert.sourceId || '';
        source.append(sourceName, sourceId);

        const main = document.createElement('div');
        main.className = 'alert-main';
        const title = document.createElement('strong');
        title.textContent = alert.title;
        const meta = document.createElement('span');
        meta.textContent = [alert.location, alert.sourceId].filter(Boolean).join(' · ');
        main.append(title, meta);

        const time = document.createElement('div');
        time.className = 'alert-time';
        const timeValue = document.createElement('span');
        timeValue.textContent = formatTime(alert.createdAt);
        const severity = document.createElement('b');
        severity.textContent = alert.severity;
        time.append(timeValue, severity);

        const status = document.createElement('div');
        status.className = `alert-status ${alert.status}`;
        status.textContent = statusLabels[alert.status] || 'Unverified';

        const arrow = document.createElement('span');
        arrow.className = 'row-arrow';
        arrow.textContent = '→';
        row.append(source, main, time, status, arrow);
        return row;
    }

    function updateMetrics(alerts) {
        const [activeMetric, unverifiedMetric, responseMetric, resolvedMetric] = situationStrip.children;
        const attentionCount = alerts.filter(alert => ['unverified', 'review'].includes(alert.status)).length;
        const unverifiedCount = alerts.filter(alert => alert.status === 'unverified').length;
        const cameraCount = alerts.filter(alert => alert.sourceType === 'camera' && alert.status === 'unverified').length;
        const responseCount = alerts.filter(alert => alert.status === 'dispatched').length;
        const resolvedCount = alerts.filter(alert => alert.status === 'resolved').length;
        const activeCount = alerts.length - resolvedCount;

        const updateMetric = (metric, label, value, detail) => {
            metric.querySelector('span').textContent = label;
            metric.querySelector('strong').textContent = value;
            metric.querySelector('small').textContent = detail;
        };

        updateMetric(activeMetric, 'Active incidents', activeCount, `${attentionCount} requiring attention`);
        updateMetric(unverifiedMetric, 'Unverified alerts', unverifiedCount, `${cameraCount} from cameras`);
        updateMetric(responseMetric, 'Responses in progress', responseCount, 'Status: response dispatched');
        updateMetric(resolvedMetric, 'Resolved incidents', resolvedCount, 'Based on incident status');
    }

    function updateOverviewTimestamp() {
        const eyebrow = document.querySelector('.authority-page-heading .eyebrow');
        if (!eyebrow) return;
        const now = new Date();
        eyebrow.textContent = `${new Intl.DateTimeFormat('en-GB', {
            timeZone: 'Asia/Kathmandu', weekday: 'long', day: '2-digit', month: 'long', year: 'numeric',
            hour: '2-digit', minute: '2-digit',
        }).format(now)} NPT · Live incident picture`;
    }

    const OVERVIEW_CACHE_KEY = 'sajag.overviewCameraCache';
    let lastOverviewSignature = null;
    let retryTimer = null;

    function readCachedCameraDetections() {
        try {
            const raw = localStorage.getItem(OVERVIEW_CACHE_KEY);
            if (!raw) return null;
            const parsed = JSON.parse(raw);
            return Array.isArray(parsed) ? parsed : null;
        } catch {
            return null;
        }
    }

    function writeCachedCameraDetections(detections) {
        try {
            localStorage.setItem(OVERVIEW_CACHE_KEY, JSON.stringify(detections));
        } catch {
            // Ignore storage quota errors
        }
    }

    function renderOverview(alerts) {
        alerts.sort((left, right) => timestamp(right) - timestamp(left));
        const signature = alerts.map(a => `${a.id}:${a.status}:${a.createdAt}`).join('|');
        if (signature === lastOverviewSignature) return;
        lastOverviewSignature = signature;

        updateMetrics(alerts);
        alertList.replaceChildren();

        if (alerts.length === 0) {
            const empty = document.createElement('p');
            empty.style.cssText = 'padding:18px 22px;color:var(--muted);margin:0;';
            empty.textContent = 'No incident alerts yet.';
            alertList.appendChild(empty);
            return;
        }

        alerts.slice(0, 4).forEach(alert => alertList.appendChild(renderAlert(alert)));
    }

    async function refreshOverview() {
        const citizenAlerts = getCitizenReports();
        let cameraAlerts = null;
        let apiFailed = false;

        try {
            cameraAlerts = await getCameraDetections();
            writeCachedCameraDetections(cameraAlerts);
        } catch (error) {
            apiFailed = true;
            console.warn('Unable to refresh overview camera detections:', error);
        }

        if (apiFailed) {
            const cached = readCachedCameraDetections();
            if (cached !== null) {
                renderOverview([...citizenAlerts, ...cached]);
            }
            if (!retryTimer) {
                retryTimer = window.setTimeout(() => {
                    retryTimer = null;
                    refreshOverview();
                }, 2000);
            }
            return;
        }

        renderOverview([...citizenAlerts, ...(cameraAlerts || [])]);
    }

    // Render cached data immediately on page open so there is no flash of zeros
    const initialCached = readCachedCameraDetections();
    if (initialCached !== null) {
        renderOverview([...getCitizenReports(), ...initialCached]);
    }

    updateOverviewTimestamp();
    refreshOverview();
    window.setInterval(refreshOverview, 15000);
})();