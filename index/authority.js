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
    if (!document.querySelector('footer')) {
        const footer = document.createElement('footer');
        footer.className = 'sj-footer';
        footer.innerHTML = '<div class="sj-footer-grid"><div class="sj-footer-about"><a href="response-dashboard.html" class="sj-footer-brand"><img src="../images/sajag-logo.png" alt="Sajag logo"></a><p class="sj-footer-tagline">Highway hazard detection and emergency response for Nepal.</p></div><div class="sj-footer-col"><h4>Navigation</h4><nav class="sj-footer-links" aria-label="Footer navigation"><a href="response-dashboard.html">Overview</a><a href="live-cameras.html">Live Cameras</a><a href="incident-alerts.html">Incident Alerts</a><a href="incident-history.html">Incident History</a><a href="authority-profile.html">Profile</a><a href="authority-settings.html">Settings</a></nav></div><div class="sj-footer-col"><h4>Contact</h4><div class="sj-footer-contact"><a href="mailto:bipadsathi1@gmail.com">bipadsathi1@gmail.com</a><span>Kathmandu, Nepal</span></div></div></div><div class="sj-footer-bottom"><span>© 2026 Sajag. All rights reserved.</span></div>';
        document.body.appendChild(footer);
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
