(() => {
  'use strict';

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
    mode: 'connecting',
    drawerPos: 'ALL',
    drawerClub: null,
    sse: null,
    pollTimer: null,
  };

  const el = {
    liveStatusBadge: document.getElementById('liveStatusBadge'),
    clockWib: document.getElementById('clockWib'),
    downloadAssetsBtn: document.getElementById('downloadAssetsBtn'),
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

  let toastTimer = null;

  function safeGet(k, fallback) {
    try { const v = localStorage.getItem(k); return v !== null ? v : fallback; }
    catch { return fallback; }
  }
  function safeSet(k, v) {
    try { localStorage.setItem(k, v); } catch { /* ignore */ }
  }

  function esc(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function slugify(text) {
    return String(text || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'club';
  }

  function showToast(msg) {
    el.toast.textContent = msg;
    el.toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.toast.classList.remove('show'), 2400);
  }

  function imgFallbackAttr(name) {
    return `onerror="this.onerror=null;this.src='/assets/clubs/${esc(slugify(name))}.svg';"`;
  }

  function updateClock() {
    try {
      const now = new Date().toLocaleTimeString('id-ID', {
        timeZone: 'Asia/Jakarta', hour: '2-digit', minute: '2-digit', second: '2-digit',
      });
      el.clockWib.textContent = `${now.replace(/\./g, ':')} WIB`;
    } catch {
      el.clockWib.textContent = new Date().toTimeString().slice(0, 8) + ' WIB';
    }
  }

  function setStatus(mode, label) {
    state.mode = mode;
    el.liveStatusBadge.className = `status-pill ${mode === 'live' ? 'status-live' : 'status-seed'}`;
    el.liveStatusBadge.innerHTML = `<span class="pulse-dot"></span> ${esc(label)}`;
    el.kpiSource.textContent = mode === 'live' ? 'ESPN Live (SSE)' : 'Seed 2026-27';
  }

  async function apiGet(url) {
    const res = await fetch(url, { cache: 'no-store' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  async function loadLeagues() {
    const data = await apiGet('/api/leagues');
    state.leagues = data.leagues || [];
    el.kpiLeagues.textContent = state.leagues.length;

    const pills = [
      `<button class="league-pill active" data-league="all" type="button">Semua Liga</button>`,
      ...state.leagues.map(
        (lg) => `<button class="league-pill" data-league="${esc(lg.id)}" type="button">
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
      b.classList.toggle('active', b.dataset.league === leagueId);
    });
    renderMatches();
    if (state.activeTab === 'standings') await loadStandings();
    if (state.activeTab === 'clubs') await loadClubs();
  }

  function switchTab(tab) {
    state.activeTab = tab;
    document.querySelectorAll('.nav-tab').forEach((b) => b.classList.toggle('active', b.dataset.tab === tab));
    document.querySelectorAll('.tab-view').forEach((v) => (v.hidden = v.id !== `view-${tab}`));
    if (tab === 'matches') renderMatches();
    if (tab === 'standings') loadStandings();
    if (tab === 'clubs') loadClubs();
    if (tab === 'predict') populatePredictor();
  }

  function renderMatches() {
    const q = state.search.trim().toLowerCase();
    const list = state.matches.filter((m) => {
      if (state.activeLeague !== 'all' && m.leagueId !== state.activeLeague) return false;
      if (state.matchStatus !== 'all' && m.status !== state.matchStatus) return false;
      if (q && !`${m.home} ${m.away} ${m.venue} ${m.leagueShort}`.toLowerCase().includes(q)) return false;
      return true;
    });

    const liveTotal = state.matches.filter((m) => m.status === 'LIVE').length;
    el.kpiLive.textContent = liveTotal;

    if (state.mode === 'seed') {
      el.matchesBanner.hidden = false;
      el.matchesBanner.textContent = 'Koneksi API live sedang tidak tersedia/kosong. Menampilkan data seed musim 2026-27 sementara.';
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
          <div class="team-row" data-league="${esc(m.leagueId)}" data-club="${esc(m.homeId || m.home)}">
            <img src="${esc(m.homeLogo)}" alt="" ${imgFallbackAttr(m.home)} />
            <span class="team-name">${esc(m.home)}</span>
            <span class="team-score">${hScore}</span>
          </div>
          <div class="team-row" data-league="${esc(m.leagueId)}" data-club="${esc(m.awayId || m.away)}">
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
      row.addEventListener('click', () => openClubDrawer(row.dataset.league, row.dataset.club));
    });
  }

  async function loadStandings() {
    const lid = state.activeLeague === 'all' ? 'epl' : state.activeLeague;
    el.standingsMeta.textContent = 'Memuat klasemen...';
    try {
      const data = await apiGet(`/api/standings/${encodeURIComponent(lid)}`);
      state.standingsRows = data.rows || [];
      el.standingsMeta.textContent = `${data.league.name} (${data.league.season}) — ${data.source}`;
      renderStandingsRows();
    } catch (err) {
      el.standingsBody.innerHTML = `<tr><td colspan="10">Gagal memuat klasemen: ${esc(err.message)}</td></tr>`;
    }
  }

  function renderStandingsRows() {
    const { key, dir } = state.standingsSort;
    const q = state.search.trim().toLowerCase();
    const rows = state.standingsRows
      .filter((r) => !q || r.club.toLowerCase().includes(q))
      .slice()
      .sort((a, b) => {
        const av = a[key] ?? 0;
        const bv = b[key] ?? 0;
        return dir === 'asc' ? av - bv : bv - av;
      });

    if (!rows.length) {
      el.standingsBody.innerHTML = `<tr><td colspan="10" style="text-align:center;color:var(--muted);">Belum ada data klasemen untuk kompetisi ini.</td></tr>`;
      return;
    }

    const lid = state.activeLeague === 'all' ? 'epl' : state.activeLeague;
    el.standingsBody.innerHTML = rows.map((r) => {
      const zClass = r.zone ? `zone-${r.zone}` : '';
      return `<tr class="stand-row ${esc(zClass)}" data-league="${esc(lid)}" data-club="${esc(r.clubId)}">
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
      tr.addEventListener('click', () => openClubDrawer(tr.dataset.league, tr.dataset.club));
    });
  }

  async function loadClubs() {
    el.clubsCountLabel.textContent = 'Memuat daftar klub...';
    const data = await apiGet(`/api/teams?league=${encodeURIComponent(state.activeLeague)}`);
    state.clubs = data.clubs || [];
    el.kpiClubs.textContent = state.clubs.length;
    renderClubs();
    populatePredictor();
  }

  function renderClubs() {
    const q = state.search.trim().toLowerCase();
    const list = state.clubs.filter((c) => {
      if (!q) return true;
      return `${c.name} ${c.stadium} ${c.manager} ${c.leagueName}`.toLowerCase().includes(q);
    });
    el.clubsCountLabel.textContent = `Menampilkan ${list.length} klub (klik kartu untuk info stadion, struktur staf & daftar pemain)`;

    if (!list.length) {
      el.clubsGrid.innerHTML = `<div class="empty-box">Klub tidak ditemukan.</div>`;
      return;
    }

    el.clubsGrid.innerHTML = list.map((c) => `
      <article class="club-card" data-league="${esc(c.leagueId)}" data-club="${esc(c.id)}">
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
      card.addEventListener('click', () => openClubDrawer(card.dataset.league, card.dataset.club));
    });
  }

  async function openClubDrawer(leagueId, clubId) {
    el.clubDrawerBackdrop.hidden = false;
    document.body.style.overflow = 'hidden';
    el.drawerClubName.textContent = 'Memuat profil klub...';
    el.drawerClubMeta.textContent = '';
    el.drawerBody.innerHTML = `<div class="empty-box">Menarik struktur &amp; daftar pemain...</div>`;
    state.drawerPos = 'ALL';

    try {
      const club = await apiGet(`/api/club/${encodeURIComponent(leagueId)}/${encodeURIComponent(clubId)}`);
      state.drawerClub = club;
      el.drawerBadge.src = club.logo;
      el.drawerBadge.onerror = () => { el.drawerBadge.onerror = null; el.drawerBadge.src = `/assets/clubs/${slugify(club.name)}.svg`; };
      el.drawerClubName.textContent = club.name;
      el.drawerClubMeta.textContent = `${club.leagueName} • ${club.stadium} • Roster: ${club.rosterSource}`;
      renderDrawerContent();
    } catch (err) {
      el.drawerBody.innerHTML = `<div class="empty-box">Gagal memuat data klub: ${esc(err.message)}</div>`;
    }
  }

  function renderDrawerContent() {
    const club = state.drawerClub;
    if (!club) return;
    const totalP = Math.max(1, club.playerCount || 1);
    const pc = club.posCounts || { GK: 0, DF: 0, MF: 0, FW: 0 };

    const structHtml = (club.structure || []).map((s) => `
      <div class="struct-item">
        <span class="struct-role">${esc(s.role)}</span>
        <strong>${esc(s.holder)}</strong>
      </div>
    `).join('');

    const filteredPlayers = (club.players || []).filter(
      (p) => state.drawerPos === 'ALL' || p.group === state.drawerPos
    );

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

      <section>
        <h3>Struktur Manajemen &amp; Staf</h3>
        <div class="struct-list">${structHtml}</div>
      </section>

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
          ${['ALL', 'GK', 'DF', 'MF', 'FW'].map((g) =>
            `<button class="pos-chip${state.drawerPos === g ? ' active' : ''}" data-pos="${g}" type="button">${g}</button>`
          ).join('')}
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr><th class="num">#</th><th>Pemain</th><th class="num">Pos</th><th>Tgl Lahir</th><th>Asal / Negara</th><th class="num">Kontrak</th><th class="num">M / G</th></tr>
            </thead>
            <tbody>${playerRows || '<tr><td colspan="7" style="text-align:center;color:var(--muted);">Belum ada data pemain dari API untuk klub ini.</td></tr>'}</tbody>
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
    )).sort();
    const opts = names.map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
    if (!el.predHomeSelect.innerHTML || el.predHomeSelect.options.length < names.length) {
      const prevH = el.predHomeSelect.value || 'Arsenal';
      const prevA = el.predAwaySelect.value || 'Manchester City';
      el.predHomeSelect.innerHTML = opts;
      el.predAwaySelect.innerHTML = opts;
      el.predHomeSelect.value = names.includes(prevH) ? prevH : names[0];
      el.predAwaySelect.value = names.includes(prevA) ? prevA : (names[1] || names[0]);
    }
  }

  async function runPrediction() {
    const h = el.predHomeSelect.value;
    const a = el.predAwaySelect.value;
    el.predResult.innerHTML = `<div class="empty-box">Menghitung distribusi Poisson...</div>`;
    try {
      const data = await apiGet(`/api/predict?home=${encodeURIComponent(h)}&away=${encodeURIComponent(a)}`);
      const p = data.prob;
      const heatRows = data.matrix.map((row, i) => `
        <tr><th>${i}</th>${row.map((val) => {
          const alpha = Math.min(0.85, val / 18);
          return `<td style="background:rgba(16,185,129,${alpha.toFixed(2)})">${val}%</td>`;
        }).join('')}</tr>
      `).join('');

      el.predResult.innerHTML = `
        <div class="prob-bar">
          <div class="prob-h" style="width:${p.homeWin}%">${esc(data.home.name)} ${p.homeWin}%</div>
          <div class="prob-d" style="width:${p.draw}%">Seri ${p.draw}%</div>
          <div class="prob-a" style="width:${p.awayWin}%">${esc(data.away.name)} ${p.awayWin}%</div>
        </div>
        <div class="pred-cards">
          <div class="pred-stat"><span>xG Est. ${esc(data.home.name)}</span><strong>${data.home.xg}</strong></div>
          <div class="pred-stat"><span>xG Est. ${esc(data.away.name)}</span><strong>${data.away.xg}</strong></div>
          <div class="pred-stat"><span>Over 2.5 Gol</span><strong>${p.over25}%</strong></div>
          <div class="pred-stat"><span>BTTS (Kedua Tim Gol)</span><strong>${p.btts}%</strong></div>
          <div class="pred-stat"><span>Skor Paling Mungkin</span><strong>${esc(data.topScorelines[0].score)} (${data.topScorelines[0].prob}%)</strong></div>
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

  function applyLivePayload(payload) {
    state.matches = payload.matches || [];
    setStatus(payload.mode === 'live' ? 'live' : 'seed', payload.mode === 'live' ? 'LIVE SSE' : 'SEED 2026-27');
    if (state.activeTab === 'matches') renderMatches();
  }

  function startRealtimeStream() {
    if (state.sse) state.sse.close();
    try {
      const es = new EventSource('/api/stream');
      es.addEventListener('live', (e) => applyLivePayload(JSON.parse(e.data)));
      es.onerror = () => {
        es.close();
        if (!state.pollTimer) {
          state.pollTimer = setInterval(async () => {
            try { applyLivePayload(await apiGet('/api/live?league=all')); } catch { /* ignore */ }
          }, 25000);
        }
      };
      state.sse = es;
    } catch {
      state.pollTimer = setInterval(async () => {
        try { applyLivePayload(await apiGet('/api/live?league=all')); } catch { /* ignore */ }
      }, 25000);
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
        if (state.standingsSort.key === key) {
          state.standingsSort.dir = state.standingsSort.dir === 'asc' ? 'desc' : 'asc';
        } else {
          state.standingsSort = { key, dir: key === 'pos' ? 'asc' : 'desc' };
        }
        renderStandingsRows();
      });
    });

    el.syncBtn.addEventListener('click', async () => {
      el.syncBtn.disabled = true;
      try {
        const res = await fetch('/api/sync', { method: 'POST' });
        const data = await res.json();
        applyLivePayload(await apiGet('/api/live?league=all'));
        showToast(`Sinkronisasi selesai (${data.matches} laga, mode: ${data.mode})`);
      } catch (err) {
        showToast(`Sync gagal: ${err.message}`);
      } finally {
        el.syncBtn.disabled = false;
      }
    });

    el.downloadAssetsBtn.addEventListener('click', async () => {
      el.downloadAssetsBtn.disabled = true;
      showToast('Mengunduh aset logo PNG/SVG ke folder assets/...');
      try {
        const res = await fetch('/api/download-assets', { method: 'POST' });
        const data = await res.json();
        showToast(`Aset tersimpan: ${data.leagues_svg} liga SVG, ${data.clubs_png} klub PNG`);
      } catch (err) {
        showToast(`Gagal unduh aset: ${err.message}`);
      } finally {
        el.downloadAssetsBtn.disabled = false;
      }
    });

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

  async function init() {
    document.documentElement.dataset.theme = safeGet('pp_theme', 'dark');
    bindEvents();
    updateClock();
    setInterval(updateClock, 1000);
    await loadLeagues();
    try { applyLivePayload(await apiGet('/api/live?league=all')); } catch { setStatus('seed', 'SEED 2026-27'); }
    loadClubs();
    startRealtimeStream();
  }

  init();
})();
