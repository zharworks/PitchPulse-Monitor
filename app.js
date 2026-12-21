(() => {
  'use strict';

  const PYODIDE_CDN = 'https://cdn.jsdelivr.net/pyodide/v0.26.4/full/pyodide.js';
  const PYODIDE_INDEX_URL = 'https://cdn.jsdelivr.net/pyodide/v0.26.4/full/';
  const PY_ENGINE_URL = './pitchpulse_engine.py';

  let pyodide = null;
  let pollTimer = null;
  let isInitializing = false;
  let isSyncing = false;
  let standingsReqId = 0;
  let clubsReqId = 0;
  let drawerReqId = 0;
  let toastTimer = null;

  const state = {
    leagues: [],
    activeLeague: 'all',
    activeTab: 'matches',
    matches: [],
    standingsRows: [],
    standingsSort: { key: 'pos', dir: 'asc' },
    clubs: [],
    search: '',
    matchStatus: 'all',
    mode: 'loading',
    drawerPos: 'ALL',
    drawerClub: null,
  };

  const el = {
    liveStatusBadge: document.getElementById('liveStatusBadge'),
    clockWib: document.getElementById('clockWib'),
    pyBanner: document.getElementById('pyBanner'),
    pyBannerText: document.getElementById('pyBannerText'),
    pyRetryBtn: document.getElementById('pyRetryBtn'),
    exportJsonBtn: document.getElementById('exportJsonBtn'),
    syncBtn: document.getElementById('syncBtn'),
    themeToggle: document.getElementById('themeToggle'),
    leagueNav: document.getElementById('leagueNav'),
    kpiLeagues: document.getElementById('kpiLeagues'),
    kpiLive: document.getElementById('kpiLive'),
    kpiClubs: document.getElementById('kpiClubs'),
    kpiSource: document.getElementById('kpiSource'),
    globalSearch: document.getElementById('globalSearch'),
    matchStatusFilter: document.getElementById('matchStatusFilter'),
    matchesBanner: document.getElementById('matchesBanner'),
    matchesGrid: document.getElementById('matchesGrid'),
    standingsMeta: document.getElementById('standingsMeta'),
    standingsBody: document.getElementById('standingsBody'),
    clubsCountLabel: document.getElementById('clubsCountLabel'),
    clubsGrid: document.getElementById('clubsGrid'),
    predHomeSelect: document.getElementById('predHomeSelect'),
    predAwaySelect: document.getElementById('predAwaySelect'),
    predRunBtn: document.getElementById('predRunBtn'),
    predResult: document.getElementById('predResult'),
    clubDrawerBackdrop: document.getElementById('clubDrawerBackdrop'),
    drawerCloseBtn: document.getElementById('drawerCloseBtn'),
    drawerBadge: document.getElementById('drawerBadge'),
    drawerClubName: document.getElementById('drawerClubName'),
    drawerClubMeta: document.getElementById('drawerClubMeta'),
    drawerBody: document.getElementById('drawerBody'),
    toast: document.getElementById('toast'),
  };

  function safeGet(k, fallback) {
    try {
      const v = localStorage.getItem(k);
      return v !== null ? v : fallback;
    } catch {
      return fallback;
    }
  }

  function safeSet(k, v) {
    try {
      localStorage.setItem(k, v);
    } catch {
      /* abaikan error kuota / private mode */
    }
  }

  function esc(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function showToast(msg) {
    el.toast.textContent = msg;
    el.toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.toast.classList.remove('show'), 2800);
  }

  function makeFallbackSvg(name) {
    const words = String(name || 'FC').trim().split(/[\s\-_/]+/).filter(Boolean);
    const raw = (words.length === 1 ? words[0].slice(0, 3) : words.map((w) => w[0]).join('').slice(0, 3)).toUpperCase() || 'FC';
    const label = esc(raw);
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96" width="96" height="96"><path d="M48 6 L84 20 V48 C84 70 67 84 48 91 C29 84 12 70 12 48 V20 Z" fill="#1e293b" stroke="#e2e8f0" stroke-width="4"/><text x="48" y="56" text-anchor="middle" fill="#fff" font-family="system-ui,sans-serif" font-size="24" font-weight="800">${label}</text></svg>`;
    return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
  }

  window.__ppBadge = makeFallbackSvg;

  function imgFallbackAttr(name) {
    return `data-fb="${esc(name)}" onerror="this.onerror=null;this.src=window.__ppBadge(this.dataset.fb);"`;
  }

  function updateClock() {
    try {
      const now = new Date().toLocaleTimeString('id-ID', {
        timeZone: 'Asia/Jakarta',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      });
      el.clockWib.textContent = `${now.replace(/\./g, ':')} WIB`;
    } catch {
      el.clockWib.textContent = `${new Date().toTimeString().slice(0, 8)} WIB`;
    }
  }

  function setStatus(mode, label, sourceText) {
    state.mode = mode;
    const cls = mode === 'live' ? 'status-live' : mode === 'loading' ? 'status-loading' : 'status-seed';
    el.liveStatusBadge.className = `status-pill ${cls}`;
    el.liveStatusBadge.innerHTML = `<span class="pulse-dot"></span> ${esc(label)}`;
    if (sourceText) el.kpiSource.textContent = sourceText;
  }

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const existing = document.querySelector(`script[src="${src}"]`);
      if (existing && typeof window.loadPyodide === 'function') {
        resolve();
        return;
      }
      if (existing) existing.remove();
      const s = document.createElement('script');
      s.src = src;
      s.async = true;
      s.onload = resolve;
      s.onerror = () => {
        s.remove();
        reject(new Error('Gagal mengunduh pyodide.js dari CDN.'));
      };
      document.head.appendChild(s);
    });
  }

  function callPyJson(expr, vars = {}) {
    const keys = Object.keys(vars);
    for (const k of keys) pyodide.globals.set(k, vars[k]);
    try {
      return JSON.parse(pyodide.runPython(expr));
    } finally {
      for (const k of keys) {
        try { pyodide.globals.delete(k); } catch { /* abaikan */ }
      }
    }
  }

  async function fetchTextWithTimeout(url, timeoutMs = 5500) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const res = await fetch(url, { signal: ctrl.signal });
      if (!res.ok) return null;
      return await res.text();
    } catch {
      return null;
    } finally {
      clearTimeout(timer);
    }
  }

  function updateKpiLive() {
    el.kpiLive.textContent = state.matches.filter((m) => m.status === 'LIVE').length;
  }

  function renderLeagues() {
    const data = callPyJson('py_get_leagues()');
    state.leagues = data.leagues || [];
    el.kpiLeagues.textContent = state.leagues.length;

    const pills = [
      `<button class="league-pill${state.activeLeague === 'all' ? ' active' : ''}" data-league="all" type="button" role="tab" aria-selected="${state.activeLeague === 'all'}">Semua Liga</button>`,
      ...state.leagues.map(
        (lg) => `<button class="league-pill${state.activeLeague === lg.id ? ' active' : ''}" data-league="${esc(lg.id)}" type="button" role="tab" aria-selected="${state.activeLeague === lg.id}">
          <img src="${esc(lg.asset)}" alt="" />${esc(lg.short)}
        </button>`
      ),
    ];
    el.leagueNav.innerHTML = pills.join('');
    el.leagueNav.querySelectorAll('.league-pill').forEach((btn) => {
      btn.addEventListener('click', () => selectLeague(btn.dataset.league));
    });
  }

  async function selectLeague(leagueId) {
    state.activeLeague = leagueId;
    el.leagueNav.querySelectorAll('.league-pill').forEach((b) => {
      const active = b.dataset.league === leagueId;
      b.classList.toggle('active', active);
      b.setAttribute('aria-selected', String(active));
    });
    if (!pyodide) return;
    renderMatches();
    if (state.activeTab === 'standings') await loadStandings();
    if (state.activeTab === 'clubs') await loadClubs();
  }

  function switchTab(tab) {
    state.activeTab = tab;
    document.querySelectorAll('.nav-tab').forEach((b) => {
      const active = b.dataset.tab === tab;
      b.classList.toggle('active', active);
      b.setAttribute('aria-selected', String(active));
    });
    document.querySelectorAll('.tab-view').forEach((v) => {
      const active = v.id === `view-${tab}`;
      v.hidden = !active;
      v.classList.toggle('active', active);
    });
    if (!pyodide) return;
    if (tab === 'matches') renderMatches();
    if (tab === 'standings') loadStandings();
    if (tab === 'clubs') loadClubs();
    if (tab === 'predict') populatePredictor();
  }

  async function syncLiveScoreboard() {
    if (!pyodide || isSyncing) return;
    isSyncing = true;
    try {
      await Promise.all(
        state.leagues.map(async (lg) => {
          const text = await fetchTextWithTimeout(`https://site.api.espn.com/apis/site/v2/sports/soccer/${lg.slug}/scoreboard`);
          if (text) callPyJson('py_ingest_espn_scoreboard(_lid, _raw)', { _lid: lg.id, _raw: text });
        })
      );
      const payload = callPyJson('py_get_scoreboard("all")');
      state.matches = payload.matches || [];
      updateKpiLive();
      if (payload.mode === 'live') {
        setStatus('live', 'PYODIDE + LIVE', 'ESPN + Pyodide');
      } else {
        setStatus('seed', 'PYODIDE + SEED', 'Seed 2026-27');
      }
      if (state.activeTab === 'matches') renderMatches();
    } finally {
      isSyncing = false;
    }
  }

  function renderMatches() {
    const q = state.search.trim().toLowerCase();
    const list = state.matches.filter((m) => {
      if (state.activeLeague !== 'all' && m.leagueId !== state.activeLeague) return false;
      if (state.matchStatus !== 'all' && m.status !== state.matchStatus) return false;
      if (q && !`${m.home} ${m.away} ${m.venue} ${m.leagueShort}`.toLowerCase().includes(q)) return false;
      return true;
    });

    updateKpiLive();

    if (state.mode === 'seed') {
      el.matchesBanner.hidden = false;
      el.matchesBanner.textContent = 'API ESPN tidak tersedia di jaringan/CORS browser saat ini. Menampilkan data seed musim 2026-27 dari Python (Pyodide).';
    } else {
      el.matchesBanner.hidden = true;
    }

    if (!list.length) {
      el.matchesGrid.innerHTML = `<div class="empty-box">Tidak ada pertandingan yang cocok dengan filter saat ini.</div>`;
      return;
    }

    el.matchesGrid.innerHTML = list.map((m) => {
      const hScore = m.status === 'NOT_STARTED' ? '-' : esc(m.homeScore);
      const aScore = m.status === 'NOT_STARTED' ? '-' : esc(m.awayScore);
      return `<article class="match-card${m.status === 'LIVE' ? ' is-live' : ''}">
        <div class="match-head">
          <span>${esc(m.leagueShort || m.leagueId.toUpperCase())}</span>
          <span class="match-status ${esc(m.status)}">${esc(m.clock)}</span>
        </div>
        <div class="match-teams">
          <div class="team-row" data-league="${esc(m.leagueId)}" data-club="${esc(m.homeId || m.home)}" data-name="${esc(m.home)}">
            <img src="${esc(m.homeLogo)}" alt="" ${imgFallbackAttr(m.home)} />
            <span class="team-name">${esc(m.home)}</span>
            <span class="team-score">${hScore}</span>
          </div>
          <div class="team-row" data-league="${esc(m.leagueId)}" data-club="${esc(m.awayId || m.away)}" data-name="${esc(m.away)}">
            <img src="${esc(m.awayLogo)}" alt="" ${imgFallbackAttr(m.away)} />
            <span class="team-name">${esc(m.away)}</span>
            <span class="team-score">${aScore}</span>
          </div>
        </div>
        <div class="match-foot">
          <span>${esc(m.venue || '-')}</span>
          <span>${esc(m.source || '')}</span>
        </div>
      </article>`;
    }).join('');

    el.matchesGrid.querySelectorAll('.team-row').forEach((row) => {
      row.addEventListener('click', () => openClubDrawer(row.dataset.league, row.dataset.club, row.dataset.name));
    });
  }

  async function loadStandings() {
    const reqId = ++standingsReqId;
    const lid = state.activeLeague === 'all' ? 'epl' : state.activeLeague;
    const lg = state.leagues.find((x) => x.id === lid);
    const seedData = callPyJson('py_get_standings(_lid)', { _lid: lid });
    state.standingsRows = seedData.rows || [];
    el.standingsMeta.textContent = `${seedData.league.name} (${seedData.league.season}) — ${seedData.source}`;
    renderStandingsRows();

    if (!lg) return;
    const raw = await fetchTextWithTimeout(`https://site.web.api.espn.com/apis/v2/sports/soccer/${lg.slug}/standings`);
    if (raw && reqId === standingsReqId) {
      callPyJson('py_ingest_espn_standings(_lid, _raw)', { _lid: lid, _raw: raw });
      const liveData = callPyJson('py_get_standings(_lid)', { _lid: lid });
      state.standingsRows = liveData.rows || [];
      el.standingsMeta.textContent = `${liveData.league.name} (${liveData.league.season}) — ${liveData.source}`;
      renderStandingsRows();
    }
  }

  function updateSortHeaders() {
    const { key, dir } = state.standingsSort;
    document.querySelectorAll('.sort-th').forEach((th) => {
      const active = th.dataset.sort === key;
      th.classList.toggle('sort-active', active);
      th.setAttribute('data-dir', active ? dir : '');
      th.setAttribute('aria-sort', active ? (dir === 'asc' ? 'ascending' : 'descending') : 'none');
    });
  }

  function renderStandingsRows() {
    updateSortHeaders();
    const { key, dir } = state.standingsSort;
    const q = state.search.trim().toLowerCase();
    const rows = state.standingsRows
      .filter((r) => !q || r.club.toLowerCase().includes(q))
      .slice()
      .sort((a, b) => {
        const va = a[key];
        const vb = b[key];
        if (typeof va === 'string' || typeof vb === 'string') {
          const cmp = String(va ?? '').localeCompare(String(vb ?? ''), 'id');
          return dir === 'asc' ? cmp : -cmp;
        }
        return dir === 'asc' ? (va ?? 0) - (vb ?? 0) : (vb ?? 0) - (va ?? 0);
      });

    if (!rows.length) {
      el.standingsBody.innerHTML = `<tr><td colspan="10" style="text-align:center;color:var(--muted);">Belum ada data klasemen untuk kompetisi ini (menunggu data live ESPN).</td></tr>`;
      return;
    }

    const lid = state.activeLeague === 'all' ? 'epl' : state.activeLeague;
    el.standingsBody.innerHTML = rows.map((r) => {
      const zClass = r.zone ? `zone-${r.zone}` : '';
      return `<tr class="stand-row ${esc(zClass)}" data-league="${esc(lid)}" data-club="${esc(r.clubId)}" data-name="${esc(r.club)}">
        <td>${esc(r.pos)}</td>
        <td>
          <div class="club-cell">
            <img src="${esc(r.logo)}" alt="" ${imgFallbackAttr(r.club)} />
            <span>${esc(r.club)}</span>
          </div>
        </td>
        <td class="num">${esc(r.played)}</td>
        <td class="num">${esc(r.w)}</td>
        <td class="num">${esc(r.d)}</td>
        <td class="num">${esc(r.l)}</td>
        <td class="num">${esc(r.gf)}</td>
        <td class="num">${esc(r.ga)}</td>
        <td class="num">${r.gd > 0 ? '+' : ''}${esc(r.gd)}</td>
        <td class="num"><strong>${esc(r.pts)}</strong></td>
      </tr>`;
    }).join('');

    el.standingsBody.querySelectorAll('.stand-row').forEach((tr) => {
      tr.addEventListener('click', () => openClubDrawer(tr.dataset.league, tr.dataset.club, tr.dataset.name));
    });
  }

  async function loadClubs() {
    const reqId = ++clubsReqId;
    const seed = callPyJson('py_get_teams(_lid)', { _lid: state.activeLeague });
    state.clubs = seed.clubs || [];
    el.kpiClubs.textContent = state.clubs.length;
    renderClubs();
    populatePredictor();

    const targets = state.activeLeague === 'all'
      ? state.leagues
      : state.leagues.filter((x) => x.id === state.activeLeague);

    await Promise.all(
      targets.map(async (lg) => {
        const raw = await fetchTextWithTimeout(`https://site.api.espn.com/apis/site/v2/sports/soccer/${lg.slug}/teams?limit=50`);
        if (raw) callPyJson('py_ingest_espn_teams(_lid, _raw)', { _lid: lg.id, _raw: raw });
      })
    );

    if (reqId !== clubsReqId) return;
    const updated = callPyJson('py_get_teams(_lid)', { _lid: state.activeLeague });
    state.clubs = updated.clubs || [];
    el.kpiClubs.textContent = state.clubs.length;
    renderClubs();
    populatePredictor();
  }

  function renderClubs() {
    const q = state.search.trim().toLowerCase();
    const list = state.clubs.filter((c) => !q || `${c.name} ${c.stadium} ${c.manager} ${c.leagueName}`.toLowerCase().includes(q));
    el.clubsCountLabel.textContent = `Menampilkan ${list.length} klub (klik kartu untuk profil, staf & skuad)`;

    if (!list.length) {
      el.clubsGrid.innerHTML = `<div class="empty-box">Klub tidak ditemukan.</div>`;
      return;
    }

    el.clubsGrid.innerHTML = list.map((c) => `
      <article class="club-card" data-league="${esc(c.leagueId)}" data-club="${esc(c.id)}" data-name="${esc(c.name)}">
        <div class="club-card-top">
          <img src="${esc(c.logo)}" alt="" ${imgFallbackAttr(c.name)} />
          <div>
            <h3>${esc(c.name)}</h3>
            <div class="club-meta-line">${esc(c.leagueName)}</div>
          </div>
        </div>
        <div class="club-meta-line">${esc(c.stadium)} (${esc(c.capacity)})</div>
        <div class="club-card-foot">
          <span>${esc(c.manager)}</span>
          <span>Lihat Skuad &rarr;</span>
        </div>
      </article>
    `).join('');

    el.clubsGrid.querySelectorAll('.club-card').forEach((card) => {
      card.addEventListener('click', () => openClubDrawer(card.dataset.league, card.dataset.club, card.dataset.name));
    });
  }

  async function openClubDrawer(leagueId, clubId, fallbackName = '') {
    if (!pyodide) return;
    const reqId = ++drawerReqId;
    el.clubDrawerBackdrop.hidden = false;
    document.body.style.overflow = 'hidden';
    state.drawerPos = 'ALL';

    const showDetail = (club) => {
      state.drawerClub = club;
      el.drawerBadge.onerror = () => {
        el.drawerBadge.onerror = null;
        el.drawerBadge.src = makeFallbackSvg(club.name);
      };
      el.drawerBadge.src = club.logo;
      el.drawerClubName.textContent = club.name;
      el.drawerClubMeta.textContent = `${club.leagueName} • ${club.stadium} • Roster: ${club.rosterSource}`;
      renderDrawerContent();
    };

    try {
      const initial = callPyJson('py_get_club_detail(_lid, _cid, _fb)', {
        _lid: leagueId,
        _cid: String(clubId),
        _fb: String(fallbackName || ''),
      });
      showDetail(initial);

      const lg = state.leagues.find((x) => x.id === leagueId);
      if (lg && /^\d+$/.test(String(initial.id))) {
        const raw = await fetchTextWithTimeout(`https://site.api.espn.com/apis/site/v2/sports/soccer/${lg.slug}/teams/${encodeURIComponent(initial.id)}/roster`);
        if (raw && reqId === drawerReqId && !el.clubDrawerBackdrop.hidden) {
          callPyJson('py_ingest_espn_roster(_lid, _cid, _raw)', { _lid: leagueId, _cid: String(initial.id), _raw: raw });
          const refreshed = callPyJson('py_get_club_detail(_lid, _cid, _fb)', {
            _lid: leagueId,
            _cid: String(clubId),
            _fb: String(fallbackName || ''),
          });
          showDetail(refreshed);
        }
      }
    } catch (err) {
      el.drawerClubName.textContent = fallbackName || 'Detail Klub';
      el.drawerClubMeta.textContent = 'Gagal memuat data klub';
      el.drawerBody.innerHTML = `<div class="empty-box">Terjadi kesalahan: ${esc(err.message)}</div>`;
    }
  }

  function renderDrawerContent() {
    const club = state.drawerClub;
    if (!club) return;
    const totalP = Math.max(1, club.playerCount || 1);
    const pc = club.posCounts || { GK: 0, DF: 0, MF: 0, FW: 0 };

    const structHtml = (club.structure || []).map((s) => `
      <div class="struct-item"><span class="struct-role">${esc(s.role)}</span><strong>${esc(s.holder)}</strong></div>
    `).join('');

    const filteredPlayers = (club.players || []).filter((p) => state.drawerPos === 'ALL' || p.group === state.drawerPos);
    const playerRows = filteredPlayers.map((p) => `
      <tr>
        <td class="num">${esc(p.jersey)}</td>
        <td><strong>${esc(p.name)}</strong></td>
        <td class="num">${esc(p.pos)}</td>
        <td>${esc(p.dob)}</td>
        <td>${esc(p.from)}</td>
        <td class="num">${esc(p.contract)}</td>
        <td class="num">${p.apps !== null && p.apps !== undefined ? esc(p.apps) : '-'} / ${p.goals !== null && p.goals !== undefined ? esc(p.goals) : '-'}</td>
      </tr>
    `).join('');

    el.drawerBody.innerHTML = `
      <section>
        <h3>Profil Klub</h3>
        <div class="info-grid">
          <div class="info-box"><span>Stadion (Kapasitas)</span><strong>${esc(club.stadium)} (${esc(club.capacity)})</strong></div>
          <div class="info-box"><span>Manajer / Pelatih</span><strong>${esc(club.manager)}</strong></div>
          <div class="info-box"><span>Kapten</span><strong>${esc(club.captain)}</strong></div>
          <div class="info-box"><span>Apparel / Sponsor</span><strong>${esc(club.sponsor)}</strong></div>
        </div>
      </section>
      <section><h3>Struktur Manajemen &amp; Staf</h3><div class="struct-list">${structHtml}</div></section>
      <section>
        <h3>Distribusi Posisi Skuad (${club.playerCount} Pemain)</h3>
        <div class="pos-bars">
          ${['GK', 'DF', 'MF', 'FW'].map((g) => {
            const pct = Math.round(((pc[g] || 0) / totalP) * 100);
            return `<div class="pos-row"><span><strong>${g}</strong></span><div class="pos-track"><div class="pos-fill" style="width:${pct}%"></div></div><span>${pc[g] || 0}</span></div>`;
          }).join('')}
        </div>
      </section>
      <section>
        <h3>Daftar Pemain</h3>
        <div class="pos-filters">
          ${['ALL', 'GK', 'DF', 'MF', 'FW'].map((g) => `<button class="pos-chip${state.drawerPos === g ? ' active' : ''}" data-pos="${g}" type="button">${g}</button>`).join('')}
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th class="num">#</th><th>Pemain</th><th class="num">Pos</th><th>Tgl Lahir</th><th>Asal / Negara</th><th class="num">Kontrak</th><th class="num">M / G</th></tr></thead>
            <tbody>${playerRows || '<tr><td colspan="7" style="text-align:center;color:var(--muted);">Belum ada data pemain untuk klub ini (akan terisi otomatis saat roster live ESPN tersedia).</td></tr>'}</tbody>
          </table>
        </div>
      </section>
    `;

    el.drawerBody.querySelectorAll('.pos-chip').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.drawerPos = btn.dataset.pos;
        renderDrawerContent();
      });
    });
  }

  function closeDrawer() {
    drawerReqId++;
    el.clubDrawerBackdrop.hidden = true;
    document.body.style.overflow = '';
  }

  function populatePredictor() {
    const names = Array.from(new Set(
      state.clubs.map((c) => c.name).concat([
        'Arsenal', 'Manchester City', 'Liverpool', 'Chelsea',
        'Real Madrid', 'Barcelona', 'Inter Milan', 'Lazio',
        'Bayern Munich', 'Bayer Leverkusen', 'Paris Saint-Germain F.C.',
        'Dewa United Banten', 'Persija Jakarta', 'Persib Bandung',
      ])
    )).sort((a, b) => a.localeCompare(b, 'id'));
    const opts = names.map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
    if (!el.predHomeSelect.innerHTML || el.predHomeSelect.options.length !== names.length) {
      const prevH = el.predHomeSelect.value || 'Arsenal';
      const prevA = el.predAwaySelect.value || 'Manchester City';
      el.predHomeSelect.innerHTML = opts;
      el.predAwaySelect.innerHTML = opts;
      el.predHomeSelect.value = names.includes(prevH) ? prevH : names[0];
      el.predAwaySelect.value = names.includes(prevA) ? prevA : (names[1] || names[0]);
    }
  }

  function runPrediction() {
    if (!pyodide) return;
    try {
      const data = callPyJson('py_predict_poisson(_h, _a)', {
        _h: el.predHomeSelect.value,
        _a: el.predAwaySelect.value,
      });
      const p = data.prob;
      const heatRows = data.matrix.map((row, i) => `
        <tr><th>${i}</th>${row.map((val) => {
          const alpha = Math.min(0.85, val / 18);
          return `<td style="background:rgba(16,185,129,${alpha.toFixed(2)})">${val}%</td>`;
        }).join('')}</tr>
      `).join('');

      const fallbackTeams = [];
      if (data.home.source === 'fallback') fallbackTeams.push(data.home.name);
      if (data.away.source === 'fallback') fallbackTeams.push(data.away.name);
      const fallbackNote = fallbackTeams.length
        ? `<p class="pred-note">Catatan: ${esc(fallbackTeams.join(' & '))} belum ada di klasemen aktif, sehingga perhitungan memakai rata-rata gol default (att 1.45 / def 1.25).</p>`
        : '';

      const topScoreChips = (data.topScorelines || []).slice(0, 4).map((sc) =>
        `<span class="score-chip">${esc(sc.score)} (${sc.prob}%)</span>`
      ).join('');

      el.predResult.innerHTML = `
        ${fallbackNote}
        <div class="prob-bar">
          <div class="prob-h" style="width:${p.homeWin}%" title="${esc(data.home.name)} ${p.homeWin}%">${esc(data.home.name)} ${p.homeWin}%</div>
          <div class="prob-d" style="width:${p.draw}%" title="Seri ${p.draw}%">Seri ${p.draw}%</div>
          <div class="prob-a" style="width:${p.awayWin}%" title="${esc(data.away.name)} ${p.awayWin}%">${esc(data.away.name)} ${p.awayWin}%</div>
        </div>
        <div class="pred-cards">
          <div class="pred-stat"><span>xG Est. ${esc(data.home.name)}</span><strong>${data.home.xg}</strong></div>
          <div class="pred-stat"><span>xG Est. ${esc(data.away.name)}</span><strong>${data.away.xg}</strong></div>
          <div class="pred-stat"><span>Over 2.5 Gol</span><strong>${p.over25}%</strong></div>
          <div class="pred-stat"><span>Under 2.5 Gol</span><strong>${p.under25}%</strong></div>
          <div class="pred-stat"><span>BTTS (Kedua Tim Gol)</span><strong>${p.btts}%</strong></div>
          <div class="pred-stat"><span>Skor Paling Mungkin</span><strong>${esc(data.topScorelines[0].score)} (${data.topScorelines[0].prob}%)</strong></div>
        </div>
        <div>
          <h4>Top 4 Skor Terdekat</h4>
          <div class="top-scores">${topScoreChips}</div>
        </div>
        <div>
          <h4>Heatmap Probabilitas Skor (Baris: ${esc(data.home.name)} | Kolom: ${esc(data.away.name)})</h4>
          <table class="heatmap">
            <thead><tr><th>H\\A</th><th>0</th><th>1</th><th>2</th><th>3</th><th>4</th></tr></thead>
            <tbody>${heatRows}</tbody>
          </table>
        </div>
      `;
    } catch (err) {
      el.predResult.innerHTML = `<div class="empty-box">Gagal menghitung prediksi: ${esc(err.message)}</div>`;
    }
  }

  function exportSnapshotJson() {
    if (!pyodide) return;
    try {
      const content = pyodide.runPython('py_export_snapshot()');
      const blob = new Blob([content], { type: 'application/json;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'pitchpulse_snapshot.json';
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
      showToast('Snapshot JSON berhasil diekspor dari Pyodide.');
    } catch (err) {
      showToast(`Gagal ekspor JSON: ${err.message}`);
    }
  }

  async function initPyodideApp() {
    if (isInitializing) return;
    isInitializing = true;
    el.pyBanner.hidden = false;
    el.pyBanner.classList.remove('error');
    el.pyRetryBtn.hidden = true;
    el.pyBannerText.innerHTML = 'Sedang mengunduh runtime Python (Pyodide ±10 MB) dan memuat <code>pitchpulse_engine.py</code>...';
    setStatus('loading', 'Memuat Python...', 'Pyodide Init');

    try {
      if (!pyodide) {
        if (typeof window.loadPyodide !== 'function') {
          await loadScript(PYODIDE_CDN);
        }
        pyodide = await loadPyodide({ indexURL: PYODIDE_INDEX_URL });
      }
      const res = await fetch(PY_ENGINE_URL, { cache: 'no-store' });
      if (!res.ok) throw new Error(`Gagal memuat ${PY_ENGINE_URL} (HTTP ${res.status}).`);
      const engineCode = await res.text();
      pyodide.runPython(engineCode);
      const info = callPyJson('py_engine_info()');

      el.pyBanner.hidden = true;
      el.syncBtn.disabled = false;
      el.exportJsonBtn.disabled = false;
      el.predRunBtn.disabled = false;

      renderLeagues();
      state.matches = callPyJson('py_get_scoreboard("all")').matches || [];
      updateKpiLive();
      setStatus('seed', `PYODIDE ${info.python}`, 'Seed 2026-27');
      renderMatches();
      await loadClubs();
      await syncLiveScoreboard();

      if (pollTimer) clearInterval(pollTimer);
      pollTimer = setInterval(syncLiveScoreboard, 30000);
    } catch (err) {
      el.pyBanner.classList.add('error');
      el.pyRetryBtn.hidden = false;
      el.pyBannerText.textContent = `Pyodide gagal dimuat: ${err.message} (pastikan koneksi internet aktif dan folder diakses lewat GitHub Pages / HTTP server, bukan file://).`;
      setStatus('seed', 'PYODIDE ERROR', 'Offline');
    } finally {
      isInitializing = false;
    }
  }

  function bindEvents() {
    document.querySelectorAll('.nav-tab').forEach((btn) => {
      btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });
    el.globalSearch.addEventListener('input', (e) => {
      state.search = e.target.value;
      if (state.activeTab === 'matches') renderMatches();
      if (state.activeTab === 'standings') renderStandingsRows();
      if (state.activeTab === 'clubs') renderClubs();
    });
    el.matchStatusFilter.addEventListener('change', (e) => {
      state.matchStatus = e.target.value;
      renderMatches();
    });
    document.querySelectorAll('.sort-th').forEach((th) => {
      th.addEventListener('click', () => {
        const key = th.dataset.sort;
        state.standingsSort = state.standingsSort.key === key
          ? { key, dir: state.standingsSort.dir === 'asc' ? 'desc' : 'asc' }
          : { key, dir: key === 'pos' || key === 'club' ? 'asc' : 'desc' };
        renderStandingsRows();
      });
    });
    el.syncBtn.addEventListener('click', async () => {
      el.syncBtn.disabled = true;
      try {
        callPyJson('py_clear_live_cache()');
        await syncLiveScoreboard();
        if (state.activeTab === 'standings') await loadStandings();
        if (state.activeTab === 'clubs') await loadClubs();
        showToast(`Sinkronisasi selesai (${state.matches.length} laga, mode: ${state.mode}).`);
      } catch (err) {
        showToast(`Sinkronisasi gagal: ${err.message}`);
      } finally {
        el.syncBtn.disabled = false;
      }
    });
    el.exportJsonBtn.addEventListener('click', exportSnapshotJson);
    el.pyRetryBtn.addEventListener('click', initPyodideApp);
    el.themeToggle.addEventListener('click', () => {
      const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      document.documentElement.dataset.theme = next;
      safeSet('pp_theme', next);
    });
    el.predRunBtn.addEventListener('click', runPrediction);
    el.drawerCloseBtn.addEventListener('click', closeDrawer);
    el.clubDrawerBackdrop.addEventListener('click', (e) => {
      if (e.target === el.clubDrawerBackdrop) closeDrawer();
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !el.clubDrawerBackdrop.hidden) closeDrawer();
    });
  }

  document.documentElement.dataset.theme = safeGet('pp_theme', 'dark');
  bindEvents();
  updateClock();
  setInterval(updateClock, 1000);
  initPyodideApp();
})();
