document.addEventListener('DOMContentLoaded', () => {
    if (!window.SajagIdentity) {
        const identityScript = document.createElement('script');
        identityScript.src = 'identity.js';
        document.head.appendChild(identityScript);
    }

    if (!document.querySelector('link[href*="Inter"]')) {
        const fontLink = document.createElement('link');
        fontLink.rel = 'stylesheet';
        fontLink.href = 'https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap';
        document.head.appendChild(fontLink);
    }

    document.querySelectorAll('.authority-sidebar nav').forEach((nav) => {
        const findLink = (href) => nav.querySelector(`a[href="${href}"]`);
        const addLink = (href, label, before) => {
            if (findLink(href)) return;
            const link = document.createElement('a');
            link.href = href;
            link.textContent = label;
            if (before) nav.insertBefore(link, before);
            else nav.appendChild(link);
        };

        const incidentAlerts = findLink('incident-alerts.html');
        const incidentHistory = findLink('incident-history.html');
        const divider = nav.querySelector('.sidebar-rule');
        const profile = findLink('authority-profile.html');
        const settings = findLink('authority-settings.html');

        addLink(
            'live-map.html',
            'Live Map',
            incidentAlerts ? incidentAlerts.nextSibling : incidentHistory
        );
        addLink('resource-mapping.html', 'Resource Mapping', divider || profile || settings);
        addLink('available-resources.html', 'Available Resources', divider || profile || settings);
        addLink('camera-alert-emails.html', 'Alert Emails', profile || settings);
        addLink('lora-alerts.html', 'LoRa Offline Alert', profile || settings);
    });

    document.querySelectorAll('.authority-sidebar nav a').forEach((link) => {
        if (link.getAttribute('href') === window.location.pathname.split('/').pop()) {
            link.classList.add('active');
        }
    });
    document.querySelectorAll('.sidebar-footer, .sidebar-caption, .header-area, .header-bell, .authority-page-heading .eyebrow, .authority-page-heading p, .authority-page-heading .coverage-status').forEach((el) => {
        if (el.classList.contains('sidebar-footer') && el.querySelector('#syncTime')) return;
        el.remove();
    });

    document.title = document.title.replace(/Rakshak/g, 'Sajag');
    const textWalker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const textNodes = [];
    while (textWalker.nextNode()) textNodes.push(textWalker.currentNode);
    textNodes.forEach((node) => { node.nodeValue = node.nodeValue.replace(/Rakshak/g, 'Sajag'); });
    document.querySelectorAll('.authority-brand b').forEach((brand) => { brand.style.display = 'none'; });
    document.querySelectorAll('.authority-brand .brand-mark').forEach((mark) => {
        mark.textContent = '';
        mark.style.width = '48px';
        mark.style.height = '48px';
        mark.style.background = "transparent url('../images/sajag-logo.png') center / contain no-repeat";
        mark.style.boxShadow = 'none';
    });
    if (!document.querySelector('.rakshak-site-footer')) {
        const footer = document.createElement('footer');
        footer.className = 'rakshak-site-footer';
        footer.innerHTML = '<div class="rakshak-footer-inner"><div class="rakshak-footer-brand"><a href="landing-page.html" class="rakshak-footer-logo"><span></span></a><p>Highway hazard detection and emergency response.</p></div><div class="rakshak-footer-column"><h2>Operations</h2><a href="response-dashboard.html">Overview</a><a href="incident-alerts.html">Incident alerts</a></div><div class="rakshak-footer-column"><h2>Network</h2><a href="live-cameras.html">Live cameras</a><a href="incident-history.html">Incident history</a><a href="authority-profile.html">Authority profile</a></div><div class="rakshak-footer-column"><h2>Support</h2><a href="authority-settings.html">Settings</a><a href="landing-page.html#how">How it works</a><a href="login-page.html">Account access</a></div></div><div class="rakshak-footer-bottom"><span>© 2026 Sajag</span><span>Kathmandu, Nepal</span></div>';
        document.body.appendChild(footer);
    }

    if (!document.querySelector('#rakshak-footer-style')) {
        const style = document.createElement('style');
        style.id = 'rakshak-footer-style';
        style.textContent = '.rakshak-site-footer{margin-top:32px;padding:40px 48px 24px;background:#1d2924;border-top:1px solid rgba(255,255,255,.08);color:#efe9dd}.rakshak-footer-inner{width:min(1260px,100%);margin:0 auto;display:grid;grid-template-columns:1.6fr 1fr 1fr 1fr;gap:32px}.rakshak-footer-logo{display:inline-flex;align-items:center}.rakshak-footer-logo span{width:48px;height:48px;background:url(\'../images/sajag-logo.png\') center/contain no-repeat}.rakshak-footer-brand p{max-width:260px;margin:12px 0 0;color:#b8c2bc;font-size:12px;line-height:1.6}.rakshak-footer-column h2{margin:0 0 12px;color:#d8a85a;font-size:10px;font-weight:700;letter-spacing:.12em;text-transform:uppercase}.rakshak-footer-column a{display:block;width:max-content;margin-bottom:9px;color:#c7d0ca;font-size:12px}.rakshak-footer-column a:hover{color:#fff}.rakshak-footer-bottom{width:min(1260px,100%);margin:28px auto 0;padding-top:16px;border-top:1px solid rgba(255,255,255,.12);display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;color:#9aa69f;font-size:11px}@media(max-width:760px){.rakshak-site-footer{padding:32px 16px 22px}.rakshak-footer-inner{grid-template-columns:1fr 1fr;gap:24px}.rakshak-footer-brand{grid-column:1/-1}}@media(max-width:480px){.rakshak-footer-inner{grid-template-columns:1fr}.rakshak-footer-brand{grid-column:auto}.rakshak-footer-bottom{display:grid;gap:5px}}';
        document.head.appendChild(style);
    }

    document.querySelectorAll('[data-filter-target]').forEach((control) => {
        const target = document.querySelector(control.dataset.filterTarget);
        if (!target) return;
        const apply = () => {
            const query = control.value.toLowerCase().trim();
            target.querySelectorAll('[data-searchable]').forEach((item) => {
                item.hidden = query && !item.textContent.toLowerCase().includes(query);
            });
        };
        control.addEventListener('input', apply);
        control.addEventListener('change', apply);
    });
    document.querySelectorAll('[data-tabs]').forEach((tabs) => {
        const target = document.querySelector(tabs.dataset.tabs);
        if (!target) return;
        tabs.querySelectorAll('.filter-tab').forEach((tab) => tab.addEventListener('click', () => {
            tabs.querySelectorAll('.filter-tab').forEach((item) => item.classList.remove('active'));
            tab.classList.add('active');
            const value = tab.dataset.value;
            target.querySelectorAll('[data-status]').forEach((item) => {
                item.hidden = value !== 'all' && item.dataset.status !== value;
            });
        }));
    });
    document.querySelectorAll('[data-action]').forEach((button) => button.addEventListener('click', () => {
        const toast = document.createElement('div');
        toast.className = 'toast';
        toast.textContent = button.dataset.action + ' recorded';
        document.body.appendChild(toast);
        setTimeout(() => toast.remove(), 2200);
    }));
    document.querySelectorAll('.header-bell').forEach((button) => button.addEventListener('click', () => {
        window.location.href = 'incident-alerts.html';
    }));
    const cameraFeeds = document.querySelectorAll('.camera-feed[data-camera-id]');
    if (cameraFeeds.length > 0) {
        cameraFeeds.forEach((feed) => {
            const camId = feed.dataset.cameraId;
            const screen = feed.querySelector('.camera-screen');
            if (screen) {
                let stream = screen.querySelector('.live-camera-stream');
                if (!stream) {
                    stream = document.createElement('img');
                    stream.className = 'live-camera-stream';
                    stream.alt = `Live camera feed CAM-0${parseInt(camId, 10) + 1}`;
                    screen.prepend(stream);
                }

                let retryTimer = null;
                const loadFeed = () => {
                    if (retryTimer) clearTimeout(retryTimer);
                    if (stream.dataset.stopped === 'true') return;
                    stream.src = `/api/video_feed?camera_id=${camId}&_t=${Date.now()}`;
                };

                stream.onerror = () => {
                    // If camera was manually closed, do not reconnect
                    if (stream.dataset.stopped === 'true') return;
                    if (retryTimer) clearTimeout(retryTimer);
                    retryTimer = setTimeout(loadFeed, 1500);
                };

                stream.onload = () => {
                    screen.classList.add('has-live-stream');
                };

                loadFeed();
            }
        });

        const updateClock = () => {
            const now = new Date();
            const timeStr = now.toTimeString().split(' ')[0];
            document.querySelectorAll('.live-dot').forEach((dot) => {
                dot.textContent = `LIVE · ${timeStr}`;
            });
        };
        setInterval(updateClock, 1000);
        updateClock();

        const updateStatus = async () => {
            try {
                const res = await fetch('/api/cameras/status');
                if (res.ok) {
                    const data = await res.json();
                    const statusText = document.getElementById('cameraCoverageStatus');
                    if (statusText && data.total !== undefined) {
                        const online = data.online_count || 0;
                        const offline = data.total - online;
                        statusText.innerHTML = `<i></i> ${online} online · ${offline} offline`;
                    }
                    if (data.cameras) {
                        data.cameras.forEach((cam) => {
                            if (window.syncCameraToggle) window.syncCameraToggle(cam);
                            const badge = document.querySelector(`.camera-feed[data-camera-id="${cam.id}"] .camera-status-tag`);
                            if (badge) {
                                badge.textContent = cam.enabled === false ? 'OFF' : cam.online ? 'ACTIVE' : 'STANDBY';
                                badge.className = `camera-alert camera-status-tag ${cam.online ? 'active' : 'standby'}`;
                                if (cam.online) {
                                    badge.style.color = '#387352';
                                } else {
                                    badge.style.color = '#9b6d24';
                                }
                            }
                        });
                    }
                }
            } catch (e) {
                // Ignore transient network errors
            }
        };
        updateStatus();
        setInterval(updateStatus, 4000);
        document.addEventListener('camera-switched', updateStatus);
    } else {
        const primaryCameraScreen = document.querySelector('.camera-feed[data-status="active"] .camera-screen');
        if (primaryCameraScreen) {
            primaryCameraScreen.classList.add('has-live-stream');
            const stream = document.createElement('img');
            stream.className = 'live-camera-stream';
            stream.src = '/api/video_feed?camera_id=0';
            stream.alt = 'Live camera feed';
            primaryCameraScreen.prepend(stream);
        }
    }

    const clearActiveSession = () => {
        localStorage.removeItem('sajag.activeProfile');
        sessionStorage.removeItem('sajag.incidentAlerts.cameraDetections.v1');
    };

    document.querySelectorAll('.authority-brand').forEach((link) => {
        link.href = 'landing-page.html';
        link.addEventListener('click', clearActiveSession);
    });
    document.querySelectorAll('.header-logout, .logout-link, a[href="login-page.html"]').forEach((link) => {
        if (link.textContent.toLowerCase().includes('log out')
            || link.classList.contains('header-logout')
            || link.classList.contains('logout-link')) {
            link.href = 'landing-page.html';
            link.addEventListener('click', clearActiveSession);
        }
    });
});
