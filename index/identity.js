(() => {
    const profilesKey = 'sajag.profiles';
    const activeProfileKey = 'sajag.activeProfile';
    const incidentReportsKey = 'sajag.incidentReports';

    const readProfiles = () => {
        try {
            return JSON.parse(localStorage.getItem(profilesKey) || '{}');
        } catch {
            return {};
        }
    };

    const normalize = value => String(value || '').trim().toLowerCase();

    const initialsFor = name => name
        .trim()
        .split(/\s+/)
        .filter(Boolean)
        .slice(0, 2)
        .map(part => part[0].toUpperCase())
        .join('') || 'GU';

    const saveProfile = (profile, identifiers) => {
        const profiles = readProfiles();
        const savedProfile = { ...profile, identifiers: identifiers.map(normalize).filter(Boolean) };
        savedProfile.identifiers.forEach(identifier => { profiles[identifier] = savedProfile; });
        localStorage.setItem(profilesKey, JSON.stringify(profiles));
        return savedProfile;
    };

    const getIncidentReports = () => {
        try {
            const reports = JSON.parse(localStorage.getItem(incidentReportsKey) || '[]');
            return Array.isArray(reports) ? reports : [];
        } catch {
            return [];
        }
    };

    const saveIncidentReport = report => {
        const savedReport = { ...report, createdAt: new Date().toISOString() };
        const reports = [savedReport, ...getIncidentReports()].slice(0, 100);
        localStorage.setItem(incidentReportsKey, JSON.stringify(reports));
        return savedReport;
    };

    const renderHeaders = () => {
        let profile = null;
        try {
            profile = JSON.parse(localStorage.getItem(activeProfileKey) || 'null');
        } catch {
            profile = null;
        }

        const name = profile?.name || 'Guest';
        const title = profile?.title || (profile?.role === 'citizen' ? 'Citizen reporter' : 'Response member');
        document.querySelectorAll('.authority-user, .profile-chip').forEach(header => {
            const initials = header.querySelector('span');
            const displayName = header.querySelector('strong');
            const role = header.querySelector('small');
            if (initials) initials.textContent = initialsFor(name);
            if (displayName) displayName.textContent = name;
            if (role) role.textContent = title;
        });
    };

    const profileFromIdentifier = identifier => {
        const emailName = identifier.includes('@') ? identifier.split('@')[0] : '';
        const readableName = emailName
            .replace(/[._-]+/g, ' ')
            .replace(/\b\w/g, character => character.toUpperCase());
        return {
            name: readableName || 'Guest',
            role: 'authority',
            title: 'Response member',
            identifiers: [normalize(identifier)],
        };
    };

    const resolveProfile = identifier => readProfiles()[normalize(identifier)] || profileFromIdentifier(identifier);

    const setActiveProfile = profile => localStorage.setItem(activeProfileKey, JSON.stringify(profile));

    const login = event => {
        event.preventDefault();
        const identifier = document.getElementById('loginIdentifier').value.trim();
        const profile = resolveProfile(identifier);
        setActiveProfile(profile);
        window.location.href = profile.role === 'citizen' ? 'incident-report-page.html' : 'response-dashboard.html';
    };

    const registerCitizen = event => {
        event.preventDefault();
        const profile = saveProfile({
            name: document.getElementById('citizenName').value.trim(),
            role: 'citizen',
            title: 'Citizen reporter',
        }, [document.getElementById('citizenPhone').value]);
        setActiveProfile(profile);
        window.location.href = 'incident-report-page.html';
    };

    const registerAuthority = () => {
        saveProfile({
            name: document.getElementById('authorityName').value.trim(),
            role: 'authority',
            title: document.getElementById('designation').value.trim() || 'Response member',
        }, [
            document.getElementById('authorityEmail').value,
            document.getElementById('authorityPhone').value,
            document.getElementById('employeeId').value,
        ]);
    };

    document.querySelectorAll('.header-logout, .logout-link').forEach(link => {
        link.addEventListener('click', () => localStorage.removeItem(activeProfileKey));
    });

    const escapeHtml = value => String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');

    const ensureBrandingAndFooter = () => {
        document.querySelectorAll('.site-header .brand .brand-text').forEach(txt => {
            txt.style.display = 'none';
        });
        document.querySelectorAll('.site-header .brand .brand-mark').forEach(mark => {
            if (mark.querySelector('img')) return;
            mark.innerHTML = '';
            mark.style.background = 'transparent';
            mark.style.boxShadow = 'none';
            mark.style.width = '48px';
            mark.style.height = '48px';
            const img = document.createElement('img');
            img.src = '../images/sajag-logo.png';
            img.alt = 'Sajag logo';
            img.style.cssText = 'width:100%;height:100%;object-fit:contain;display:block;';
            mark.appendChild(img);
        });

        if (!document.body.classList.contains('authority-app') && !document.querySelector('footer')) {
            const footer = document.createElement('footer');
            footer.className = 'sj-footer';
            footer.innerHTML = '<div class="sj-footer-grid"><div class="sj-footer-about"><a href="landing-page.html" class="sj-footer-brand"><img src="../images/sajag-logo.png" alt="Sajag logo"></a><p class="sj-footer-tagline">Highway hazard detection and emergency response for Nepal.</p></div><div class="sj-footer-col"><h4>Navigation</h4><nav class="sj-footer-links" aria-label="Footer navigation"><a href="landing-page.html">Home</a><a href="incident-report-page.html">Report an incident</a><a href="my-reports-page.html">My reports</a><a href="emergency-contacts-page.html">Emergency Contacts</a><a href="login-page.html">Log in</a></nav></div><div class="sj-footer-col"><h4>Contact</h4><div class="sj-footer-contact"><a href="mailto:bipadsathi1@gmail.com">bipadsathi1@gmail.com</a><span>Kathmandu, Nepal</span></div></div></div><div class="sj-footer-bottom"><span>© 2026 Sajag. All rights reserved.</span></div>';
            document.body.appendChild(footer);
        }
    };

    window.SajagIdentity = {
        login,
        registerCitizen,
        registerAuthority,
        resolveProfile,
        setActiveProfile,
        renderHeaders,
        getIncidentReports,
        saveIncidentReport,
        escapeHtml,
    };
    const onReady = () => {
        renderHeaders();
        ensureBrandingAndFooter();
    };
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', onReady, { once: true });
    } else {
        onReady();
    }
})();