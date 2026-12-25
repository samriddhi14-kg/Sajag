const page = document.body.dataset.page || 'landing';
const app = document.querySelector('#app');
const LANGUAGE_KEY = 'sajag-language';
const USER_KEY = 'sajag-user';
const LOGO_URL = new URL('../images/sajag-logo.jpeg', import.meta.url).href;
const lang = () => localStorage.getItem(LANGUAGE_KEY) || 'en';
const esc = (value = '') => String(value).replace(/[&<>"']/g, (char) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[char]);
const richText = (value) => esc(value)
  .replace(/&lt;br&gt;/gi, '<br>')
  .replace(/&lt;em&gt;/gi, '<em>')
  .replace(/&lt;\/em&gt;/gi, '</em>');
const L = (en, ne, tag = 'span', className = '') =>
  `<${tag}${className ? ` class="${className}"` : ''} data-en="${esc(en)}" data-ne="${esc(ne)}">${richText(lang() === 'ne' ? ne : en)}</${tag}>`;
const href = (file) => `/index/${file}.html`;
const getUser = () => {
  try { return JSON.parse(localStorage.getItem(USER_KEY) || 'null'); }
  catch { return null; }
};
const user = getUser();
const initials = (name = 'Sajag user') => name.trim().split(/\s+/).slice(0, 2).map((part) => part[0] || '').join('').toUpperCase();
const logo = (compact = false) => `<a class="brand${compact ? ' brand--compact' : ''}" href="${href('index')}" aria-label="Sajag home"><img src="${LOGO_URL}" alt=""><span class="brand-name">Sajag<small>${L('Safer journeys, together', 'सुरक्षित यात्रा, सँगसँगै')}</small></span></a>`;
const footer = () => `<footer class="site-footer">${logo()}<p>${L('Together, we make every journey safer.', 'सँगै मिलेर हरेक यात्रा सुरक्षित बनाऔँ।')}</p><span>© Sajag · Nepal</span></footer>`;
const languageButton = () => `<button class="language-switch" type="button" aria-label="Change language"><span>ने</span><span class="language-divider">/</span><span>EN</span></button>`;
const publicHeader = () => `<header class="public-header">${logo()}<nav class="public-nav"><a href="${href('index')}#how">${L('How it works', 'कसरी काम गर्छ')}</a><a href="${href('index')}#coverage">${L('Coverage', 'कार्य क्षेत्र')}</a><a class="nav-login" href="${href('login')}">${L('Sign in', 'लगइन')}</a><a class="button button--primary button--small" href="${href('signup')}">${L('Join Sajag', 'सजगमा जोडिनुहोस्')}</a>${languageButton()}</nav><button class="menu-toggle" aria-label="Open menu">☰</button></header>`;
const citizenLinks = [
  ['citizen-home', '⌂', 'Home', 'गृहपृष्ठ'],
  ['report', '+', 'Report incident', 'घटना रिपोर्ट'],
  ['my-reports', '▤', 'My reports', 'मेरा रिपोर्ट'],
  ['notifications', '♧', 'Notifications', 'सूचनाहरू'],
  ['contacts', '♡', 'Emergency contacts', 'आपतकालीन सम्पर्क'],
  ['citizen-profile', '◉', 'My profile', 'मेरो प्रोफाइल']
];
const authorityLinks = [
  ['dashboard', '⌂', 'Overview', 'अवलोकन', 'OPERATIONS'],
  ['alerts', '⚑', 'Incident alerts', 'घटना अलर्ट', 'OPERATIONS'],
  ['map', '⌖', 'Live incident map', 'लाइभ घटना नक्सा', 'OPERATIONS'],
  ['cameras', '▣', 'Live cameras', 'लाइभ क्यामेरा', 'OPERATIONS'],
  ['history', '◷', 'Incident history', 'घटनाको इतिहास', 'OPERATIONS'],
  ['resource-map', '⌖', 'Resource mapping', 'स्रोत नक्साङ्कन', 'RESOURCES'],
  ['resources', '▦', 'Available resources', 'उपलब्ध स्रोत', 'RESOURCES'],
  ['authority-profile', '◉', 'Authority profile', 'अधिकारी प्रोफाइल', 'ACCOUNT'],
  ['settings', '⚙', 'Settings', 'सेटिङ', 'ACCOUNT']
];
const navLink = ([file, icon, en, ne], active) => `<a class="side-link${active === file ? ' is-active' : ''}" href="${href(file)}"><span class="side-icon">${icon}</span>${L(en, ne)}${file === 'notifications' ? '<span class="side-count">3</span>' : ''}</a>`;
const citizenShell = (content) => `<div class="citizen-shell">${publicHeader()}<main class="citizen-main">${content}</main>${footer()}</div>`;
const authorityShell = (content) => {
  const grouped = authorityLinks.reduce((groups, item) => {
    (groups[item[4]] ||= []).push(item);
    return groups;
  }, {});
  const groups = Object.entries(grouped).map(([label, items]) =>
    `<div class="side-group"><p>${L(label, ({ OPERATIONS: 'सञ्चालन', RESOURCES: 'स्रोतहरू', ACCOUNT: 'खाता' })[label], 'span', 'side-group-title')}</p>${items.map((item) => navLink(item, page)).join('')}</div>`).join('');
  return `<div class="authority-app"><header class="authority-header">${logo()}<div class="header-status"><span class="status-pulse"></span>${L('Highway operations', 'राजमार्ग सञ्चालन')}</div><div class="header-right">${languageButton()}<a class="authority-user" href="${href('authority-profile')}"><span class="avatar">${esc(initials(user?.name || 'Operations lead'))}</span><span>${esc(user?.name || 'Operations lead')}<small>${L('Duty officer', 'ड्युटी अधिकारी')}</small></span></a></div><button class="menu-toggle" aria-label="Open navigation">☰</button></header><aside class="authority-sidebar"><div class="sidebar-location"><span class="eyebrow">${L('CONTROL ROOM', 'नियन्त्रण कक्ष')}</span><strong>Bagmati Province</strong><small>27.7172° N · 85.3240° E</small></div>${groups}<div class="sidebar-help"><span>◉</span><div><strong>${L('Need support?', 'सहयोग चाहिन्छ?')}</strong><a href="tel:100">Emergency line · 100</a></div></div></aside><main class="authority-main">${content}</main><div class="authority-footer">${logo(true)}<span>${L('Prepared for safer highways across Nepal.', 'नेपालका राजमार्ग सुरक्षित बनाउन समर्पित।')}</span><span>© Sajag · Nepal</span></div></div>`;
};
const pageTitle = (eyebrow, title, description = '', action = '') => `<div class="page-heading"><div><p class="eyebrow">${eyebrow}</p><h1>${title}</h1>${description ? `<p class="page-description">${description}</p>` : ''}</div>${action}</div>`;
const button = (en, ne, cls = 'button button--primary', hrefValue = '') => hrefValue
  ? `<a class="${cls}" href="${hrefValue}">${L(en, ne)}</a>`
  : `<button class="${cls}" type="submit">${L(en, ne)}</button>`;
const state = (kind, enTitle, neTitle, enText, neText) => `<div class="state-card state-card--${kind}"><span class="state-icon">${kind === 'error' ? '!' : kind === 'loading' ? '◌' : '◌'}</span><div><strong>${L(enTitle, neTitle)}</strong><p>${L(enText, neText)}</p></div></div>`;
const apiRows = (data) => Array.isArray(data) ? data : Array.isArray(data?.items) ? data.items : Array.isArray(data?.results) ? data.results : [];

const landing = () => `<div class="public-page">${publicHeader()}<main>
  <section class="hero"><div class="hero-copy"><div class="trust-pill"><span class="status-pulse"></span>${L('A safer Nepal starts with us', 'सुरक्षित नेपाल हामीबाट सुरु हुन्छ')}</div><h1>${L('Every second matters.<br><em>Every life matters.</em>', 'हरेक सेकेन्ड महत्त्वपूर्ण।<br><em>हरेक जीवन अमूल्य।')}</h1><p>${L('When a highway turns dangerous, Sajag connects cameras, communities and responders — so help gets there sooner.', 'राजमार्गमा जोखिम देखिँदा, सजगले क्यामेरा, समुदाय र उद्धारकर्मीलाई जोड्छ — ताकि सहयोग छिटो पुग्न सकोस्।')}</p><div class="hero-actions">${button('Report an incident', 'घटना रिपोर्ट गर्नुहोस्', 'button button--primary', href('report'))}<a class="text-link" href="${href('signup')}">${L('Be part of the response', 'प्रतिक्रियाको हिस्सा बन्नुहोस्')} <span>↗</span></a></div><div class="hero-proof"><div class="proof-avatars"><span>अ</span><span>र</span><span>स</span><span>+</span></div><p><strong>${L('Stronger together', 'सँगै अझ बलियो')}</strong><br>${L('Communities looking out for one another', 'एकअर्काको ख्याल राख्ने समुदाय')}</p></div></div>
  <div class="hero-art"><div class="hero-image"><div class="hero-image-shade"></div><div class="camera-label"><span class="status-pulse"></span><span>CAM 04 · PRITHVI HIGHWAY</span><b>LIVE</b></div><div class="detected-box"><span>⚠ ${L('HAZARD DETECTED', 'जोखिम पहिचान')}</span><small>${L('Debris on carriageway', 'सडकमा अवरोध')}</small></div><div class="image-caption"><span>${L('Roads connect us.', 'सडकले हामीलाई जोड्छ।')}</span><strong>${L('Let’s keep them safe.', 'तिनलाई सुरक्षित राखौँ।')}</strong></div></div><div class="hero-sticker"><span>✳</span><strong>24/7</strong><small>${L('Always<br>watching', 'सधैँ<br>निगरानीमा')}</small></div><div class="hero-coordinate">27° 42′ 12.4″ N<br>85° 18′ 06.2″ E</div></div>
  </section>
  <section class="signal-strip"><div><span class="signal-icon">⌁</span><p><strong>${L('See it sooner', 'छिटो देख्नुहोस्')}</strong><small>${L('Smart camera detection', 'स्मार्ट क्यामेरा पहिचान')}</small></p></div><div><span class="signal-icon">♡</span><p><strong>${L('Report it together', 'सँगै रिपोर्ट गर्नुहोस्')}</strong><small>${L('Local voices, real impact', 'स्थानीय आवाज, वास्तविक प्रभाव')}</small></p></div><div><span class="signal-icon">↗</span><p><strong>${L('Respond with care', 'सावधानीपूर्वक प्रतिक्रिया')}</strong><small>${L('Help routed to the right team', 'सही टोलीमा सहयोग पठाइन्छ')}</small></p></div><div class="strip-live"><span class="status-pulse"></span>${L('Built for Nepal’s roads', 'नेपालका सडकका लागि निर्मित')}</div></section>
  <section class="section problem-section" id="why"><div class="section-intro"><p class="eyebrow">${L('THE ROAD AHEAD', 'अगाडिको बाटो')}</p><h2>${L('A safer journey<br>is a shared effort.', 'सुरक्षित यात्रा<br>हाम्रो साझा प्रयास हो।')}</h2></div><div class="problem-copy"><p>${L('Mountain roads are beautiful, but a landslide, a crash or a blocked stretch can put an entire community at risk. Information often arrives too late or doesn’t reach the right people.', 'पहाडी सडक सुन्दर छन्, तर पहिरो, दुर्घटना वा अवरुद्ध सडकले पूरै समुदायलाई जोखिममा पार्न सक्छ। सूचना ढिलो पुग्छ वा सही व्यक्तिसम्म पुग्दैन।')}</p><a class="text-link" href="#how">${L('See how Sajag helps', 'सजगले कसरी सहयोग गर्छ हेर्नुहोस्')} <span>↓</span></a></div><div class="problem-facts"><div><span>01</span><p><strong>${L('A warning can save a life', 'एउटा चेतावनीले ज्यान बचाउन सक्छ')}</strong><small>${L('Earlier alerts give responders time to act.', 'छिटो सूचनाले उद्धारकर्मीलाई समय दिन्छ।')}</small></p></div><div><span>02</span><p><strong>${L('Local knowledge matters', 'स्थानीय ज्ञान महत्त्वपूर्ण हुन्छ')}</strong><small>${L('The people on the road are part of the solution.', 'सडकमा हुने मानिसहरू समाधानको हिस्सा हुन्।')}</small></p></div></div></section>
  <section class="section how-section" id="how"><div class="section-title-row"><div><p class="eyebrow">${L('HOW SAJAG WORKS', 'सजगले कसरी काम गर्छ')}</p><h2>${L('From the first signal<br>to a helping hand.', 'पहिलो सङ्केतदेखि<br>सहयोगी हातसम्म।')}</h2></div><p>${L('One shared picture of what’s happening — and what to do next.', 'के भइरहेको छ र अब के गर्ने भन्ने साझा जानकारी।')}</p></div><div class="steps-grid"><article class="step-card"><span class="step-number">01</span><span class="step-art step-art--camera">◉</span><h3>${L('Spot a hazard', 'जोखिम पहिचान')}</h3><p>${L('Roadside cameras flag unusual activity and developing hazards around the clock.', 'सडक छेउका क्यामेराले दिनरात असामान्य गतिविधि र जोखिम पहिचान गर्छन्।')}</p></article><article class="step-card"><span class="step-number">02</span><span class="step-art step-art--report">↗</span><h3>${L('Share what you see', 'देखेको कुरा साझा')}</h3><p>${L('People on the road can send a location, a photo and a quick description.', 'सडकमा हुने व्यक्तिले स्थान, फोटो र छोटो विवरण पठाउन सक्छन्।')}</p></article><article class="step-card"><span class="step-number">03</span><span class="step-art step-art--response">✳</span><h3>${L('Get help moving', 'सहयोग परिचालन')}</h3><p>${L('Verified alerts reach the authorities and response teams who can act.', 'प्रमाणित सूचना सम्बन्धित अधिकारी र उद्धार टोलीसम्म पुग्छ।')}</p></article></div></section>
  <section class="hazards-section"><div class="hazards-copy"><p class="eyebrow">${L('AWARENESS SAVES LIVES', 'सचेतनाले ज्यान बचाउँछ')}</p><h2>${L('When the road changes,<br>we’re here.', 'बाटो बदलिँदा,<br>हामी साथमै छौँ।')}</h2><p>${L('Sajag helps people and responders stay alert to the hazards that can affect Nepal’s highways.', 'नेपालका राजमार्गमा असर पार्ने जोखिमबारे सजगले नागरिक र उद्धारकर्मीलाई सचेत राख्छ।')}</p><a class="text-link" href="${href('signup')}">${L('Join your community', 'आफ्नो समुदायसँग जोडिनुहोस्')} <span>↗</span></a></div><div class="hazard-list"><div><span class="hazard-symbol">⌁</span><p><strong>${L('Landslides & rockfall', 'पहिरो र ढुङ्गा खस्ने')}</strong><small>${L('Slope movement, debris and blocked roads', 'पहिरो, भग्नावशेष र अवरुद्ध सडक')}</small></p><span>01</span></div><div><span class="hazard-symbol">＋</span><p><strong>${L('Road accidents', 'सडक दुर्घटना')}</strong><small>${L('Collisions and vehicles in distress', 'ठक्कर र समस्यामा परेका सवारी')}</small></p><span>02</span></div><div><span class="hazard-symbol">≈</span><p><strong>${L('Flooding & weather', 'बाढी र मौसम')}</strong><small>${L('High water, poor visibility and closures', 'उच्च बहाव, कम दृश्यता र बन्द सडक')}</small></p><span>03</span></div><div><span class="hazard-symbol">!</span><p><strong>${L('Road obstructions', 'सडक अवरोध')}</strong><small>${L('Hazards that interrupt a safe journey', 'सुरक्षित यात्रामा बाधा पुर्‍याउने जोखिम')}</small></p><span>04</span></div></div></section>
  <section class="section people-section"><div class="people-art"><div class="people-orbit orbit-one"></div><div class="people-orbit orbit-two"></div><div class="people-center">S</div><span class="people-node node-one">◎</span><span class="people-node node-two">♡</span><span class="people-node node-three">✳</span><span class="people-node node-four">⌖</span></div><div class="people-copy"><p class="eyebrow">${L('ONE SHARED MISSION', 'एउटै साझा अभियान')}</p><h2>${L('Good response<br>starts with<br><em>good people.</em>', 'राम्रो प्रतिक्रिया<br><em>राम्रा मानिसबाट</em><br>सुरु हुन्छ।')}</h2><p>${L('Citizens, traffic police, rescue teams and local authorities each see a different piece of the picture. Sajag brings those pieces together.', 'नागरिक, ट्राफिक प्रहरी, उद्धार टोली र स्थानीय अधिकारीले परिस्थितिको फरक पक्ष देख्छन्। सजगले ती सबैलाई जोड्छ।')}</p><div class="people-tags"><span>${L('Citizens', 'नागरिक')}</span><span>${L('Traffic police', 'ट्राफिक प्रहरी')}</span><span>${L('Rescue teams', 'उद्धार टोली')}</span><span>${L('Local authorities', 'स्थानीय अधिकारी')}</span></div><a class="button button--outline" href="${href('signup')}">${L('Find your place', 'आफ्नो भूमिका छान्नुहोस्')} <span>↗</span></a></div></section>
  <section class="coverage-section" id="coverage"><div class="coverage-copy"><p class="eyebrow">${L('MADE FOR OUR ROADS', 'हाम्रा सडकका लागि')}</p><h2>${L('From the valley<br>to the high passes.', 'उपत्यकादेखि<br>उच्च पहाडसम्म।')}</h2><p>${L('Built with Nepal’s communities in mind. Sajag is designed to support safer travel across the highways that connect us.', 'नेपालका समुदायलाई ध्यानमा राखेर निर्मित। हामीलाई जोड्ने राजमार्गमा सुरक्षित यात्राका लागि सजग बनाइएको हो।')}</p><a class="text-link" href="${href('signup')}">${L('Bring Sajag to your area', 'आफ्नो क्षेत्रमा सजग ल्याउनुहोस्')} <span>↗</span></a></div><div class="coverage-map"><div class="map-grid"></div><svg viewBox="0 0 520 340" role="img" aria-label="Illustrated map of Nepal"><path class="nepal-shape" d="M56 115 108 94 138 101 165 80 192 99 222 85 255 105 283 91 318 108 354 101 380 123 413 112 450 140 425 164 390 163 364 187 329 178 297 197 263 184 234 203 207 190 173 208 145 185 116 194 92 165 65 159Z"/><path class="map-road" d="M83 146 C144 121 163 177 218 150 S292 124 330 155 S393 181 427 138"/><circle class="map-marker marker-a" cx="153" cy="145" r="7"/><circle class="map-marker marker-b" cx="260" cy="147" r="7"/><circle class="map-marker marker-c" cx="366" cy="163" r="7"/><circle class="map-marker marker-d" cx="318" cy="117" r="6"/></svg><div class="map-label label-kathmandu">Kathmandu</div><div class="map-label label-pokhara">Pokhara</div><div class="map-card"><span>◎</span><p><strong>${L('Connected communities', 'जोडिएका समुदाय')}</strong><small>${L('Growing across Nepal', 'नेपालभर विस्तार हुँदै')}</small></p></div><span class="map-north">N ↑</span></div></section>
  <section class="closing-cta"><div><p class="eyebrow">${L('EVERY JOURNEY COUNTS', 'हरेक यात्रा महत्त्वपूर्ण छ')}</p><h2>${L('Let’s make the road<br>a little safer.', 'बाटोलाई अझ<br>सुरक्षित बनाऔँ।')}</h2><p>${L('Join a growing community that looks out for the people on the road.', 'सडकमा हुने मानिसको ख्याल राख्ने बढ्दो समुदायमा जोडिनुहोस्।')}</p><div class="hero-actions">${button('Get started', 'सुरु गर्नुहोस्', 'button button--cream', href('signup'))}<a class="cta-phone" href="tel:100">${L('In an emergency? Call 100', 'आपतकालमा १०० मा फोन गर्नुहोस्')}</a></div></div><div class="cta-mark">S<span>✳</span></div></section>
 </main>${footer()}</div>`;

const field = (label, neLabel, name, type = 'text', placeholder = '', nePlaceholder = '', required = true) => `<label class="form-field"><span>${L(label, neLabel)}</span>${type === 'textarea' ? `<textarea name="${name}" rows="4" placeholder="${esc(lang() === 'ne' ? nePlaceholder : placeholder)}" data-placeholder-en="${esc(placeholder)}" data-placeholder-ne="${esc(nePlaceholder)}"${required ? ' required' : ''}></textarea>` : `<input name="${name}" type="${type}" placeholder="${esc(lang() === 'ne' ? nePlaceholder : placeholder)}" data-placeholder-en="${esc(placeholder)}" data-placeholder-ne="${esc(nePlaceholder)}"${required ? ' required' : ''}>`}</label>`;
const authLayout = (content) => `<div class="auth-page">${publicHeader()}<main class="auth-main"><section class="auth-intro"><span class="auth-emblem">S<span>✳</span></span><p class="eyebrow">${L('SAJAG · NEPAL', 'सजग · नेपाल')}</p><h1>${L('A little more<br><em>prepared.</em>', 'अझ बढी<br><em>तयार।</em>')}</h1><p>${L('Safer roads start when we look out for one another.', 'एकअर्काको ख्याल राख्दा सडक सुरक्षित हुन्छ।')}</p></section><section class="auth-card">${content}</section></main>${footer()}</div>`;
const loginPage = () => authLayout(`<p class="eyebrow">${L('WELCOME BACK', 'फेरि स्वागत छ')}</p><h2>${L('Sign in to Sajag', 'सजगमा लगइन गर्नुहोस्')}</h2><p class="form-lead">${L('Your community is better when you’re connected.', 'समुदायसँग जोडिँदा सबैलाई फाइदा हुन्छ।')}</p><form data-form="login">${field('Email address', 'इमेल ठेगाना', 'email', 'email', 'you@example.com', 'you@example.com')}${field('Password', 'पासवर्ड', 'password', 'password', 'Enter your password', 'पासवर्ड लेख्नुहोस्')}<label class="form-field"><span>${L('I’m signing in as', 'म यस रूपमा लगइन गर्दैछु')}</span><select name="role"><option value="citizen">${lang() === 'ne' ? 'नागरिक' : 'Citizen'}</option><option value="authority">${lang() === 'ne' ? 'अधिकारी' : 'Authority / responder'}</option></select></label><div class="form-message" aria-live="polite"></div>${button('Sign in', 'लगइन गर्नुहोस्')}</form><p class="auth-switch">${L('New to Sajag?', 'सजगमा नयाँ हुनुहुन्छ?')} <a href="${href('signup')}">${L('Create an account', 'खाता खोल्नुहोस्')}</a></p>`);
const signupPage = () => authLayout(`<p class="eyebrow">${L('A SAFER ROAD STARTS HERE', 'सुरक्षित सडक यहाँबाट सुरु हुन्छ')}</p><h2>${L('How will you help?', 'तपाईं कसरी सहयोग गर्नुहुन्छ?')}</h2><p class="form-lead">${L('Choose how you’d like to be part of a safer journey.', 'सुरक्षित यात्राको हिस्सा बन्ने तरिका छान्नुहोस्।')}</p><div class="role-options"><a class="role-card" href="${href('citizen-signup')}"><span class="role-icon">♡</span><strong>${L('I’m a citizen', 'म नागरिक हुँ')}</strong><p>${L('Share what you see and stay informed about the roads you travel.', 'देखेको कुरा साझा गर्नुहोस् र आफ्नो यात्राको सडकबारे जानकारी लिनुहोस्।')}</p><span class="role-arrow">↗</span></a><a class="role-card" href="${href('authority-signup')}"><span class="role-icon role-icon--green">⌖</span><strong>${L('I’m an authority', 'म अधिकारी हुँ')}</strong><p>${L('Coordinate alerts, resources and teams on the ground.', 'सडकमा अलर्ट, स्रोत र टोली समन्वय गर्नुहोस्।')}</p><span class="role-arrow">↗</span></a></div><p class="auth-switch">${L('Already have an account?', 'पहिले नै खाता छ?')} <a href="${href('login')}">${L('Sign in', 'लगइन')}</a></p>`);
const registrationPage = (authority = false) => authLayout(`<p class="eyebrow">${authority ? L('RESPONDER COMMUNITY', 'उद्धार समुदाय') : L('COMMUNITY SIGN UP', 'समुदायमा आबद्ध')}</p><h2>${authority ? L('Create an authority account', 'अधिकारी खाता खोल्नुहोस्') : L('Join your community', 'आफ्नो समुदायसँग जोडिनुहोस्')}</h2><p class="form-lead">${authority ? L('Help your team stay ready and connected.', 'आफ्नो टोलीलाई तयार र जोडिएको राख्नुहोस्।') : L('A small report can make a big difference.', 'सानो रिपोर्टले ठूलो फरक पार्न सक्छ।')}</p><form data-form="signup" data-role="${authority ? 'authority' : 'citizen'}">${field('Full name', 'पूरा नाम', 'name', 'text', 'Your name', 'तपाईंको नाम')}${field('Email address', 'इमेल ठेगाना', 'email', 'email', 'you@example.com', 'you@example.com')}${field('Phone number', 'फोन नम्बर', 'phone', 'tel', '+977 98XXXXXXXX', '+९७७ ९८XXXXXXXX')}${authority ? `<label class="form-field"><span>${L('Organization / department', 'संस्था / विभाग')}</span><input name="organization" required placeholder="${lang() === 'ne' ? 'संस्थाको नाम' : 'Your organization'}"></label>` : ''}${field('Password', 'पासवर्ड', 'password', 'password', 'At least 8 characters', 'कम्तीमा ८ अक्षर')}${field('Confirm password', 'पासवर्ड पुष्टि', 'confirmPassword', 'password', 'Enter your password again', 'पासवर्ड फेरि लेख्नुहोस्')}<div class="form-message" aria-live="polite"></div>${button('Create account', 'खाता खोल्नुहोस्')}</form><p class="auth-switch">${L('Already registered?', 'पहिले नै दर्ता गर्नुभएको छ?')} <a href="${href('login')}">${L('Sign in', 'लगइन')}</a></p>`);

const metricCard = (icon, label, value, note, variant = '') => `<article class="metric-card ${variant}"><div class="metric-top"><span class="metric-icon">${icon}</span><span class="metric-trend">${L(note, note)}</span></div><p>${L(label, ({ 'Active incidents': 'सक्रिय घटना', 'Teams on duty': 'ड्युटीमा टोली', 'Cameras online': 'अनलाइन क्यामेरा', 'Reports today': 'आजका रिपोर्ट' })[label] || label)}</p><strong data-metric="${esc(label)}">${value}</strong></article>`;
const incidentTitle = (item) => item.title || item.type || item.incident_type || item.hazard_type || 'Road incident';
const incidentLocation = (item) => {
  const location = item.location;
  if (typeof location === 'string') return location;
  if (location && typeof location === 'object') {
    return location.name || location.address || [location.latitude ?? location.lat, location.longitude ?? location.lng].filter((value) => value !== undefined).join(', ') || 'Location pending';
  }
  return item.address || item.road || item.place || 'Location pending';
};
const incidentStatus = (item) => item.status || 'Reported';
const incidentTime = (item) => item.created_at || item.timestamp || item.time || '';
const statusClass = (status) => /resolved|closed|complete/i.test(status) ? 'resolved' : /progress|dispatch|respond/i.test(status) ? 'progress' : /critical|urgent|high/i.test(status) ? 'critical' : 'pending';
const incidentCard = (item, file = 'incident-detail') => `<a class="incident-row" href="${href(file)}?id=${encodeURIComponent(item.id ?? item.report_id ?? '')}"><span class="incident-symbol">⚑</span><span class="incident-info"><strong>${esc(incidentTitle(item))}</strong><small>${esc(incidentLocation(item))}${incidentTime(item) ? ` · ${esc(formatDate(incidentTime(item)))}` : ''}</small></span><span class="status-badge status-${statusClass(String(incidentStatus(item)))}">${esc(incidentStatus(item))}</span><span class="row-arrow">↗</span></a>`;
const safeMediaUrl = (value) => {
  try {
    const url = new URL(String(value), location.origin);
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return '';
    return url.origin === location.origin ? `${url.pathname}${url.search}${url.hash}` : url.href;
  } catch {
    return '';
  }
};
const dashboardPage = () => `<div class="dashboard-content">${pageTitle('OPERATIONS OVERVIEW', L('A clear picture.<br>A faster response.', 'स्पष्ट जानकारी।<br>छिटो प्रतिक्रिया।'), L('Good morning. Here’s what’s happening across your coverage area.', 'शुभप्रभात। तपाईंको कार्य क्षेत्रमा भइरहेका गतिविधि।'), `<span class="date-chip">◷ ${new Date().toLocaleDateString(lang() === 'ne' ? 'ne-NP' : 'en-US', { weekday: 'short', month: 'short', day: 'numeric' })}</span>`)}<div class="metrics-grid">${metricCard('⚑', 'Active incidents', '—', 'Across your area', 'metric-red')}${metricCard('⌖', 'Teams on duty', '—', 'Ready to respond', 'metric-green')}${metricCard('▣', 'Cameras online', '—', 'Live network', 'metric-amber')}${metricCard('↗', 'Reports today', '—', 'Community signals')}</div><div class="dashboard-columns"><section class="panel incidents-panel"><div class="panel-heading"><div><p class="eyebrow">${L('NEEDS ATTENTION', 'ध्यान दिनुपर्ने')}</p><h2>${L('Latest incident alerts', 'पछिल्ला घटना अलर्ट')}</h2></div><a class="text-link" href="${href('alerts')}">${L('All alerts', 'सबै अलर्ट')} ↗</a></div><div data-api-list="incidents" data-limit="5">${state('loading', 'Loading updates', 'अपडेट लोड हुँदै', 'Connecting to the incident feed…', 'घटना फिडमा जोडिँदै…')}</div></section><section class="panel teams-panel"><div class="panel-heading"><div><p class="eyebrow">${L('READY TO RESPOND', 'प्रतिक्रियाका लागि तयार')}</p><h2>${L('Teams on duty', 'ड्युटीमा टोली')}</h2></div><span class="online-tag"><span class="status-pulse"></span>${L('ON DUTY', 'ड्युटीमा')}</span></div><div data-api-list="teams" data-empty-title="No teams listed">${state('loading', 'Loading updates', 'अपडेट लोड हुँदै', 'Checking team availability…', 'टोली उपलब्धता जाँच हुँदै…')}</div><a class="panel-footer-link" href="${href('resource-map')}">${L('View response resources', 'प्रतिक्रिया स्रोत हेर्नुहोस्')} ↗</a></section></div><section class="panel coverage-panel"><div class="panel-heading"><div><p class="eyebrow">${L('YOUR COVERAGE', 'तपाईंको कार्य क्षेत्र')}</p><h2>${L('Keep an eye on the road', 'सडकमा नजर राख्नुहोस्')}</h2></div><a class="text-link" href="${href('map')}">${L('Open live map', 'लाइভ नक्सा खोल्नुहोस्')} ↗</a></div><div class="mini-map"><div class="map-grid"></div><svg viewBox="0 0 800 180" aria-hidden="true"><path class="map-route" d="M40 118 C160 70 220 145 320 102 S470 60 548 103 S690 148 760 62"/></svg><div class="map-marker-layer" data-map-markers="incidents" aria-label="Incident markers"></div><span class="map-town town-one">Naubise</span><span class="map-town town-two">Thankot</span><span class="map-town town-three">Kathmandu</span><span class="map-legend">Prithvi Highway · Bagmati</span></div></section></div>`;
const homePage = () => `<div class="welcome-band"><div><p class="eyebrow">${L('YOUR ROAD, YOUR COMMUNITY', 'तपाईंको बाटो, तपाईंको समुदाय')}</p><h1>${L('Namaste', 'नमस्ते')}${user?.name ? `, <span>${esc(user.name.split(' ')[0])}</span>` : ''}.${L('<br><em>We’re in this together.</em>', '<br><em>हामी सँगै छौँ।</em>')}</h1><p>${L('Stay informed, share what you see and help make every journey safer.', 'जानकारी लिनुहोस्, देखेको कुरा साझा गर्नुहोस् र यात्रा सुरक्षित बनाउन सहयोग गर्नुहोस्।')}</p><div class="hero-actions">${button('Report an incident', 'घटना रिपोर्ट गर्नुहोस्', 'button button--primary', href('report'))}<a class="text-link" href="${href('my-reports')}">${L('View my reports', 'मेरा रिपोर्ट हेर्नुहोस्')} ↗</a></div></div><div class="welcome-illustration"><div class="welcome-sun"></div><div class="welcome-road"></div><span class="welcome-sign">SAJAG<br><small>SAFE JOURNEY</small></span><span class="welcome-pin">✳</span><span class="welcome-caption">${L('Look out for each other.', 'एकअर्काको ख्याल राखौँ।')}</span></div></div><div class="citizen-grid"><section class="panel citizen-reports"><div class="panel-heading"><div><p class="eyebrow">${L('YOUR ACTIVITY', 'तपाईंको गतिविधि')}</p><h2>${L('Your recent reports', 'तपाईंका पछिल्ला रिपोर्ट')}</h2></div><a href="${href('my-reports')}" class="text-link">${L('See all', 'सबै हेर्नुहोस्')} ↗</a></div><div data-api-list="reports" data-limit="3">${state('loading', 'Loading updates', 'अपडेट लोड हुँदै', 'Fetching your community reports…', 'समुदायका रिपोर्ट ल्याउँदै…')}</div></section><aside class="citizen-aside"><div class="tip-card"><span>✳</span><p class="eyebrow">${L('A QUICK REMINDER', 'छोटो सम्झना')}</p><h3>${L('Your safety comes first.', 'तपाईंको सुरक्षा पहिलो।')}</h3><p>${L('Keep a safe distance. Don’t put yourself at risk to report a hazard.', 'सुरक्षित दूरी राख्नुहोस्। रिपोर्ट गर्न आफूलाई जोखिममा नराख्नुहोस्।')}</p></div><a href="${href('contacts')}" class="emergency-card"><span>♡</span><p><strong>${L('Emergency contacts', 'आपतकालीन सम्पर्क')}</strong><small>${L('Keep important numbers close', 'महत्त्वपूर्ण नम्बर नजिक राख्नुहोस्')}</small></p><b>↗</b></a></aside></div><section class="community-banner"><div><p class="eyebrow">${L('SMALL SIGNALS MAKE A DIFFERENCE', 'सानो सङ्केतले फरक पार्छ')}</p><h2>${L('See something on the road?<br>Let your community know.', 'सडकमा केही देख्नुभयो?<br>समुदायलाई जानकारी दिनुहोस्।')}</h2></div>${button('Make a report', 'रिपोर्ट गर्नुहोस्', 'button button--cream', href('report'))}</section>`;
const reportFormPage = () => `<div class="form-page">${pageTitle(L('COMMUNITY REPORT', 'समुदायको रिपोर्ट'), L('Help us see what’s happening.', 'के भइरहेको छ हामीलाई देखाउन सहयोग गर्नुहोस्।'), L('Share what you know. Your report helps the right people respond.', 'तपाईंलाई थाहा भएको कुरा साझा गर्नुहोस्। सही व्यक्तिसम्म सहयोग पुग्छ।'))}<div class="report-layout"><form class="panel report-form" data-form="report"><div class="form-section-label"><span>01</span><div><strong>${L('What did you notice?', 'तपाईंले के देख्नुभयो?')}</strong><small>${L('Choose the closest match.', 'मिल्दो विकल्प छान्नुहोस्।')}</small></div></div><label class="form-field"><span>${L('Incident type', 'घटनाको प्रकार')}</span><select name="type" required><option value="">${lang() === 'ne' ? 'प्रकार छान्नुहोस्' : 'Select a type'}</option><option>Road accident</option><option>Landslide / rockfall</option><option>Flooding</option><option>Road obstruction</option><option>Other hazard</option></select></label><div class="form-section-label"><span>02</span><div><strong>${L('Where is it?', 'यो कहाँ छ?')}</strong><small>${L('A nearby place or road name is helpful.', 'नजिकको स्थान वा सडकको नाम दिनुहोस्।')}</small></div></div>${field('Location', 'स्थान', 'location', 'text', 'e.g. Prithvi Highway, Naubise', 'जस्तै: पृथ्वी राजमार्ग, नौबिसे')}<button class="location-button" type="button" data-geolocate>⌖ ${L('Use my current location', 'मेरो हालको स्थान प्रयोग गर्नुहोस्')}</button><div class="form-section-label"><span>03</span><div><strong>${L('What’s going on?', 'के भइरहेको छ?')}</strong><small>${L('A few details can help responders prepare.', 'केही विवरणले उद्धार टोलीलाई तयार पार्छ।')}</small></div></div>${field('Description', 'विवरण', 'description', 'textarea', 'Describe what you see. Keep yourself safe.', 'तपाईंले देखेको कुरा लेख्नुहोस्। सुरक्षित रहनुहोस्।', true)}<label class="form-field"><span>${L('Add a photo (optional)', 'फोटो थप्नुहोस् (वैकल्पिक)')}</span><label class="upload-zone"><input type="file" name="photo" accept="image/*"><span class="upload-icon">↑</span><strong>${L('Choose a photo', 'फोटो छान्नुहोस्')}</strong><small>${L('A clear photo helps teams understand the situation.', 'स्पष्ट फोटोले टोलीलाई परिस्थिति बुझ्न सहयोग गर्छ।')}</small></label></label><label class="checkbox-field"><input type="checkbox" name="anonymous"><span>${L('Send this report anonymously', 'यो रिपोर्ट गुमनाम रूपमा पठाउनुहोस्')}</span></label><div class="form-message" aria-live="polite"></div><div class="form-actions"><a class="text-link" href="${href('citizen-home')}">${L('Cancel', 'रद्द गर्नुहोस्')}</a>${button('Send report', 'रिपोर्ट पठाउनुहोस्', 'button button--primary')}</div></form><aside class="report-aside"><div class="safety-card"><span>♡</span><h3>${L('Your safety comes first.', 'तपाईंको सुरक्षा पहिलो।')}</h3><p>${L('Only report when you’re in a safe place. Never approach an active incident.', 'सुरक्षित ठाउँमा हुँदा मात्र रिपोर्ट गर्नुहोस्। सक्रिय घटनातर्फ नजानुहोस्।')}</p></div><div class="privacy-note"><span>▣</span><p><strong>${L('Your details stay protected', 'तपाईंको विवरण सुरक्षित रहन्छ')}</strong><small>${L('Your location and report are shared only with response teams.', 'तपाईंको स्थान र रिपोर्ट उद्धार टोलीसँग मात्र साझा गरिन्छ।')}</small></p></div></aside></div></div>`;
const reportsPage = (detail = false, authority = false) => {
  const title = detail ? (authority ? L('Incident details', 'घटनाको विवरण') : L('Your report', 'तपाईंको रिपोर्ट')) : L(authority ? 'Incident alerts' : 'Your reports', authority ? 'घटना अलर्ट' : 'मेरा रिपोर्ट');
  if (detail) return `<div class="detail-page">${pageTitle(authority ? 'INCIDENT RESPONSE' : 'REPORT DETAILS', title, '', `<a class="button button--outline button--small" href="${href(authority ? 'alerts' : 'my-reports')}">← ${L('Back to list', 'सूचीमा फर्कनुहोस्')}</a>`)}<div data-api-detail="${authority ? 'incidents' : 'reports'}" class="detail-container">${state('loading', 'Loading updates', 'अपडेट लोड हुँदै', 'Fetching incident details…', 'घटनाको विवरण ल्याउँदै…')}</div></div>`;
  const endpoint = authority ? 'incidents' : 'reports';
  return `<div class="list-page">${pageTitle(authority ? 'LIVE RESPONSE' : 'YOUR CONTRIBUTION', title, authority ? L('Reports from cameras and communities across your coverage area.', 'तपाईंको कार्य क्षेत्रका क्यामेरा र समुदायबाट आएका रिपोर्ट।') : L('Every report helps make the road a little safer.', 'हरेक रिपोर्टले सडकलाई अझ सुरक्षित बनाउन सहयोग गर्छ।'), authority ? `<a class="button button--outline button--small" href="${href('map')}">⌖ ${L('Open live map', 'लाइभ नक्सा')}</a>` : button('New report', 'नयाँ रिपोर्ट', 'button button--primary button--small', href('report')))}<div class="panel list-panel"><div class="filter-row"><span>${L('RECENT ACTIVITY', 'पछिल्लो गतिविधि')}</span><select data-filter-status><option value="">${lang() === 'ne' ? 'सबै स्थितिहरू' : 'All statuses'}</option><option value="pending">${lang() === 'ne' ? 'नयाँ' : 'Reported'}</option><option value="progress">${lang() === 'ne' ? 'प्रगतिमा' : 'In progress'}</option><option value="resolved">${lang() === 'ne' ? 'समाधान' : 'Resolved'}</option></select></div><div data-api-list="${endpoint}" data-limit="30" data-filterable="true">${state('loading', 'Loading updates', 'अपडेट लोड हुँदै', 'Fetching the latest reports…', 'पछिल्ला रिपोर्ट ल्याउँदै…')}</div></div></div>`;
};
const notificationPage = () => `<div class="list-page">${pageTitle('STAY IN THE LOOP', L('Notifications', 'सूचनाहरू'), L('Helpful updates about the roads and reports you follow.', 'तपाईंले पछ्याएका सडक र रिपोर्टका उपयोगी अपडेटहरू।'))}<div class="panel list-panel notification-list"><div class="filter-row"><span>${L('RECENT UPDATES', 'पछिल्ला अपडेट')}</span><span class="online-tag">${L('LATEST FIRST', 'नयाँ पहिले')}</span></div><div data-api-list="notifications">${state('loading', 'Loading updates', 'अपडेट लोड हुँदै', 'Checking for new notifications…', 'नयाँ सूचना जाँच हुँदै…')}</div></div><div class="notice-tip">${L('If you are in immediate danger, call emergency services on 100.', 'तत्काल जोखिममा हुनुहुन्छ भने १०० मा फोन गर्नुहोस्।')}</div></div>`;
const contactsPage = () => `<div class="list-page">${pageTitle('HERE WHEN YOU NEED US', L('Emergency contacts', 'आपतकालीन सम्पर्क'), L('Keep these important numbers close. If there is immediate danger, call your local emergency service.', 'यी महत्त्वपूर्ण नम्बर नजिक राख्नुहोस्। तत्काल जोखिममा स्थानीय आपतकालीन सेवामा फोन गर्नुहोस्।'))}<div class="contact-grid"><a class="contact-card contact-card--red" href="tel:100"><span class="contact-symbol">⚑</span><p class="eyebrow">${L('NEPAL POLICE', 'नेपाल प्रहरी')}</p><h2>100</h2><p>${L('For road accidents and immediate safety concerns.', 'सडक दुर्घटना र तत्काल सुरक्षा समस्याका लागि।')}</p><span class="contact-cta">${L('Call now', 'अहिले फोन गर्नुहोस्')} ↗</span></a><a class="contact-card contact-card--green" href="tel:102"><span class="contact-symbol">＋</span><p class="eyebrow">${L('AMBULANCE', 'एम्बुलेन्स')}</p><h2>102</h2><p>${L('Request medical help and ambulance support.', 'चिकित्सा सहयोग र एम्बुलेन्स सेवाका लागि।')}</p><span class="contact-cta">${L('Call now', 'अहिले फोन गर्नुहोस्')} ↗</span></a><a class="contact-card contact-card--amber" href="tel:101"><span class="contact-symbol">♨</span><p class="eyebrow">${L('FIRE & RESCUE', 'दमकल तथा उद्धार')}</p><h2>101</h2><p>${L('For fire, rescue and urgent roadside assistance.', 'आगो, उद्धार र तत्काल सडक सहायताका लागि।')}</p><span class="contact-cta">${L('Call now', 'अहिले फोन गर्नुहोस्')} ↗</span></a></div><div class="notice-tip">${L('Numbers are provided for convenience. Please verify local availability in your area.', 'यी नम्बर सुविधाका लागि दिइएका हुन्। आफ्नो क्षेत्रमा उपलब्धता पुष्टि गर्नुहोस्।')}</div></div>`;
const profilePage = (authority = false) => `<div class="profile-page">${pageTitle('YOUR SAJAG ACCOUNT', L(authority ? 'Authority profile' : 'Your profile', authority ? 'अधिकारी प्रोफाइल' : 'मेरो प्रोफाइल'), L('Keep your details up to date so your community can stay connected.', 'समुदायसँग जोडिन आफ्नो विवरण अद्यावधिक राख्नुहोस्।'))}<div class="profile-layout"><section class="panel profile-card"><div class="profile-cover"></div><div class="profile-avatar">${esc(initials(user?.name || (authority ? 'Operations lead' : 'Sajag member')))}</div><div class="profile-identity"><h2>${esc(user?.name || (authority ? 'Operations lead' : 'Sajag community member'))}</h2><p>${esc(user?.email || 'Add your email address')}</p><span class="status-badge status-progress">${L(authority ? 'Verified responder' : 'Community member', authority ? 'प्रमाणित उद्धारकर्मी' : 'समुदाय सदस्य')}</span></div><form data-form="profile" class="profile-form">${field('Full name', 'पूरा नाम', 'name', 'text', user?.name || 'Your name', user?.name || 'तपाईंको नाम')}${field('Email address', 'इमेल ठेगाना', 'email', 'email', user?.email || 'you@example.com', user?.email || 'you@example.com')}${field('Phone number', 'फोन नम्बर', 'phone', 'tel', user?.phone || '+977 98XXXXXXXX', user?.phone || '+९७७ ९८XXXXXXXX')}${authority ? `<label class="form-field"><span>${L('Organization / department', 'संस्था / विभाग')}</span><input name="organization" value="${esc(user?.organization || '')}"></label>` : ''}<div class="form-message" aria-live="polite"></div>${button('Save changes', 'परिवर्तन सुरक्षित गर्नुहोस्')}</form></section><aside class="profile-aside"><div class="tip-card tip-card--light"><span>✳</span><p class="eyebrow">${L('YOUR COMMUNITY', 'तपाईंको समुदाय')}</p><h3>${L('Showing up makes a difference.', 'सक्रिय हुँदा फरक पर्छ।')}</h3><p>${L('Thank you for helping keep Nepal’s roads safer for everyone.', 'नेपालका सडक सबैका लागि सुरक्षित बनाउन सहयोग गर्नुभएकोमा धन्यवाद।')}</p></div><a class="settings-link" href="${href('settings')}">⚙ ${L('Account settings', 'खाता सेटिङ')} <span>↗</span></a><button class="settings-link signout-button" data-signout>↗ ${L('Sign out', 'लगआउट')}</button></aside></div></div>`;
const teamRows = (rows) => rows.length ? rows.slice(0, 5).map((row, i) => `<div class="team-row"><span class="team-avatar">${esc(initials(row.name || row.team || `Team ${i + 1}`))}</span><p><strong>${esc(row.name || row.team || `Response team ${i + 1}`)}</strong><small>${esc(row.location || row.base || row.status || 'Ready for dispatch')}</small></p><span class="online-tag"><span class="status-pulse"></span>${esc(row.status || 'Ready')}</span></div>`).join('') : state('empty', 'No teams on duty', 'ड्युटीमा टोली छैन', 'Team availability will appear here when the service is connected.', 'सेवा जडान भएपछि टोली उपलब्धता यहाँ देखिन्छ।');
const cameraPage = () => `<div class="list-page">${pageTitle('ROAD WATCH · LIVE', L('Live cameras', 'लाइभ क्यामेरा'), L('A real-time view of the road network. Feed availability depends on the camera connection.', 'सडक सञ्जालको वास्तविक दृश्य। फिड क्यामेरा जडानमा निर्भर हुन्छ।'), `<span class="online-tag"><span class="status-pulse"></span>${L('LIVE FEED', 'लाइभ फिड')}</span>`)}<div data-api-list="cameras" class="camera-grid">${state('loading', 'Loading updates', 'अपडेट लोड हुँदै', 'Connecting to camera network…', 'क्यामेरा सञ्जालमा जोडिँदै…')}</div></div>`;
const mapPage = () => `<div class="list-page">${pageTitle('SITUATIONAL AWARENESS', L('Live incident map', 'लाइभ घटना नक्सा'), L('Incident locations and road activity across your response area.', 'तपाईंको कार्य क्षेत्रमा घटना स्थान र सडक गतिविधि।'))}<div class="map-layout"><section class="live-map"><div class="map-grid"></div><svg viewBox="0 0 900 540" role="img" aria-label="Incident map"><path class="map-land" d="M90 164 165 130 226 152 269 112 328 139 389 112 449 150 503 124 561 154 621 132 675 172 735 147 802 189 774 231 724 239 686 279 622 264 574 302 515 276 465 309 417 277 362 301 311 266 264 288 218 252 174 260 145 218 108 215Z"/><path class="map-road" d="M137 217 C215 191 251 266 337 228 S457 185 523 228 S637 297 711 222 S770 190 800 205"/><path class="map-road map-road--secondary" d="M282 145 C327 198 308 237 352 285 M518 145 C478 194 500 231 459 291 M670 183 C636 219 675 245 644 280"/></svg><div class="map-marker-layer" data-map-markers="incidents" aria-label="Incident markers"></div><span class="map-town town-a">Naubise</span><span class="map-town town-b">Thankot</span><span class="map-town town-c">Kathmandu</span><span class="map-scale">−　＋　 ⌖</span><span class="map-legend live-legend"><i></i>${L('Incidents', 'घटना')}　<span class="legend-cam">▣</span>${L('Cameras', 'क्यामेरा')}</span></section><aside class="map-incident-panel"><div class="panel-heading"><div><p class="eyebrow">${L('MAP ACTIVITY', 'नक्सा गतिविधि')}</p><h2>${L('Recent alerts', 'पछिल्ला अलर्ट')}</h2></div><span class="status-pulse"></span></div><div data-api-list="incidents" data-limit="6">${state('loading', 'Loading updates', 'अपडेट लोड हुँदै', 'Fetching incident locations…', 'घटनाको स्थान ल्याउँदै…')}</div></aside></div></div>`;
const resourcePage = (map = false) => `<div class="list-page">${pageTitle(map ? 'RESPONSE READINESS' : 'RESPONSE CAPACITY', L(map ? 'Resource mapping' : 'Available resources', map ? 'स्रोत नक्साङ्कन' : 'उपलब्ध स्रोत'), L(map ? 'See where teams and emergency resources are positioned.' : 'Keep track of teams and resources ready to support a response.', map ? 'टोली र आपतकालीन स्रोत कहाँ छन् हेर्नुहोस्।' : 'प्रतिक्रियाका लागि तयार टोली र स्रोतको जानकारी राख्नुहोस्।'), map ? `<a class="button button--outline button--small" href="${href('resources')}">${L('Resource list', 'स्रोत सूची')} ↗</a>` : `<a class="button button--outline button--small" href="${href('resource-map')}">⌖ ${L('Open resource map', 'स्रोत नक्सा')}</a>`)}${map ? `<div class="map-layout resource-layout"><section class="live-map"><div class="map-grid"></div><svg viewBox="0 0 900 540" aria-hidden="true"><path class="map-land" d="M90 164 165 130 226 152 269 112 328 139 389 112 449 150 503 124 561 154 621 132 675 172 735 147 802 189 774 231 724 239 686 279 622 264 574 302 515 276 465 309 417 277 362 301 311 266 264 288 218 252 174 260 145 218 108 215Z"/><path class="map-road" d="M137 217 C215 191 251 266 337 228 S457 185 523 228 S637 297 711 222 S770 190 800 205"/></svg><div class="map-marker-layer" data-map-markers="resources" aria-label="Resource markers"></div><span class="map-scale">−　＋　 ⌖</span><span class="map-legend live-legend">⌖ ${L('Teams', 'टोली')}　＋ ${L('Medical', 'चिकित्सा')}</span></section><section class="panel map-incident-panel"><div class="panel-heading"><h2>${L('Nearby resources', 'नजिकका स्रोत')}</h2></div><div data-api-list="resources">${state('loading', 'Loading updates', 'अपडेट लोड हुँदै', 'Checking resource availability…', 'स्रोत उपलब्धता जाँच हुँदै…')}</div></section></div>` : `<section class="panel list-panel resource-list-panel"><div class="filter-row"><span>${L('FIELD RESOURCES', 'क्षेत्रीय स्रोत')}</span><span class="online-tag"><span class="status-pulse"></span>${L('LIVE AVAILABILITY', 'लाइभ उपलब्धता')}</span></div><div data-api-list="resources">${state('loading', 'Loading updates', 'अपडेट लोड हुँदै', 'Checking available resources…', 'उपलब्ध स्रोत जाँच हुँदै…')}</div></section>`}</div>`;
const historyPage = () => `<div class="list-page">${pageTitle('LEARN FROM EVERY RESPONSE', L('Incident history', 'घटनाको इतिहास'), L('Browse past reports and response outcomes across your coverage area.', 'तपाईंको कार्य क्षेत्रका पुराना रिपोर्ट र प्रतिक्रिया परिणाम हेर्नुहोस्.'))}<div class="panel list-panel"><div class="filter-row"><span>${L('PAST INCIDENTS', 'पुराना घटना')}</span><select data-filter-status><option value="">${lang() === 'ne' ? 'सबै स्थितिहरू' : 'All statuses'}</option><option value="resolved">${lang() === 'ne' ? 'समाधान' : 'Resolved'}</option><option value="progress">${lang() === 'ne' ? 'प्रगतिमा' : 'In progress'}</option></select></div><div data-api-list="incidents" data-limit="50" data-filterable="true">${state('loading', 'Loading updates', 'अपडेट लोड हुँदै', 'Loading incident history…', 'घटनाको इतिहास लोड हुँदै…')}</div></div></div>`;
const settingsPage = () => `<div class="list-page">${pageTitle('MAKE SAJAG YOURS', L('Settings', 'सेटिङ'), L('Manage your language and account preferences.', 'आफ्नो भाषा र खाता प्राथमिकता व्यवस्थापन गर्नुहोस्।'))}<section class="panel settings-panel"><div class="setting-row"><div><strong>${L('Language', 'भाषा')}</strong><p>${L('Choose the language you prefer across Sajag.', 'सजगमा आफूलाई मनपर्ने भाषा छान्नुहोस्।')}</p></div><select data-language-select aria-label="Language"><option value="en">English</option><option value="ne">नेपाली</option></select></div><div class="setting-row"><div><strong>${L('Account', 'खाता')}</strong><p>${L('Update your details or sign out of this device.', 'विवरण अद्यावधिक गर्नुहोस् वा यस उपकरणबाट लगआउट गर्नुहोस्।')}</p></div><button class="button button--outline button--small" data-signout>${L('Sign out', 'लगआउट')}</button></div><div class="setting-row"><div><strong>${L('Emergency help', 'आपतकालीन सहयोग')}</strong><p>${L('Keep important numbers close when you travel.', 'यात्रा गर्दा महत्त्वपूर्ण नम्बर नजिक राख्नुहोस्।')}</p></div><a class="button button--outline button--small" href="${href('contacts')}">${L('View contacts', 'सम्पर्क हेर्नुहोस्')}</a></div></section></div>`;

const renderers = {
  landing, login: loginPage, signup: signupPage,
  'citizen-signup': () => registrationPage(false), 'authority-signup': () => registrationPage(true),
  'citizen-home': homePage, report: reportFormPage,
  'my-reports': () => reportsPage(false, false), 'report-detail': () => reportsPage(true, false),
  notifications: notificationPage, contacts: contactsPage, 'citizen-profile': () => profilePage(false),
  dashboard: dashboardPage, cameras: cameraPage, map: mapPage, alerts: () => reportsPage(false, true),
  'incident-detail': () => reportsPage(true, true), history: historyPage,
  'resource-map': () => resourcePage(true), resources: () => resourcePage(false),
  'authority-profile': () => profilePage(true), settings: settingsPage
};

const localizeOptions = () => {
  const translations = {
    role: {
      citizen: ['Citizen', 'नागरिक'],
      authority: ['Authority / responder', 'अधिकारी / उद्धारकर्मी']
    },
    type: {
      '': ['Select a type', 'प्रकार छान्नुहोस्'],
      'Road accident': ['Road accident', 'सडक दुर्घटना'],
      'Landslide / rockfall': ['Landslide / rockfall', 'पहिरो / ढुङ्गा खस्ने'],
      Flooding: ['Flooding', 'बाढी'],
      'Road obstruction': ['Road obstruction', 'सडक अवरोध'],
      'Other hazard': ['Other hazard', 'अन्य जोखिम']
    },
    filter: {
      '': ['All statuses', 'सबै स्थितिहरू'],
      pending: ['Reported', 'रिपोर्ट गरिएको'],
      progress: ['In progress', 'प्रगतिमा'],
      resolved: ['Resolved', 'समाधान भएको']
    }
  };
  document.querySelectorAll('select').forEach((select) => {
    const choices = select.name === 'role' ? translations.role : select.name === 'type' ? translations.type : select.matches('[data-filter-status]') ? translations.filter : null;
    if (!choices) return;
    Array.from(select.options).forEach((item) => {
      const pair = choices[item.value];
      if (!pair) return;
      item.dataset.en = pair[0];
      item.dataset.ne = pair[1];
      item.textContent = pair[lang() === 'ne' ? 1 : 0];
    });
  });
};

const render = () => {
  document.documentElement.lang = lang();
  const content = (renderers[page] || landing)();
  app.innerHTML = ['landing', 'login', 'signup', 'citizen-signup', 'authority-signup'].includes(page)
    ? content
    : page === 'dashboard' || page === 'cameras' || page === 'map' || page === 'alerts' || page === 'incident-detail' || page === 'history' || page === 'resource-map' || page === 'resources' || page === 'authority-profile' || page === 'settings'
      ? authorityShell(content)
      : citizenShell(content);
  localizeOptions();
  const languageSelect = document.querySelector('[data-language-select]');
  if (languageSelect) languageSelect.value = lang();
  loadApiContent();
};

const apiPath = (name) => ({
  incidents: '/api/incidents', cameras: '/api/cameras', reports: '/api/reports',
  notifications: '/api/notifications', resources: '/api/resources', teams: '/api/teams'
})[name];
const fetchJson = async (url, options) => {
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  return response.status === 204 ? null : response.json();
};
const failureState = (error, retryTarget) => `<div class="state-card state-card--error"><span class="state-icon">!</span><div><strong>${L('Couldn’t load this right now', 'अहिले लोड गर्न सकिएन')}</strong><p>${L('Check your connection and try again.', 'जडान जाँचेर फेरि प्रयास गर्नुहोस्।')} <small>${esc(error.message || 'Network error')}</small></p><button class="retry-button" data-retry="${esc(retryTarget)}">${L('Try again', 'फेरि प्रयास गर्नुहोस्')} ↻</button></div></div>`;
const formatDate = (date) => {
  if (!date) return '';
  const parsed = new Date(date);
  return Number.isNaN(parsed.getTime()) ? String(date) : parsed.toLocaleString(lang() === 'ne' ? 'ne-NP' : 'en-US', { dateStyle: 'medium', timeStyle: 'short' });
};
const updateMapMarkers = (endpoint, rows) => {
  document.querySelectorAll(`[data-map-markers="${endpoint}"]`).forEach((layer) => {
    const markers = [];
    rows.forEach((item) => {
      const geometry = item.geometry?.coordinates;
      const coords = item.coordinates || item.location_coordinates || item.location || geometry;
      const latitude = Number(item.latitude ?? item.lat ?? item.geo?.latitude ?? item.geo?.lat ?? (Array.isArray(coords) ? (geometry ? coords[1] : coords[0]) : coords?.latitude ?? coords?.lat));
      const longitude = Number(item.longitude ?? item.lng ?? item.lon ?? item.geo?.longitude ?? item.geo?.lng ?? (Array.isArray(coords) ? (geometry ? coords[0] : coords[1]) : coords?.longitude ?? coords?.lng));
      if (!Number.isFinite(latitude) || !Number.isFinite(longitude) || latitude < 26 || latitude > 32 || longitude < 79 || longitude > 90) return;
      const marker = document.createElement('span');
      const urgent = /critical|urgent|high/i.test(String(item.priority || item.severity || incidentStatus(item)));
      marker.className = `map-marker ${endpoint === 'resources' ? 'map-marker--green' : urgent ? 'map-marker--red' : 'map-marker--amber'}`;
      marker.style.left = `${Math.max(4, Math.min(96, ((longitude - 79) / 11) * 100))}%`;
      marker.style.top = `${Math.max(7, Math.min(93, ((32 - latitude) / 6) * 100))}%`;
      marker.textContent = endpoint === 'resources' ? '⌖' : '⚑';
      marker.setAttribute('aria-label', `${endpoint === 'resources' ? 'Resource' : incidentTitle(item)} — ${incidentLocation(item)}`);
      marker.title = `${incidentTitle(item)} — ${incidentLocation(item)}`;
      markers.push(marker);
    });
    layer.replaceChildren(...markers);
    if (!markers.length) {
      layer.innerHTML = L(rows.length ? 'Location coordinates unavailable' : 'No locations to show', rows.length ? 'स्थान निर्देशाङ्क उपलब्ध छैन' : 'देखाउन स्थान छैन');
      layer.classList.add('map-marker-layer--empty');
    } else {
      layer.classList.remove('map-marker-layer--empty');
    }
  });
};
const renderList = (element, rows, endpoint) => {
  if (!rows.length) {
    const emptyTitle = element.dataset.emptyTitle || (endpoint === 'incidents' ? 'No incidents yet' : endpoint === 'reports' ? 'No reports yet' : 'Nothing to show yet');
    const emptyNe = emptyTitle === 'No incidents yet' ? 'अहिलेसम्म घटना छैन' : emptyTitle === 'No reports yet' ? 'अहिलेसम्म रिपोर्ट छैन' : 'देखाउन केही छैन';
    const emptyText = endpoint === 'reports' ? 'When you share a report, you’ll find it here.' : endpoint === 'incidents' ? 'New incident alerts will appear here as they are received.' : 'Updates will appear here when available.';
    element.innerHTML = state('empty', emptyTitle, emptyNe, emptyText, endpoint === 'reports' ? 'रिपोर्ट पठाएपछि यहाँ देखिनेछ।' : 'उपलब्ध भएपछि अपडेट यहाँ देखिनेछ।');
    return;
  }
  const limitedRows = rows.slice(0, Number(element.dataset.limit) || rows.length);
  if (endpoint === 'teams' || endpoint === 'resources') {
    element.innerHTML = limitedRows.map((item, index) => `<div class="team-row"><span class="team-avatar">${endpoint === 'teams' ? '⌖' : '＋'}</span><p><strong>${esc(item.name || item.team || item.title || item.resource_type || `${endpoint === 'teams' ? 'Response team' : 'Resource'} ${index + 1}`)}</strong><small>${esc(item.location || item.base || item.description || item.type || item.status || 'Availability not specified')}</small></p><span class="online-tag">${esc(item.availability || item.status || 'Available')}</span></div>`).join('');
    return;
  }
  if (endpoint === 'cameras') {
    element.innerHTML = limitedRows.map((item, index) => {
      const feedUrl = item.stream_url || item.feed_url || item.video_url || `/video_feed${item.id ? `?camera_id=${encodeURIComponent(item.id)}` : ''}`;
      const safeFeedUrl = safeMediaUrl(feedUrl);
      return `<article class="camera-card"><div class="camera-feed">${safeFeedUrl ? `<img src="${esc(safeFeedUrl)}" alt="${esc(item.name || item.location || `Live road camera ${index + 1}`)}" loading="lazy" onerror="this.closest('.camera-feed').classList.add('feed-offline');this.remove()">` : ''}<span class="camera-live"><i></i> LIVE</span><span class="camera-feed-label">${esc(item.name || item.camera_id || `ROAD CAM ${String(index + 1).padStart(2, '0')}`)}</span><span class="feed-offline-label">${L('Feed unavailable', 'फिड उपलब्ध छैन')}</span></div><div class="camera-info"><div><strong>${esc(item.name || item.location || `Highway camera ${index + 1}`)}</strong><small>${esc(item.location || item.road || 'Location not specified')}</small></div><span class="status-badge ${item.online === false ? 'status-pending' : 'status-progress'}">${esc(item.status || (item.online === false ? 'Offline' : 'Online'))}</span></div></article>`;
    }).join('');
    return;
  }
  const filtered = element.dataset.filterable === 'true' && document.querySelector('[data-filter-status]')?.value
    ? limitedRows.filter((item) => statusClass(String(incidentStatus(item))) === document.querySelector('[data-filter-status]').value)
    : limitedRows;
  if (!filtered.length) {
    element.innerHTML = state('empty', 'No matching reports', 'मिल्ने रिपोर्ट छैन', 'Try another status filter.', 'अर्को स्थिति छानेर हेर्नुहोस्।');
    return;
  }
  element.innerHTML = filtered.map((item) => endpoint === 'notifications'
    ? `<article class="notification-row"><span class="notification-dot"></span><div><strong>${esc(item.title || item.message || 'Road safety update')}</strong><p>${esc(item.description || item.body || item.location || '')}</p><small>${esc(formatDate(incidentTime(item)))}</small></div></article>`
    : incidentCard(item, endpoint === 'reports' ? 'report-detail' : 'incident-detail')).join('');
};
const loadApiContent = () => {
  document.querySelectorAll('[data-api-list]').forEach(async (element) => {
    const endpoint = element.dataset.apiList;
    try {
      const data = await fetchJson(apiPath(endpoint));
      const rows = apiRows(data);
      renderList(element, rows, endpoint);
      updateMapMarkers(endpoint, rows);
      if (endpoint === 'incidents') {
        const metric = document.querySelector('[data-metric="Active incidents"]');
        if (metric) metric.textContent = rows.filter((item) => !/resolved|closed|complete/i.test(incidentStatus(item))).length;
        const reportsToday = document.querySelector('[data-metric="Reports today"]');
        if (reportsToday) {
          const today = new Date().toDateString();
          reportsToday.textContent = rows.filter((item) => {
            const timestamp = incidentTime(item);
            return timestamp && !Number.isNaN(new Date(timestamp).getTime()) && new Date(timestamp).toDateString() === today;
          }).length;
        }
      }
      if (endpoint === 'reports') {
        const metric = document.querySelector('[data-metric="Reports today"]');
        if (metric) {
          const today = new Date().toDateString();
          metric.textContent = rows.filter((item) => {
            const timestamp = incidentTime(item);
            return timestamp && !Number.isNaN(new Date(timestamp).getTime()) && new Date(timestamp).toDateString() === today;
          }).length;
        }
      }
      if (endpoint === 'cameras') {
        const metric = document.querySelector('[data-metric="Cameras online"]');
        if (metric) metric.textContent = rows.filter((item) => item.online !== false).length;
      }
      if (endpoint === 'teams') {
        const metric = document.querySelector('[data-metric="Teams on duty"]');
        if (metric) metric.textContent = rows.length;
      }
    } catch (error) {
      console.error(`Unable to load ${endpoint}:`, error);
      element.innerHTML = failureState(error, endpoint);
      updateMapMarkers(endpoint, []);
      const metric = document.querySelector(`[data-metric="${endpoint === 'incidents' ? 'Active incidents' : endpoint === 'reports' ? 'Reports today' : endpoint === 'cameras' ? 'Cameras online' : 'Teams on duty'}"]`);
      if (metric) metric.textContent = '—';
    }
  });
  const detail = document.querySelector('[data-api-detail]');
  if (detail) {
    const endpoint = detail.dataset.apiDetail;
    const id = new URLSearchParams(location.search).get('id');
    if (!id) {
      detail.innerHTML = state('empty', 'No report selected', 'रिपोर्ट छानिएको छैन', 'Open a report from the list to see its details.', 'विवरण हेर्न सूचीबाट रिपोर्ट खोल्नुहोस्।');
    } else {
      const safeId = encodeURIComponent(id);
      fetchJson(`${apiPath(endpoint)}/${safeId}`).then((item) => {
        if (!item || typeof item !== 'object') throw new Error('The server returned an invalid report.');
        detail.innerHTML = `<article class="panel incident-detail-card"><div class="detail-top"><span class="incident-symbol">⚑</span><span class="status-badge status-${statusClass(String(incidentStatus(item)))}">${esc(incidentStatus(item))}</span></div><p class="eyebrow">${esc(item.id || item.report_id || `#${id}`)}</p><h2>${esc(incidentTitle(item))}</h2><p class="detail-location">⌖ ${esc(incidentLocation(item))}</p><p class="detail-description">${esc(item.description || item.details || item.message || 'No description provided.')}</p><div class="detail-meta"><span>${L('REPORTED', 'रिपोर्ट गरिएको')}<strong>${esc(formatDate(incidentTime(item)) || '—')}</strong></span><span>${L('PRIORITY', 'प्राथमिकता')}<strong>${esc(item.priority || item.severity || 'Standard')}</strong></span>${item.reporter ? `<span>${L('REPORTED BY', 'रिपोर्टकर्ता')}<strong>${esc(item.reporter.name || item.reporter)}</strong></span>` : ''}</div>${item.photo_url || item.image_url ? `<img class="incident-photo" src="${esc(item.photo_url || item.image_url)}" alt="${esc(incidentTitle(item))}">` : ''}</article>`;
      }).catch((error) => {
        console.error(`Unable to load ${endpoint} detail:`, error);
        detail.innerHTML = failureState(error, endpoint);
      });
    }
  }
};

document.addEventListener('click', async (event) => {
  const target = event.target.closest('button');
  if (!target) return;
  if (target.matches('.language-switch')) {
    const next = lang() === 'en' ? 'ne' : 'en';
    localStorage.setItem(LANGUAGE_KEY, next);
    document.documentElement.lang = next;
    document.querySelectorAll('[data-en][data-ne]').forEach((node) => {
      node.innerHTML = richText(node.dataset[next]);
    });
    document.querySelectorAll('[data-placeholder-en][data-placeholder-ne]').forEach((node) => {
      node.placeholder = node.dataset[`placeholder${next === 'en' ? 'En' : 'Ne'}`];
    });
    const select = document.querySelector('[data-language-select]');
    if (select) select.value = next;
    return;
  }
  if (target.matches('.menu-toggle')) {
    document.querySelector('.public-nav')?.classList.toggle('is-open');
    document.querySelector('.authority-sidebar')?.classList.toggle('is-open');
    return;
  }
  if (target.matches('[data-geolocate]')) {
    const locationInput = document.querySelector('[name="location"]');
    if (!navigator.geolocation) {
      const message = document.querySelector('.form-message');
      if (message) message.textContent = lang() === 'ne' ? 'यो ब्राउजरमा स्थान उपलब्ध छैन।' : 'Location is not available in this browser.';
      return;
    }
    target.disabled = true;
    navigator.geolocation.getCurrentPosition((position) => {
      locationInput.value = `${position.coords.latitude.toFixed(5)}, ${position.coords.longitude.toFixed(5)}`;
      target.disabled = false;
    }, (error) => {
      console.error('Unable to access the current location:', error);
      const message = document.querySelector('.form-message');
      if (message) message.textContent = lang() === 'ne' ? 'स्थान प्राप्त गर्न सकिएन। अनुमति जाँचेर फेरि प्रयास गर्नुहोस्।' : 'Could not get your location. Check permission and try again.';
      target.disabled = false;
    }, { timeout: 10000 });
    return;
  }
  if (target.matches('[data-signout]')) {
    localStorage.removeItem(USER_KEY);
    location.href = href('login');
    return;
  }
  if (target.matches('[data-retry]')) {
    target.closest('[data-api-list], [data-api-detail]')?.removeAttribute('data-loaded');
    const parent = target.closest('[data-api-list], [data-api-detail]');
    if (parent) {
      parent.innerHTML = state('loading', 'Loading updates', 'अपडेट लोड हुँदै', 'Connecting to the service…', 'सेवामा जोडिँदै…');
      loadApiContent();
    } else location.reload();
  }
});

document.addEventListener('change', (event) => {
  if (event.target.matches('[data-language-select]')) {
    localStorage.setItem(LANGUAGE_KEY, event.target.value);
    location.reload();
  }
  if (event.target.matches('input[type="file"]')) {
    const file = event.target.files?.[0];
    const name = event.target.closest('.upload-zone')?.querySelector('strong');
    if (name && file) name.textContent = file.name;
  }
});

document.addEventListener('submit', async (event) => {
  const form = event.target.closest('form[data-form]');
  if (!form) return;
  event.preventDefault();
  const message = form.querySelector('.form-message');
  if (message) message.textContent = '';
  const values = new FormData(form);
  const kind = form.dataset.form;
  if (kind === 'login' || kind === 'signup') {
    if (kind === 'signup' && values.get('password') !== values.get('confirmPassword')) {
      if (message) message.textContent = lang() === 'ne' ? 'पासवर्डहरू मेल खाएनन्।' : 'The passwords do not match.';
      return;
    }
    if (kind === 'signup' && String(values.get('password')).length < 8) {
      if (message) message.textContent = lang() === 'ne' ? 'पासवर्ड कम्तीमा ८ अक्षरको हुनुपर्छ।' : 'Use a password with at least 8 characters.';
      return;
    }
    const role = kind === 'login' ? String(values.get('role')) : form.dataset.role;
    const account = { name: String(values.get('name') || String(values.get('email')).split('@')[0]), email: String(values.get('email')), phone: String(values.get('phone') || ''), role };
    if (values.get('organization')) account.organization = String(values.get('organization'));
    localStorage.setItem(USER_KEY, JSON.stringify(account));
    location.href = href(role === 'authority' ? 'dashboard' : 'citizen-home');
    return;
  }
  if (kind === 'profile') {
    const updated = { ...(getUser() || {}), name: String(values.get('name')), email: String(values.get('email')), phone: String(values.get('phone')), ...(values.get('organization') ? { organization: String(values.get('organization')) } : {}) };
    localStorage.setItem(USER_KEY, JSON.stringify(updated));
    if (message) message.textContent = lang() === 'ne' ? 'प्रोफाइल सुरक्षित भयो।' : 'Your profile has been saved on this device.';
    return;
  }
  if (kind === 'report') {
    const submit = form.querySelector('[type="submit"]');
    submit.disabled = true;
    try {
      await fetchJson('/api/reports', { method: 'POST', body: values });
      form.reset();
      if (message) message.textContent = lang() === 'ne' ? 'रिपोर्ट प्राप्त भयो। जानकारी दिनुभएकोमा धन्यवाद।' : 'Your report was received. Thank you for letting us know.';
    } catch (error) {
      console.error('Unable to submit incident report:', error);
      if (message) message.textContent = `${lang() === 'ne' ? 'रिपोर्ट पठाउन सकिएन।' : 'Could not send your report.'} ${error.message}`;
    } finally {
      submit.disabled = false;
    }
  }
});

document.addEventListener('change', (event) => {
  if (event.target.matches('[data-filter-status]')) {
    const container = event.target.closest('.list-page')?.querySelector('[data-api-list]');
    if (container) {
      const endpoint = container.dataset.apiList;
      fetchJson(apiPath(endpoint)).then((data) => renderList(container, apiRows(data), endpoint)).catch((error) => {
        console.error(`Unable to filter ${endpoint}:`, error);
        container.innerHTML = failureState(error, endpoint);
      });
    }
  }
});

render();
