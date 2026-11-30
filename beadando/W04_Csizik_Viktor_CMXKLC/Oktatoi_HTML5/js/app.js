/*
 * MeetingNotes HTML5 kliens – magyar, keretrendszer nélküli böngészős alkalmazás.
 * A HTTP-kérések KIZÁRÓLAG a külön futó MeetingNotesAPI /api végpontjaira mennek.
 * A program nem tárolja sem az OmegaAI egyetlen X-Api-Key titkát, sem a böngészőben megadott
 * X-Meeting-Key-t. A felhasználói belépés SQLite / ASP.NET Core Identity alapján
 * működik, és a backend HttpOnly sütis munkamenetet ad.
 */
(() => {
  'use strict';
  // Az API címe a külön config.js fájlból jön, nem a weboldal címéből.
  const rawApiOrigin = String(window.MeetingNotesConfig?.apiBaseUrl || '').trim().replace(/\/+$/, '');
  if (!/^https?:\/\/[^/]+$/i.test(rawApiOrigin)) {
    document.addEventListener('DOMContentLoaded', () => {
      document.body.textContent = 'Hibás API-cím: ellenőrizd a js/config.js fájlt.';
    });
    return;
  }
  // Böngészős biztonság: HTTPS-es weboldal nem tölthet be HTTP-s API-t.
  if (location.protocol === 'https:' && !rawApiOrigin.startsWith('https://')) {
    document.addEventListener('DOMContentLoaded', () => {
      document.body.textContent = 'HTTPS weboldalhoz HTTPS API-címet kell beállítani a js/config.js fájlban.';
    });
    return;
  }
  const RELEASE = 'v1.7.4-rc2-single-key-ui3';
  const apiBase = `${rawApiOrigin}/api`;
  const apiUrl = path => `${apiBase}${path}`;
  const $ = id => document.getElementById(id);
  const all = selector => [...document.querySelectorAll(selector)];
  const icon = name => `<svg aria-hidden="true"><use href="#i-${name}"></use></svg>`;
  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const dateTime = value => { try {
    if (!value)return '—'; const d=new Date(value);
    if(Number.isNaN(d.getTime()))return String(value);
    return `${d.getFullYear()}.${String(d.getMonth()+1).padStart(2,'0')}.${String(d.getDate()).padStart(2,'0')} ${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`;
  }catch{return String(value || '—');} };
  const prettySize = value => value < 1048576 ? `${(value / 1024).toFixed(0)} KB` : `${(value / 1048576).toFixed(1)} MB`;
  const pad = value => String(value).padStart(2,'0');
  const fmtSeconds = sec => Number.isFinite(Number(sec)) ? `${pad(Math.floor(sec/3600))}:${pad(Math.floor(sec%3600/60))}:${pad(Math.floor(sec%60))}`.replace(/^00:/,'') : '—';
  const localStorageSafe = {
    get(key) { try { return localStorage.getItem(key); } catch { return null; } },
    set(key, value) { try { localStorage.setItem(key, value); } catch { /* privát módban is működik a felület */ } }
  };
  const state = {
    session: null, view: 'dashboard', currentJob: null, currentJobId: null,
    lastSegments: [], transcript: '', summary: '', suggestions: {}, approvedNames: {},
    people: [], selectedPersonId: null, chosenMeetingFile: null, recordedSampleFile: null,
    recorder: null, recordTarget: null, mediaStream: null, audioContext: null, analyser: null,
    animationId: 0, recordSeconds: 0, recordTimerId: null,
    pollTimer: null, stream: null, matchingFor: null, enrollmentPoll: null,
    recent: [], refreshTimer: null, processingResultFor: null,
    clipAudio:null, clipUrl:null, voiceConsent:false, autoEnrollTimer:null,
    status: { omega: false, queue: null, device: null }
  };
  const titles = {dashboard:'Áttekintés', new:'Új megbeszélés', results:'Átiratok és összesítők', people:'Beszélőprofilok', system:'Rendszerállapot'};

  function toast(message, kind = 'success') {
    const el = document.createElement('div');
    el.className = `toast ${kind === 'error' ? 'error' : kind === 'warning' ? 'warning' : ''}`;
    el.textContent = message;
    $('toastContainer').append(el);
    setTimeout(() => el.remove(), 6200);
  }
  function detailMessage(data, fallback) {
    if (typeof data === 'string') return data.slice(0,500) || fallback;
    if (typeof data?.error === 'string') return data.error;
    if (typeof data?.detail === 'string') return data.detail;
    if (Array.isArray(data?.detail)) return data.detail.map(x => x.msg || String(x)).join('; ');
    if (typeof data?.message === 'string') return data.message;
    return fallback;
  }
  let csrfToken = null;
  let authLink = null;
  async function ensureCsrf() {
    if (csrfToken) return csrfToken;
    const response = await fetch(apiUrl('/auth/csrf'), {credentials:'include',cache:'no-store'});
    if (!response.ok) throw new Error('Nem sikerült a biztonságos munkamenet indítása.');
    csrfToken = (await response.json()).csrfToken;
    return csrfToken;
  }
  async function api(path, options = {}) {
    const method = (options.method || 'GET').toUpperCase();
    const headers = {...(options.headers || {})};
    if (!['GET','HEAD','OPTIONS'].includes(method)) headers['X-CSRF-TOKEN'] = await ensureCsrf();
    const response = await fetch(apiUrl(path), {credentials:'include', cache:'no-store', ...options, headers});
    const isJson = (response.headers.get('content-type') || '').includes('json');
    const data = isJson ? await response.json().catch(() => ({})) : await response.text();
    if (!response.ok) {
      if (response.status === 401 && !path.startsWith('/auth/') && state.session) showLogin();
      const error = new Error(detailMessage(data, `HTTP ${response.status}`));
      error.code = data?.code || ''; error.status = response.status;
      throw error;
    }
    return data;
  }
  const json = (path, body, method='POST') => api(path, {method, headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
  const recentKey = () => `meetingnotes.recent.${rawApiOrigin}.${state.session?.email || 'unknown'}`;
  // A korábban törölt, de az API-ban még nyilvántartott régi bejegyzések helyi elrejtése.
  // Itt NEM tárolunk kulcsot, hangot vagy személyes átiratot; csak job-azonosítókat.
  const hiddenKey = () => `meetingnotes.hidden.${rawApiOrigin}.${state.session?.email || 'unknown'}`;
  function hiddenJobIds() {
    try {
      const stored = JSON.parse(localStorageSafe.get(hiddenKey()) || '[]');
      return Array.isArray(stored) ? stored.filter(id => typeof id === 'string' && /^[a-f0-9]{32}$/i.test(id)).slice(0,500) : [];
    } catch { return []; }
  }
  function updateRestoreButton() {
    const button = $('restoreHiddenJobs');
    if (!button) return;
    const count = hiddenJobIds().length;
    button.hidden = count === 0;
    button.textContent = `Elrejtett bejegyzések visszaállítása (${count})`;
  }
  function removeVisibleJob(id) {
    state.recent = state.recent.filter(x => x.id !== id);
    localStorageSafe.set(recentKey(), JSON.stringify(state.recent));
    if (state.currentJobId === id) {
      stopJobMonitoring();
      state.currentJobId = null; state.currentJob = null;
      state.processingResultFor = null;
      $('jobDetail').hidden = true;
      $('lookupJob').value = '';
    }
    renderJobLists();
  }
  function hideJobLocally(id) {
    const hidden = new Set(hiddenJobIds());
    hidden.add(id);
    localStorageSafe.set(hiddenKey(), JSON.stringify([...hidden]));
    removeVisibleJob(id);
  }
  async function restoreHiddenJobs() {
    if (!hiddenJobIds().length) return;
    if (!confirm('Visszaállítod a korábban elrejtett bejegyzések megjelenítését ezen a böngészőn? A szerveren törölt munkák ettől nem állnak vissza.')) return;
    localStorageSafe.set(hiddenKey(), '[]');
    await refreshMyMeetings();
    toast('A helyileg elrejtett bejegyzések szűrése megszűnt.');
  }
  function loadRecent() {
    try {
      const data = JSON.parse(localStorageSafe.get(recentKey()) || '[]');
      const hidden = new Set(hiddenJobIds());
      state.recent = Array.isArray(data) ? data.filter(x => x && typeof x.id === 'string' && !hidden.has(x.id)).slice(0,30) : [];
    } catch { state.recent = []; }
    updateRestoreButton();
  }
  async function refreshMyMeetings() {
    try {
      const jobs = await api('/meetings');
      const hidden = new Set(hiddenJobIds());
      state.recent = Array.isArray(jobs) ? jobs.filter(x => x && typeof x.id === 'string' && !hidden.has(x.id)).map(x => ({
        id: x.id, title: x.title || x.id, time: x.time || x.createdAtUtc || new Date().toISOString(),
        status: state.recent.find(y => y.id === x.id)?.status || 'ismeretlen'
      })) : [];
      localStorageSafe.set(recentKey(), JSON.stringify(state.recent));
      renderJobLists();
    } catch (err) { toast('A korábbi feldolgozások listája nem érhető el: ' + err.message, 'error'); }
  }
  function saveRecent(job) {
    const info = {id: job.id, title: job.title || job.id, time: job.created_at_utc || new Date().toISOString(), status: job.status || 'queued'};
    // Újonnan indított vagy kifejezetten megnyitott munkát ismét megjelenítünk.
    const hidden = hiddenJobIds().filter(x => x !== info.id);
    localStorageSafe.set(hiddenKey(), JSON.stringify(hidden));
    state.recent = [info, ...state.recent.filter(x => x.id !== info.id)].slice(0,30);
    localStorageSafe.set(recentKey(), JSON.stringify(state.recent));
    renderJobLists();
  }

  const authLabels = {
    login:['Üdvözlünk újra!','Jelentkezz be az e-mail-címeddel és jelszavaddal.'],
    register:['Hozd létre a fiókodat!','Az e-mail-címedet megerősítő levéllel ellenőrizzük.'],
    forgot:['Jelszó visszaállítása','Elküldjük a visszaállító hivatkozást a regisztrált címedre.'],
    reset:['Új jelszó beállítása','Adj meg egy erős, új jelszót.'],
    change:['Jelszó megváltoztatása','A jelenlegi jelszavad megadása után frissítheted a fiókodat.'],
    verify:['E-mail-cím ellenőrzése','Ellenőrizzük a megerősítő hivatkozást.'],
    'email-sent':['Ellenőrizd a leveleidet!','Kövesd a levélben található megerősítő hivatkozást.']
  };
  function authMode(mode='login') {
    if (!authLabels[mode]) mode='login';
    all('[data-auth-panel]').forEach(el => el.hidden = el.dataset.authPanel !== mode);
    all('[data-auth-mode]').forEach(el => el.classList.toggle('active', el.dataset.authMode === mode));
    $('authSwitch').hidden = !['login','register'].includes(mode);
    $('loginTitle').textContent = authLabels[mode][0];
    $('authIntro').textContent = authLabels[mode][1];
    $('loginError').hidden = true; $('authSuccess').hidden = true;
  }
  function authFeedback(message, kind='error') {
    const error=kind==='error';
    $(error?'loginError':'authSuccess').textContent=message;
    $(error?'loginError':'authSuccess').hidden=false;
    $(error?'authSuccess':'loginError').hidden=true;
  }
  function showLogin(mode='login') {
    $('loginBackdrop').hidden = false;
    $('loginBackdrop').style.display = 'grid';
    authMode(mode);
    if (mode==='change') return; // a bejelentkezett felhasználó profilja marad
    state.session = null;
    state.currentJob = null; state.currentJobId = null; state.people = []; state.recent = [];
    state.lastSegments = []; state.transcript = ''; state.summary = '';
    $('jobDetail').hidden = true; $('sampleManager').hidden = true;
    renderJobLists();
    closeStream();
    if (state.pollTimer) clearInterval(state.pollTimer);
    if (state.refreshTimer) clearInterval(state.refreshTimer);
  }
  function hideLogin(session) {
    state.session = session;
    $('loginBackdrop').hidden = true;
    $('loginBackdrop').style.display = 'none';
    $('clientName').textContent = session.client || 'MeetingNotes';
    $('tenantName').textContent = session.email || '—';
    $('userAvatar').textContent = (session.client || 'M').trim()[0].toLocaleUpperCase('hu-HU');
    $('stateTenant').textContent = 'Egy központi API-kulcs';
    loadRecent(); renderJobLists();
    refreshMyMeetings();
    refreshAll();
    if (state.refreshTimer) clearInterval(state.refreshTimer);
    state.refreshTimer = setInterval(() => { if (state.session) refreshSystem(false); }, 20000);
  }
  async function login(e) {
    e.preventDefault();
    $('loginButton').disabled=true;
    try {
      const session=await json('/auth/login',{email:$('loginEmail').value.trim(),password:$('loginPassword').value});
      $('loginPassword').value='';
      csrfToken=null; // Identity váltás után új, felhasználóhoz kötött CSRF-token kell.
      hideLogin(session);toast('Sikeres bejelentkezés.');
    }catch(err){authFeedback(err.message);}
    finally{$('loginButton').disabled=false;}
  }
  async function register(e) {
    e.preventDefault();
    const password=$('registerPassword').value;
    if(password!==$('registerPassword2').value){authFeedback('A két jelszó nem egyezik.');return;}
    try {
      const email=$('registerEmail').value.trim();
      const result=await json('/auth/register',{fullName:$('registerName').value.trim(),email,password});
      $('registerPassword').value='';$('registerPassword2').value='';
      $('resendEmail').value=email;
      authMode('email-sent');authFeedback(result.message || 'Megerősítő e-mailt küldtünk.','success');
    }catch(err){authFeedback(err.message);}
  }
  async function forgot(e) {
    e.preventDefault();
    try {const result=await json('/auth/forgot-password',{email:$('forgotEmail').value.trim()});authFeedback(result.message,'success');}
    catch(err){authFeedback(err.message);}
  }
  async function resend(e) {
    e.preventDefault();
    try {const result=await json('/auth/resend-confirmation',{email:$('resendEmail').value.trim()});authFeedback(result.message,'success');}
    catch(err){authFeedback(err.message);}
  }
  async function reset(e) {
    e.preventDefault();
    if(!authLink || authLink.mode!=='reset'){authFeedback('A visszaállító hivatkozás hiányzik.');return;}
    if($('resetPassword').value!==$('resetPassword2').value){authFeedback('A két jelszó nem egyezik.');return;}
    try {
      const result=await json('/auth/reset-password',{userId:authLink.uid,token:authLink.token,newPassword:$('resetPassword').value});
      $('resetPassword').value='';$('resetPassword2').value='';authLink=null;
      authMode('login');authFeedback(result.message,'success');
    }catch(err){authFeedback(err.message);}
  }
  async function change(e) {
    e.preventDefault();
    if($('changePassword').value!==$('changePassword2').value){authFeedback('A két jelszó nem egyezik.');return;}
    try {
      const result=await json('/auth/change-password',{currentPassword:$('currentPassword').value,newPassword:$('changePassword').value});
      $('currentPassword').value='';$('changePassword').value='';$('changePassword2').value='';
      $('loginBackdrop').hidden=true;$('loginBackdrop').style.display='none';toast(result.message);
    }catch(err){authFeedback(err.message);}
  }
  async function logout() {
    try {await api('/auth/logout',{method:'POST'});}catch{/* nincs aktív munkamenet */}
    csrfToken=null;
    showLogin();toast('Kijelentkeztél.');
  }
  async function checkSession() {
    const params=new URLSearchParams(location.search);
    const mode=params.get('mode'),uid=params.get('uid'),token=params.get('token');
    if ((mode==='verify'||mode==='reset') && uid && token) {
      // Az e-mailes egyszer használatos token URL-jét azonnal eltávolítjuk az előzményekből.
      history.replaceState(null,'',location.pathname);
      authLink={mode,uid,token};showLogin(mode);
      if(mode==='verify') {
        try {
          const res=await json('/auth/verify-email',{userId:uid,token});
          authLink=null;authMode('login');authFeedback(res.message,'success');
        } catch(err) {authFeedback(err.message);}
      }
      return;
    }
    try { const session=await api('/auth/me');hideLogin(session); }
    catch {showLogin();}
  }
  function nav(view) {
    if (!titles[view]) return;
    state.view = view;
    all('[data-view]').forEach(el => el.classList.toggle('is-visible', el.dataset.view === view));
    all('[data-nav]').forEach(el => el.classList.toggle('is-active', el.dataset.nav === view));
    $('breadcrumbCurrent').textContent = titles[view];
    $('sidebar').classList.remove('is-open');
    if (view === 'people') loadPeople();
    if (view === 'system') refreshSystem();
    if (view === 'results' && state.currentJobId) $('lookupJob').value = state.currentJobId;
    window.scrollTo({top:0,behavior:'smooth'});
  }
  function sourceMode(mode) {
    const upload = mode === 'upload';
    $('uploadPanel').hidden = !upload; $('recordPanel').hidden = upload;
    $('uploadTab').classList.toggle('selected', upload); $('recordTab').classList.toggle('selected', !upload);
    $('uploadTab').setAttribute('aria-selected', String(upload)); $('recordTab').setAttribute('aria-selected', String(!upload));
  }
  function setMeetingFile(file, recorded=false) {
    if (!file) { state.chosenMeetingFile = null; $('chosenFile').hidden = true; $('recordPreview').hidden = true; $('meetingFile').value = ''; return; }
    state.chosenMeetingFile = file; $('chosenFilename').textContent=file.name;
    $('chosenFileSize').textContent = prettySize(file.size) + (recorded ? ' · új hangfelvétel' : '');
    $('chosenFile').hidden = false;
    if (recorded) {
      $('recordPreview').src = URL.createObjectURL(file);
      $('recordPreview').hidden = false;
    } else $('recordPreview').hidden = true;
  }
  function validateAudioFile(file, limitMb) {
    if (!file || !file.size) throw new Error('Válassz ki egy nem üres hangfájlt.');
    if (file.size > limitMb*1048576) throw new Error(`A fájl mérete meghaladja a ${limitMb} MB-ot.`);
    if (!/\.(mp3|wav|ogg|m4a|mp4|flac|aac|webm|3gp)$/i.test(file.name))
      throw new Error('Nem támogatott hangformátum.');
  }
  async function sendMultipart(path, data, onProgress) {
    const antiCsrf = await ensureCsrf();
    return new Promise((resolve,reject) => {
      const xhr = new XMLHttpRequest(); xhr.open('POST', apiUrl(path));
      xhr.withCredentials = true; xhr.responseType = 'text';
      xhr.setRequestHeader('X-CSRF-TOKEN', antiCsrf);
      xhr.upload.onprogress = ev => { if (ev.lengthComputable && onProgress) onProgress(Math.round(ev.loaded/ev.total*100)); };
      xhr.onerror = () => reject(new Error('Hálózati hiba a feltöltés közben.'));
      xhr.onload = () => {
        let parsed; try { parsed=JSON.parse(xhr.responseText); } catch { parsed=xhr.responseText; }
        if (xhr.status >= 200 && xhr.status < 300) resolve(parsed);
        else { if (xhr.status === 401) showLogin(); reject(new Error(detailMessage(parsed, `HTTP ${xhr.status}`))); }
      };
      xhr.send(data);
    });
  }
  async function submitMeeting(e) {
    e.preventDefault();
    $('submitMeeting').disabled = true;
    try {
      const file = state.chosenMeetingFile;
      validateAudioFile(file, 100);
      const title = $('meetingTitle').value.trim();
      if (!title) throw new Error('Adj meg egy címet.');
      const form = new FormData();
      form.append('Audio',file,file.name);form.append('Title',title);
      form.append('StartedAt',$('meetingDate').value || 'Nincs megadva');
      form.append('Diarize',String($('diarizeToggle').checked));
      form.append('Summarize',String($('summaryToggle').checked));
      $('uploadProgress').hidden = false;
      const result = await sendMultipart('/meetings',form, pct => { $('uploadPercent').textContent=`${pct}%`; $('uploadProgressBar').style.width=`${pct}%`; });
      if (!result.id) throw new Error('A szerver nem adott vissza feladatazonosítót.');
      saveRecent({...result,title});
      toast('A hanganyag feltöltve. A munkasorban követheted a feldolgozást.');
      $('uploadProgress').hidden = true;
      await openJob(result.id);
    } catch(err) { toast(err.message,'error'); }
    finally { $('submitMeeting').disabled = false; }
  }

  async function deleteJob(id) {
    const job = state.recent.find(x => x.id === id);
    if (!/^[a-f0-9]{32}$/i.test(id)) return toast('Érvénytelen feladatazonosító.', 'error');
    if (!confirm(`Biztosan törlöd ezt a megbeszélést?\n${job?.title || id}\n\nHa a szerveren még megvan, a feldolgozás és a feltöltött hanganyag végleg törlődik. Futó feladatot előbb meg kell szakítani.`)) return;
    try {
      await api(`/meetings/${encodeURIComponent(id)}`, {method:'DELETE'});
      removeVisibleJob(id);
      toast('A megbeszélés és hanganyaga törölve a szerverről.');
    } catch(err) {
      if ([404, 405, 410].includes(err.status)) {
        // Ha a régi feldolgozás már nincs meg, a HTML nem módosíthatja az API SQLite-nyilvántartását.
        // Az elrejtés ezért szándékosan böngészőnkénti, és külön megnevezett művelet.
        if (confirm(`A szerver nem tudta törölni ezt a bejegyzést (${err.status}: ${err.message}).\n\nElrejted a listából EZEN a böngészőn? Ez nem töröl adatot az API adatbázisából.`)) {
          hideJobLocally(id);
          toast('A régi bejegyzés helyileg elrejtve. A szerver adatai változatlanok.', 'warning');
        }
      } else if ([409, 423].includes(err.status)) {
        toast('A feldolgozás még fut vagy sorban áll. Előbb szakítsd meg, majd próbáld újra a törlést.', 'warning');
      } else {
        toast('A szerveres törlés nem sikerült: ' + err.message, 'error');
      }
    }
  }
  function renderJobLists() {
    const rows = state.recent.map(job => {
      const label = {queued:'Sorban áll',running:'Feldolgozás',completed:'Elkészült',failed:'Hiba',canceled:'Megszakítva'}[job.status] || 'Ismeretlen';
      return `<div class="job-row"><div class="job-thumb">${icon('file')}</div><div class="job-details"><b>${escapeHtml(job.title)}</b><small>${escapeHtml(dateTime(job.time))} · ${escapeHtml(job.id)}</small></div><span class="mini-status ${escapeHtml(job.status)}">${label}</span><button class="btn btn-subtle job-open" type="button" data-open-job="${escapeHtml(job.id)}">Megnyitás ${icon('arrow')}</button><button class="btn btn-danger btn-delete-job" type="button" data-delete-job="${escapeHtml(job.id)}" aria-label="${escapeHtml(job.title)} törlése" title="Törlés a szerverről; már nem létező munkánál helyi elrejtés">${icon('trash')} Törlés</button></div>`;
    }).join('');
    const empty = `<div class="empty">${icon('file')}<b>Még nincs megjeleníthető megbeszélés</b><span>Indítsd el az első hangfeldolgozást, vagy állítsd vissza a helyileg elrejtett bejegyzéseket.</span></div>`;
    $('dashboardJobs').innerHTML = rows || empty;
    $('resultsJobs').innerHTML = rows || empty;
    updateRestoreButton();
  }
  const translateStage = stage => ({queued:'Várakozás',starting:'Indítás',convert:'Hang előkészítése',whisper:'Whisper átirat',diarization:'Beszélők elkülönítése',summary:'Qwen összesítő',summary_queued:'Qwen folytatás sorban',summary_loading:'Qwen indítás',completed:'Elkészült',failed:'Hiba',canceled:'Megszakítva',interrupted:'Megszakadt'})[stage] || stage || 'Feldolgozás';
  const translateStatus = status => ({queued:'Sorban áll',running:'Feldolgozás',completed:'Elkészült',failed:'Hiba',canceled:'Megszakítva'})[status] || status;
  const done = status => ['completed','failed','canceled','interrupted'].includes(status);
  function displayJob(job) {
    if (job.id !== state.currentJobId) return;
    state.currentJob = {...state.currentJob,...job};
    if (job.status) saveStatusQuietly(job);
    $('jobDetail').hidden = false;
    $('detailJobId').textContent = `FELADAT · ${job.id.slice(0,14)}…`;
    $('detailTitle').textContent = job.title || state.recent.find(x=>x.id===job.id)?.title || 'Megbeszélés';
    const progress = Math.min(100, Math.max(0,Number(job.progress) || 0));
    $('jobPercent').textContent = `${progress}%`;
    $('jobProgressBar').style.width = `${progress}%`;
    $('jobStatusBadge').textContent = translateStatus(job.status || 'queued');
    $('jobStatusBadge').className = `status-badge ${job.status || ''}`;
    const ahead = job.status === 'queued' ? (Number.isInteger(job.jobs_ahead) ? ` · ${job.jobs_ahead} feldolgozás van előtted` : '') : '';
    $('jobStageText').textContent = (job.message || translateStage(job.stage)) + ahead;
    const meta = [];
    if (job.stage) meta.push(`Lépés: ${translateStage(job.stage)}`);
    if (Number.isFinite(job.stage_percent)) meta.push(`Szakasz: ${Math.round(job.stage_percent)}%`);
    if (Number.isFinite(job.completed_seconds) && Number.isFinite(job.total_seconds) && job.total_seconds>0) meta.push(`Hangidő: ${fmtSeconds(job.completed_seconds)} / ${fmtSeconds(job.total_seconds)}`);
    if (Number.isFinite(job.chunks_completed) && Number.isFinite(job.chunks_total) && job.chunks_total>0) meta.push(`Szakaszok: ${job.chunks_completed}/${job.chunks_total}`);
    if (Number.isFinite(job.stage_units_completed) && Number.isFinite(job.stage_units_total) && job.stage_units_total>0) meta.push(`Belső lépések: ${job.stage_units_completed}/${job.stage_units_total}`);
    if (job.device) meta.push(`Eszköz: ${job.device}`);
    if (Number.isFinite(job.elapsed_sec)) meta.push(`Eltelt: ${fmtSeconds(job.elapsed_sec)}`);
    $('jobProgressMeta').innerHTML = meta.map(x=>`<span>${escapeHtml(x)}</span>`).join('');
    // A háttérben mentett átirat miatt failed/canceled után is lehet folytatni.
    // Befejezett átirat mellett is hiányozhat az összesítő (pl. a beszélőnevek
    // jóváhagyása után, ha a munkasor éppen telt volt). Ilyenkor is folytatható.
    const summaryCanResume = done(job.status) && job.has_transcript === true &&
      job.has_summary !== true && job.summary_resume_available === true;
    $('resumePanel').hidden = !summaryCanResume;
    if (summaryCanResume) {
      $('resumeDescription').textContent = 'A hangfájl átírása már kész. Csak a Qwen hiányzó összesítő-szakaszait indítjuk újra, a korábbi részeredmények megmaradnak.';
      $('resumeSummaryBtn').disabled = false;
    }
    $('cancelJob').disabled = done(job.status);
    const stages = ['queued','convert','whisper','diarization','summary'];
    let at = stages.indexOf(job.stage);
    if (job.stage === 'starting') at = 1;
    if (job.status === 'completed') at = stages.length;
    all('#pipeline [data-step]').forEach((el,i) => {
      el.classList.toggle('done',i < at);el.classList.toggle('current',i === at && !done(job.status));
    });
    $('statAhead').textContent = job.status === 'queued' && Number.isInteger(job.jobs_ahead) ? String(job.jobs_ahead) : '0';
    $('statRunning').textContent = job.status === 'running' ? '1' : '0';
    if (done(job.status)) {
      stopJobMonitoring();
      // A félbeszakadt Qwen előtt már kész lehet az átirat és a speaker JSON.
      // Ezeket hiba esetén is letöltjük és megmutatjuk, nem vesznek el.
      if (job.status === 'completed' && state.processingResultFor !== job.id) {
        state.processingResultFor = job.id;
        loadResults(job.id);
      } else if (['failed','canceled','interrupted'].includes(job.status)) {
        if (state.processingResultFor !== job.id && (job.has_transcript || job.summary_resume_available)) {
          state.processingResultFor = job.id;
          loadResults(job.id);
        }
        if (job.status === 'failed') toast(job.message || 'Feldolgozási hiba.', 'error');
      }
    }
  }
  function saveStatusQuietly(job) {
    const known = state.recent.find(x=>x.id === job.id);
    if (known && job.status && known.status !== job.status) {
      known.status=job.status;
      localStorageSafe.set(recentKey(),JSON.stringify(state.recent));
      renderJobLists();
    }
  }
  function closeStream() { if(state.stream){state.stream.close();state.stream=null;} }
  function stopJobMonitoring() { closeStream(); if(state.pollTimer){clearInterval(state.pollTimer);state.pollTimer=null;} }
  async function pollJob(id, quiet=false) {
    if (id !== state.currentJobId) return;
    try {const job=await api(`/meetings/${encodeURIComponent(id)}`); displayJob(job);}
    catch(err) { if(!quiet)toast(err.message,'error'); }
  }
  async function resumeSummary() {
    const id=state.currentJobId;
    if (!id || !state.currentJob || !done(state.currentJob.status)) return;
    const btn=$('resumeSummaryBtn');
    btn.disabled=true;
    try {
      // Ugyanazon job ID: POST /api/meetings/{id}/resume-summary (HTTP 202).
      // A szerver a Whisper/pyannote újrafuttatása helyett a Qwen checkpointból indul.
      const response = await api(`/meetings/${encodeURIComponent(id)}/resume-summary`, {method:'POST'});
      state.processingResultFor=null;
      $('resumePanel').hidden=true;
      $('summaryContent').textContent='A Qwen összesítő folytatása sorba állítva…';
      displayJob({id,status:response.status || 'queued',stage:'summary_queued',
                  message:'Az összesítő folytatása sorba állítva.',jobs_ahead:response.jobs_ahead});
      monitorJob(id);
      await pollJob(id,true);
      toast('A Qwen összesítő folytatása elindult. Az átirat megmarad.');
    } catch(err) {
      btn.disabled=false;
      toast('A folytatás nem indult: '+err.message,'error');
      await pollJob(id,true);
    }
  }
  function monitorJob(id) {
    stopJobMonitoring();
    // A szerver SSE-folyama azonosítónként ad valódi progress és Qwen-token eseményeket.
    if (typeof EventSource !== 'undefined') {
      const stream = new EventSource(apiUrl(`/meetings/${encodeURIComponent(id)}/events`), {withCredentials:true});
      state.stream = stream;
      stream.addEventListener('progress', ev => { try { if(state.currentJobId===id)displayJob(JSON.parse(ev.data)); } catch { /* érkezhet részleges esemény */ } });
      stream.addEventListener('token', ev => { try { if(state.currentJobId===id && !state.summary) $('summaryContent').textContent += (JSON.parse(ev.data).delta || ''); } catch { /* nem létfontosságú */ } });
      // A Qwen checkpoint-visszaállításakor a szerver TELJES szöveg-előnézetet
      // küldhet; ezt nem lehet egyszerűen az előző tokenek végére fűzni.
      stream.addEventListener('summary_snapshot', ev => { try {
        if(state.currentJobId===id) $('summaryContent').textContent = JSON.parse(ev.data).text || '';
      } catch { /* a polling ettől függetlenül működik */ } });
      stream.addEventListener('done', () => { if(state.currentJobId===id)pollJob(id,true); });
      stream.onerror = () => { stream.close(); if(state.stream===stream)state.stream=null; };
    }
    // SSE kimaradás esetén a ritka státuszlekérés a folyamatos működést biztosítja.
    state.pollTimer=setInterval(() => pollJob(id,true), 3500);
  }
  async function openJob(id) {
    if(!/^[a-f0-9]{32}$/i.test(id)) { toast('Érvénytelen feladatazonosító.','error');return; }
    state.currentJobId=id;state.currentJob={id};state.processingResultFor=null;state.lastSegments=[];
    if(state.clipAudio){state.clipAudio.pause();state.clipAudio=null;}
    if(state.clipUrl){URL.revokeObjectURL(state.clipUrl);state.clipUrl=null;}
    state.summary='';state.transcript='';state.suggestions={};state.approvedNames={};state.matchingFor=null;
    $('resumePanel').hidden = true;
    $('transcriptContent').textContent='Az átirat a feldolgozás után jelenik meg.';
    $('summaryContent').textContent='';
    $('segmentsContent').textContent='Beszélőszakasz még nem áll rendelkezésre.';
    $('matchingList').textContent='A személyazonosítás a feldolgozás után indul.';
    $('jobDetail').hidden=false; $('lookupJob').value=id;
    nav('results');
    try {
      const job=await api(`/meetings/${encodeURIComponent(id)}`);
      if(!state.recent.some(x=>x.id===id)) saveRecent(job);
      displayJob(job);
      if(!done(job.status))monitorJob(id);
    } catch(err) {
      $('jobDetail').hidden = true;
      if (err.status === 404 && state.recent.some(x => x.id === id)) {
        if (confirm('Ez a régi feldolgozás már nem érhető el az API-n (404).\n\nElrejted a listából ezen a böngészőn? A szerver adatai nem változnak.')) {
          hideJobLocally(id);
          toast('A nem elérhető bejegyzést elrejtettem.', 'warning');
        } else toast('A feldolgozás nem található. A listában a Törlés gombbal is elrejthető.', 'warning');
      } else toast(err.message, 'error');
    }
  }
  async function loadResults(id) {
    if(id!==state.currentJobId)return;
    const results = await Promise.allSettled([
      api(`/meetings/${id}/transcript`),api(`/meetings/${id}/segments`),api(`/meetings/${id}/summary`),api(`/meetings/${id}/speaker-names`)
    ]);
    if(id!==state.currentJobId)return;
    state.transcript = results[0].status === 'fulfilled' ? String(results[0].value) : '';
    state.lastSegments = results[1].status === 'fulfilled' && Array.isArray(results[1].value) ? results[1].value : [];
    state.summary = results[2].status === 'fulfilled' ? String(results[2].value) : '';
    state.approvedNames = results[3]?.status==='fulfilled' && results[3].value && typeof results[3].value==='object' ? results[3].value : {}; 
    renderTranscript();renderSegments();
    renderSummary(state.summary);
    if(state.lastSegments.length) await loadPeopleAndSuggest(id);
    renderSegments();
  }
  function renderSummary(text) {
    const content = $('summaryContent');
    if (text && typeof window.OmegaMarkdown?.render === 'function') {
      content.innerHTML = window.OmegaMarkdown.render(text);
    } else {
      content.textContent = text || 'Nincs még összesítő (például a feltöltéskor ki volt kapcsolva).';
    }
  }
  function highlight(source, query) {
    const text=String(source ?? '');if(!query)return escapeHtml(text);
    const q=query.toLocaleLowerCase('hu-HU'), lower=text.toLocaleLowerCase('hu-HU');
    let pos=0,out='',hits=0;
    while(pos<text.length && hits<1000){const at=lower.indexOf(q,pos);if(at<0)break;
      out+=escapeHtml(text.slice(pos,at))+`<mark>${escapeHtml(text.slice(at,at+q.length))}</mark>`;pos=at+q.length;hits++;
    }
    return out+escapeHtml(text.slice(pos));
  }
  function renderTranscript() {
    const search=$('transcriptSearch').value.trim().slice(0,100);
    // A javasolt nevek rögtön láthatók a böngészőben, de jóváhagyásig nem írják
    // felül a szerveren tárolt hivatalos átiratot (mindig jelölve: „javasolt”).
    const canAnnotate = $('suggestedNamesInTranscript').checked && state.lastSegments.length &&
      (Object.keys(state.suggestions).length > 0 || Object.keys(state.approvedNames).length > 0);
    const displayed = canAnnotate ? state.lastSegments.map(seg =>
      `[${fmtSeconds(seg.start)}] ${speakerName(seg.speaker_id)}: ${seg.text || ''}`).join('\n') : state.transcript;
    $('transcriptContent').innerHTML = displayed ? highlight(displayed,search) : '<div class="empty compact">Még nincs elérhető átirat.</div>';
  }
  function speakerName(speaker) {
    const suggestion=state.suggestions[speaker];
    if(state.approvedNames[speaker])return state.approvedNames[speaker];
    if(suggestion?.status==='suggested_unverified' && suggestion?.suggested_person?.name)
      return `${suggestion.suggested_person.name} (javasolt)`;
    return speaker || 'ISMERETLEN';
  }
  function speakersOptions(selected='') {
    return `<option value="">Válassz személyt…</option>` + state.people.map(p=>
      `<option value="${escapeHtml(p.id)}" ${p.id===selected?'selected':''}>${escapeHtml(p.name)}</option>`).join('');
  }
  function speakerClipIndex(speaker) {
    return state.lastSegments.map((seg,i)=>({seg,i,duration:Number(seg.end)-Number(seg.start)}))
      .filter(x=>x.seg.speaker_id===speaker && x.duration>=.25 && x.duration<=25)
      .sort((a,b)=>b.duration-a.duration)[0]?.i ?? -1;
  }
  async function playClip(index) {
    if(!state.currentJobId || !Number.isInteger(index) || index<0)return;
    const seg=state.lastSegments[index];if(!seg)return;
    if(state.clipAudio){state.clipAudio.pause();state.clipAudio.src='';state.clipAudio=null;}
    if(state.clipUrl){URL.revokeObjectURL(state.clipUrl);state.clipUrl=null;}
    try {
      const path=`/meetings/${encodeURIComponent(state.currentJobId)}/audio/clip?start=${encodeURIComponent(seg.start)}&end=${encodeURIComponent(seg.end)}`;
      const response=await fetch(apiUrl(path),{credentials:'include',cache:'no-store'});
      if(!response.ok) {
        // Az OmegaAI 404-et adhat egy régi API-útvonalra vagy hiányzó eredeti
        // hangfájlra is. A szerver konkrét indokát, ha van, mutassuk meg.
        let details='';
        try {
          const errorData=await response.json();
          details=String(errorData?.detail || errorData?.error || '').trim();
        } catch (_) { /* Régi API esetén HTML 404 is visszaérkezhet. */ }
        if(response.status===404 && !details)
          details='A hangrészlet-végpont hiányozhat a futó .NET API-ból, vagy az eredeti hangfájl már nincs meg az OmegaAI feladatmappájában.';
        throw new Error(`Hangrészlet nem érhető el (HTTP ${response.status}).${details ? ' ' + details : ''}`);
      }
      const blob=await response.blob();
      if(!blob.type.startsWith('audio/'))throw new Error('Nem audio választ adott az API.');
      state.clipUrl=URL.createObjectURL(blob);
      const audio=new Audio(state.clipUrl); state.clipAudio=audio;
      audio.addEventListener('ended',()=>{if(state.clipAudio===audio){audio.src='';state.clipAudio=null;if(state.clipUrl){URL.revokeObjectURL(state.clipUrl);state.clipUrl=null;}}},{once:true});
      await audio.play();
    }catch(err){toast(err.message,'error');}
  }
  function renderSegments() {
    $('segmentsContent').innerHTML=state.lastSegments.length ? state.lastSegments.map((x,i)=>{
      const id=String(x.speaker_id||'');
      const approvedPerson=state.people.find(p=>p.name===state.approvedNames[id]);
      return `<div class="segment-row"><div class="segment-meta"><span class="segment-time">${escapeHtml(fmtSeconds(x.start))} – ${escapeHtml(fmtSeconds(x.end))}</span><span class="speaker-chip" title="${escapeHtml(id)}">${escapeHtml(speakerName(id))}</span></div><div class="segment-main"><div class="segment-text">${escapeHtml(x.text)}</div><div class="segment-controls" role="group" aria-label="${escapeHtml(id)} szakasz műveletei"><button class="clip-play" type="button" data-play-clip="${i}" aria-label="${escapeHtml(id)} hangrészletének lejátszása">▶ Meghallgatás</button><select class="segment-person" data-segment-person="${escapeHtml(id)}" aria-label="${escapeHtml(id)} személye">${speakersOptions(approvedPerson?.id||'')}</select><button class="clip-play segment-save" type="button" data-approve-segment="${escapeHtml(id)}">✓ Mentés</button></div></div></div>`;
    }).join('') : '<div class="empty compact">Nincsenek beszélőszakaszok.</div>';
  }
  async function approveSingleSpeaker(speaker) {
    const select=all('[data-segment-person]').find(x=>x.dataset.segmentPerson===speaker);
    const personId=select?.value;
    if(!personId)return toast('Előbb válaszd ki a személyt.','warning');
    if(!confirm(`Meghallgattad és ellenőrizted ${speaker} személyét? A hozzárendelés minden szakaszra érvényes lesz.`))return;
    await persistApproved({[speaker]:personId});
  }
  async function persistApproved(approved) {
    if(!state.currentJobId)return;
    try {
      const id=state.currentJobId;
      const note=state.voiceConsent ? `A kezelő hozzájárulást igazolt a beszélő hangmintáinak mentéséhez: ${new Date().toISOString().slice(0,10)}` : null;
      const result=await json(`/meetings/${id}/identification/approve`,{
        approved,saveSamples:state.voiceConsent,consentNote:note
      });
      state.approvedNames=result.names||{};
      await loadPeople();
      renderSegments();renderMatching();
      state.transcript=String(await api(`/meetings/${id}/transcript`));renderTranscript();
      if(result.auto_enrollment==='queued') {
        toast('A leghosszabb hangminták mentése a helyi feldolgozási sorba került.');
        trackAutoEnrollment(id);
      }
      toast('A beszélőnév minden hozzá tartozó szakaszban frissült.');
      await regenerateSummary(true);
    }catch(err){toast(err.message,'error');}
  }
  async function trackAutoEnrollment(id) {
    if(state.autoEnrollTimer)clearTimeout(state.autoEnrollTimer);
    try {
      const result=await api(`/meetings/${encodeURIComponent(id)}/identification/auto-enrollment`);
      $('autoEnrollmentInfo').textContent=`Hangminták: ${result.status||'sorban'}; mentve ${result.stored||0}, sikertelen ${result.failed||0}`;
      if(result.status==='completed'||result.status==='completed_with_errors'||result.status==='failed') {
        await loadPeople();if(result.failed)toast('Egyes hangminták nem menthetők: a részletek a szerver naplójában láthatók.','warning');
        return;
      }
      state.autoEnrollTimer=setTimeout(()=>trackAutoEnrollment(id),10000);
    }catch { /* Lekérdezés átmeneti hibája nem módosíthatja a beszélőhozzárendelést. */ }
  }

  function download(name, content, type='text/plain;charset=utf-8') {
    if(!content){toast('Még nincs letölthető tartalom.','warning');return;}
    const blob=new Blob(['\ufeff',content],{type});const url=URL.createObjectURL(blob);
    const a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),8000);
  }
  function resultTab(view) {
    all('[data-result-pane]').forEach(el=>el.hidden=el.dataset.resultPane!==view);
    all('[data-result-tab]').forEach(el=>el.classList.toggle('selected',el.dataset.resultTab===view));
  }
  async function loadPeople() {
    if(!state.session)return;
    try {
      const result = await api('/people');
      state.people = Array.isArray(result) ? result : [];
      $('personForm').querySelector('button[type="submit"]').disabled = false;
      renderPeople();
    } catch(err) {
      state.people = [];
      $('statPeople').textContent = '—'; $('statSamples').textContent = '—';
      $('peopleCountText').textContent = 'Személylista nem elérhető';
      const message = err.status === 404
        ? 'A beszélőprofil-végpont nem található (HTTP 404). A HTML működik, de a futó API/OmegaAI nem szolgálja ki ezt az útvonalat. Ellenőrizd, hogy az egykulcsos OmegaAI verzió fut-e; pusztán a HTML frissítése ezt nem oldja meg.'
        : `A személylista jelenleg nem érhető el: ${err.message}`;
      $('peopleList').innerHTML = `<div class="empty compact"><b>Beszélőprofilok nem elérhetők</b><span>${escapeHtml(message)}</span></div>`;
      // 404 esetén a mentés sem működne; a Lista frissítése ismét ellenőrzi a végpontot.
      $('personForm').querySelector('button[type="submit"]').disabled = err.status === 404;
      if (state.view === 'people') toast(message, 'warning');
    }
  }
  function renderPeople() {
    $('statPeople').textContent=String(state.people.length);
    $('statSamples').textContent=String(state.people.reduce((sum,p)=>sum+(p.sample_count||0),0));
    $('peopleCountText').textContent=`${state.people.length} személy`;
    $('peopleList').innerHTML = state.people.length ? state.people.map(p=>
      `<div class="person-row"><div class="person-avatar">${escapeHtml((p.name||'?').trim()[0].toLocaleUpperCase('hu-HU'))}</div><div class="person-row-details"><b>${escapeHtml(p.name)}</b><small>${escapeHtml([p.organization,p.position].filter(Boolean).join(' · ') || 'Nincs szervezet megadva')}</small></div><span class="mini-status">${Number(p.sample_count)||0}/20</span><button class="btn btn-soft" data-person-id="${escapeHtml(p.id)}">Hangminták</button><button class="icon-btn" data-delete-person="${escapeHtml(p.id)}" aria-label="Személy törlése" title="Személy törlése">${icon('trash')}</button></div>`
    ).join('') : '<div class="empty compact">Még nincsenek rögzített személyek.</div>';
    if(state.selectedPersonId){const person=state.people.find(p=>p.id===state.selectedPersonId);if(person)renderSelectedPerson(person);else $('sampleManager').hidden=true;}
  }
  async function addPerson(e) {
    e.preventDefault();
    try {
      const saved=await json('/people',{name:$('personName').value.trim(),organization:$('personOrg').value.trim(),position:$('personPosition').value.trim(),electedPosition:$('personElected').value.trim()});
      $('personForm').reset();toast(`${saved.name || 'Személy'} mentve.`);await loadPeople();if(saved.id)await selectPerson(saved.id);
    }catch(err){toast(err.message,'error');}
  }
  async function deletePerson(id) {
    const person=state.people.find(x=>x.id===id);
    if(!confirm(`Biztosan törlöd ezt a személyt és az összes hangmintáját?\n${person?.name || id}\n\nA művelet nem vonható vissza.`))return;
    try {await api(`/people/${encodeURIComponent(id)}`,{method:'DELETE'});if(state.selectedPersonId===id){state.selectedPersonId=null;$('sampleManager').hidden=true;}await loadPeople();toast('A személy és hangprofilja törölve.');}catch(err){toast(err.message,'error');}
  }
  function renderSelectedPerson(person) {
    $('sampleManager').hidden=false;$('selectedPersonName').textContent=person.name;
    $('selectedPersonInfo').textContent=[person.organization,person.position,person.elected_position].filter(Boolean).join(' · ') || 'Nincs munkakör megadva';
    $('sampleCountLabel').textContent=`${person.sample_count || 0} / 20 hangminta`;
    $('sampleCountBar').style.width=`${Math.min(100,(person.sample_count||0)*5)}%`;
    $('enrollBtn').disabled = person.sample_count >= 20;
  }
  async function selectPerson(id) {
    state.selectedPersonId=id;
    const person=state.people.find(x=>x.id===id);
    if(!person){toast('A személy nem található.','error');return;}
    renderSelectedPerson(person);
    $('sampleManager').scrollIntoView({behavior:'smooth',block:'start'});
    await loadSamples(id);
  }
  async function loadSamples(id) {
    try {
      const samples=await api(`/people/${encodeURIComponent(id)}/samples`);
      if(state.selectedPersonId!==id)return;
      $('sampleList').innerHTML=(Array.isArray(samples) && samples.length) ? samples.map(s=>
        `<div class="sample-item"><div><b>${escapeHtml(s.filename || s.sample_id)}</b><small>${escapeHtml(fmtSeconds(s.duration_seconds))} · ${escapeHtml(dateTime(s.created_at))}</small></div><button class="btn btn-subtle" data-play-sample="${escapeHtml(s.sample_id)}">${icon('play')} Lejátszás</button><button class="icon-btn" data-delete-sample="${escapeHtml(s.sample_id)}" title="Hangminta törlése">${icon('trash')}</button></div>`
      ).join('') : '<div class="empty compact">Ehhez a személyhez még nincs hangminta.</div>';
    }catch(err){toast(err.message,'error');}
  }
  async function playSample(id) {
    if(!state.selectedPersonId)return;
    try {
      const response=await fetch(apiUrl(`/people/${encodeURIComponent(state.selectedPersonId)}/samples/${encodeURIComponent(id)}/audio`),{credentials:'include',cache:'no-store'});
      if(!response.ok)throw new Error('Hangminta nem érhető el (HTTP '+response.status+').');
      const data=await response.blob();
      if(!data.type.startsWith('audio/'))throw new Error('A szerver nem hangfájlt adott vissza.');
      const url=URL.createObjectURL(data), audio=new Audio(url);
      audio.addEventListener('ended',()=>URL.revokeObjectURL(url),{once:true});
      audio.addEventListener('error',()=>URL.revokeObjectURL(url),{once:true});
      await audio.play();
    }catch(err){toast(err.message,'error');}
  }
  async function removeSample(id) {
    if(!state.selectedPersonId)return;
    if(!confirm('Biztosan törlöd ezt a hangmintát?'))return;
    try {await api(`/people/${encodeURIComponent(state.selectedPersonId)}/samples/${encodeURIComponent(id)}`,{method:'DELETE'});await loadPeople();await loadSamples(state.selectedPersonId);toast('Hangminta törölve.');}
    catch(err){toast(err.message,'error');}
  }

  // WEBM/MP4 MediaRecorder felvételből 16 kHz, mono, PCM16 WAV készül.
  // Az OmegaAI hangminta-feltöltése csak WAV/MP3/FLAC/M4A/OGG formátumot fogad.
  async function wavFromAudio(file) {
    const Context=window.AudioContext || window.webkitAudioContext;
    const Offline=window.OfflineAudioContext || window.webkitOfflineAudioContext;
    if(!Context || !Offline) throw new Error('A böngésző nem támogatja a WAV-konvertálást. Válassz WAV/MP3/M4A fájlt.');
    const context=new Context();
    let decoded;
    try {decoded=await context.decodeAudioData(await file.arrayBuffer());}
    finally {await context.close();}
    if(decoded.duration>90 || decoded.duration<3)throw new Error('Egy hangminta 3–90 másodperc hosszú lehet.');
    const rate=16000, length=Math.ceil(decoded.duration*rate);
    const offline=new Offline(1,length,rate);
    const source=offline.createBufferSource();source.buffer=decoded;source.connect(offline.destination);source.start();
    const rendered=await offline.startRendering();const samples=rendered.getChannelData(0);
    const buffer=new ArrayBuffer(44+samples.length*2), view=new DataView(buffer);
    const write=(offset,str)=>{for(let i=0;i<str.length;i++)view.setUint8(offset+i,str.charCodeAt(i));};
    write(0,'RIFF');view.setUint32(4,36+samples.length*2,true);write(8,'WAVE');write(12,'fmt ');
    view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,1,true);
    view.setUint32(24,rate,true);view.setUint32(28,rate*2,true);view.setUint16(32,2,true);
    view.setUint16(34,16,true);write(36,'data');view.setUint32(40,samples.length*2,true);
    for(let i=0;i<samples.length;i++){
      const s=Math.max(-1,Math.min(1,samples[i]));view.setInt16(44+2*i, s<0?s*32768:s*32767,true);
    }
    return new File([new Blob([buffer],{type:'audio/wav'})],`hangminta_${Date.now()}.wav`,{type:'audio/wav'});
  }
  async function enrollSample() {
    const person=state.people.find(p=>p.id===state.selectedPersonId);
    if(!person)return toast('Válassz előbb személyt.','warning');
    if(person.sample_count>=20)return toast('Egy személyhez maximum 20 hangminta menthető.','warning');
    if(!$('consentConfirmed').checked)return toast('A kifejezett hozzájárulás megerősítése kötelező.','warning');
    const note=$('consentNote').value.trim();
    if(note.length<3)return toast('Dokumentáld a hozzájárulás körülményeit.','warning');
    let file=state.recordedSampleFile || $('sampleFile').files[0];
    if(!file)return toast('Válassz vagy rögzíts hangmintát.','warning');
    $('enrollBtn').disabled=true;
    try {
      if(/\.(webm|mp4|aac|3gp)$/i.test(file.name)) {
        $('enrollFeedback').hidden=false;$('enrollFeedback').textContent='Böngészős hangminta átalakítása WAV-fájlra...';
        file=await wavFromAudio(file);
      }
      if(!/\.(wav|mp3|flac|m4a|ogg)$/i.test(file.name))throw new Error('A hangminta formátuma nem megfelelő.');
      if(file.size>15*1048576)throw new Error('A hangminta legfeljebb 15 MB lehet.');
      const form=new FormData();
      form.append('Audio',file,file.name);form.append('ConsentConfirmed','true');form.append('ConsentNote',note);
      $('enrollFeedback').hidden=false;
      $('enrollFeedback').textContent='Hangminta feltöltése...';
      const result=await sendMultipart(`/people/${encodeURIComponent(person.id)}/samples`,form,pct=>{
        $('enrollFeedback').textContent=`Hangminta feltöltése: ${pct}%`;
      });
      const enrollmentId=result.id || result.enrollment_id;
      if(!enrollmentId)throw new Error('A szerver nem adott hangminta-feladatazonosítót.');
      toast('A hangminta feldolgozásra vár.');
      $('sampleFile').value='';state.recordedSampleFile=null;$('samplePreview').hidden=true;
      monitorEnrollment(enrollmentId,person.id);
    }catch(err){toast(err.message,'error');$('enrollFeedback').textContent=err.message;}
    finally{$('enrollBtn').disabled=false;}
  }
  function monitorEnrollment(id,personId) {
    if(state.enrollmentPoll)clearTimeout(state.enrollmentPoll);
    let iterations=0;
    async function tick() {
      if(!state.session)return;
      try {
        const result=await api(`/people/enrollments/${encodeURIComponent(id)}`);
        const status=result.status || 'queued';
        const progress=Number(result.progress);
        $('enrollFeedback').hidden=false;
        $('enrollFeedback').textContent = `${translateStatus(status)} · ${result.message || result.step || ''}${Number.isFinite(progress)?` · ${Math.round(progress)}%`:''}`;
        if(status==='completed'){
          toast('A hangminta bekerült az SQLite hangprofiltárba.');await loadPeople();
          if(state.selectedPersonId===personId)await loadSamples(personId);
          return;
        }
        if(['failed','canceled'].includes(status)){toast(result.message || 'Hangminta feldolgozása sikertelen.','error');return;}
      }catch(err){$('enrollFeedback').textContent=err.message;}
      if(++iterations<360)state.enrollmentPoll=setTimeout(tick,2500);
      else toast('A hangminta feldolgozása hosszú ideje tart. A státusz újra lekérdezhető.','warning');
    }
    tick();
  }
  async function loadPeopleAndSuggest(id) {
    try {
      const list=await api('/people');
      if(id!==state.currentJobId)return;
      state.people=Array.isArray(list)?list:[];
      renderPeople();renderSegments();
      if(state.people.some(p=>p.sample_count>0))await suggestPeople(id);
      else renderMatching();
    }catch(err){toast('Beszélőprofilok lekérdezése: '+err.message,'warning');}
  }
  async function suggestPeople(id=state.currentJobId) {
    if(!id)return;
    $('suggestBtn').disabled=true;
    try {
      const result=await json(`/meetings/${encodeURIComponent(id)}/identification/suggest`,{threshold:0.88,margin:0.04});
      if(id!==state.currentJobId)return;
      state.suggestions=result.speakers || {};
      state.matchingFor=id;
      renderMatching();renderSegments();renderTranscript();
      const matched=Object.values(state.suggestions).filter(x=>x.status==='suggested_unverified').length;
      if(matched)toast(`${matched} automatikus beszélőnév-javaslat érkezett. Ellenőrizd a hozzárendeléseket.`);
    }catch(err){
      $('matchingList').innerHTML=`<div class="empty compact">${escapeHtml(err.message)}<br>Azonosítás csak kész, diarizált feladathoz kérhető.</div>`;
    }finally{$('suggestBtn').disabled=false;}
  }
  function renderMatching() {
    const speakers=[...new Set(state.lastSegments.map(s=>s.speaker_id).filter(Boolean))].sort();
    $('approveBtn').hidden=!speakers.length;
    if(!speakers.length){$('matchingList').innerHTML='<div class="empty compact">Ehhez a feladathoz nincs beszélőcímke.</div>';return;}
    const options=personId=>`<option value="">Ismeretlen / nincs jóváhagyva</option>`+state.people.map(p=>
      `<option value="${escapeHtml(p.id)}" ${p.id===personId?'selected':''}>${escapeHtml(p.name)}${p.organization?' – '+escapeHtml(p.organization):''}</option>`
    ).join('');
    $('matchingList').innerHTML=speakers.map(speaker=>{
      const matched=state.suggestions[speaker];
      const suggest=matched?.suggested_person;
      const first=matched?.candidates?.[0];
      const percent=first?.similarity_percent;
      const approved=state.approvedNames[speaker];
      return `<div class="matching-item"><div><b>${escapeHtml(speaker)}</b><button class="clip-play" type="button" data-play-speaker="${escapeHtml(speaker)}">▶ Hangminta</button><small>${approved?`Jóváhagyva: ${escapeHtml(approved)}`:suggest?'Automatikus, nem ellenőrzött javaslat':'Ismeretlen beszélő'}</small>${Number.isFinite(percent)?`<div class="match-confidence">Hanghasonlóság: ${escapeHtml(percent)}%</div>`:''}</div><label class="field" style="margin:0"><span>Rendelendő személy</span><select data-match-speaker="${escapeHtml(speaker)}">${options(suggest?.person_id)}</select></label></div>`;
    }).join('');
  }
  async function approveMatches() {
    if(!state.currentJobId)return;
    const approved={};
    for(const select of all('[data-match-speaker]'))if(select.value)approved[select.dataset.matchSpeaker]=select.value;
    if(!Object.keys(approved).length)return toast('Jelöld ki a jóváhagyandó személyeket.','warning');
    if(!confirm('Meghallgattad és ellenőrizted a választott személyek hangját?'))return;
    $('approveBtn').disabled=true;
    try { await persistApproved(approved); }
    finally { $('approveBtn').disabled=false; }
  }
  async function regenerateSummary(silent=false) {
    const id=state.currentJobId;if(!id)return;
    try {
      const queued=await api(`/meetings/${encodeURIComponent(id)}/regenerate-summary`,{method:'POST'});
      if(queued?.id!==id)throw new Error('A szerver eltérő feladatot indított.');
      state.summary='';state.processingResultFor=null;
      $('summaryContent').textContent='Az új összesítő külön részfeladatokból készül. A hang és az átirat megmarad.';
      await pollJob(id,true);monitorJob(id);
      if(!silent)toast('Az összesítő újragenerálása sorba állítva.');
    }catch(err){toast(err.message,'error');}
  }
  async function shareSummary() {
    if(!state.summary)return toast('Nincs kész összesítő a megosztáshoz.','warning');
    const filename=`megbeszeles_${state.currentJobId||'osszesito'}.md`;
    try {
      const file=new File([state.summary],filename,{type:'text/markdown;charset=utf-8'});
      if(navigator.share && navigator.canShare?.({files:[file]})) {
        await navigator.share({title:'Megbeszélés összesítő',files:[file]});
      } else if(navigator.share) {
        await navigator.share({title:'Megbeszélés összesítő',text:state.summary.slice(0,4000)});
      } else {
        await navigator.clipboard.writeText(state.summary);
        toast('A Markdown-összesítőt a vágólapra másoltam.');
      }
    }catch(err){if(err.name!=='AbortError')toast('A megosztás nem sikerült: '+err.message,'error');}
  }

  function stopRecorderTracks() {
    if(state.mediaStream){state.mediaStream.getTracks().forEach(t=>t.stop());state.mediaStream=null;}
    if(state.recordTimerId)clearInterval(state.recordTimerId);
    state.recordTimerId=null;
    if(state.animationId)cancelAnimationFrame(state.animationId);
    state.animationId=0;
    if(state.audioContext){state.audioContext.close().catch(()=>{});state.audioContext=null;}
  }
  function drawWave() {
    const canvas=$('recordWave');const ctx=canvas.getContext('2d');
    if(!ctx)return;
    const buffer=new Uint8Array(state.analyser?.fftSize || 1024);
    const tick=()=>{
      ctx.clearRect(0,0,canvas.width,canvas.height);
      ctx.fillStyle='#eff9ed';ctx.fillRect(0,0,canvas.width,canvas.height);
      ctx.strokeStyle='#c8ebce';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(0,canvas.height/2);ctx.lineTo(canvas.width,canvas.height/2);ctx.stroke();
      if(state.analyser)state.analyser.getByteTimeDomainData(buffer);
      ctx.strokeStyle='#20944b';ctx.lineWidth=3;ctx.beginPath();
      for(let x=0;x<canvas.width;x++){
        const sample=buffer[Math.floor(x*buffer.length/canvas.width)] || 128;
        const y=canvas.height/2+((sample-128)/128)*canvas.height*.37;
        if(x===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);
      }
      ctx.stroke();
      if(state.recorder?.state==='recording')state.animationId=requestAnimationFrame(tick);
    };
    tick();
  }
  async function startRecording(target) {
    if(state.recorder && state.recorder.state==='recording')return toast('Már folyamatban van egy hangfelvétel.','warning');
    if(!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder)
      return toast('A böngésző vagy a kapcsolat nem támogatja a mikrofonrögzítést. Használj localhostot vagy HTTPS-t.','error');
    try {
      const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true}});
      state.mediaStream=stream;
      const types=['audio/webm;codecs=opus','audio/mp4','audio/webm','audio/ogg;codecs=opus'];
      const mime=types.find(t=>MediaRecorder.isTypeSupported(t));
      const recorder=new MediaRecorder(stream,mime?{mimeType:mime}:undefined);
      const chunks=[];state.recordTarget=target;state.recorder=recorder;state.recordSeconds=0;
      recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};
      recorder.onerror=()=>{toast('Hiba a hangfelvétel közben.','error');stopRecorderTracks();};
      recorder.onstop=async()=>{
        const blob=new Blob(chunks,{type:recorder.mimeType||'audio/webm'});
        const ext=recorder.mimeType.includes('mp4')?'m4a':recorder.mimeType.includes('ogg')?'ogg':'webm';
        const file=new File([blob],`${target==='meeting'?'meeting':'sample'}_${Date.now()}.${ext}`,{type:blob.type});
        if(target==='meeting'){setMeetingFile(file,true);toast('Hangfelvétel elkészült, feldolgozásra küldhető.');}
        else {
          state.recordedSampleFile=file;$('sampleFile').value='';
          $('samplePreview').src=URL.createObjectURL(file);$('samplePreview').hidden=false;
          toast('Hangminta felvéve; hozzájárulás után feltölthető.');
        }
        stopRecorderTracks();state.recorder=null;state.recordTarget=null;
        $('recordStart').disabled=false;$('recordStop').disabled=true;
        $('sampleRecordStart').disabled=false;$('sampleRecordStop').disabled=true;
        $('recordStatus').textContent='Felvétel elkészült';
        all('.record-studio').forEach(el=>el.classList.remove('is-recording'));
      };
      recorder.start(1000);
      $('recordStart').disabled=true;$('recordStop').disabled=false;
      $('sampleRecordStart').disabled=true;$('sampleRecordStop').disabled=false;
      $('recordStatus').textContent='Felvétel folyamatban';
      all('.record-studio').forEach(el=>el.classList.add('is-recording'));
      if(target==='meeting'){
        const Context=window.AudioContext||window.webkitAudioContext;
        if(Context){state.audioContext=new Context();const source=state.audioContext.createMediaStreamSource(stream);
          state.analyser=state.audioContext.createAnalyser();state.analyser.fftSize=1024;source.connect(state.analyser);drawWave();}
      }
      state.recordTimerId=setInterval(()=>{
        state.recordSeconds++;
        const value=fmtSeconds(state.recordSeconds);
        $('recordTimer').textContent=value;$('sampleRecordTimer').textContent=value;
        if(target==='sample' && state.recordSeconds>=88){toast('A hangmintafelvétel 90 másodperces korlátja közeleg.');stopRecording();}
      },1000);
    }catch(err){stopRecorderTracks();state.recorder=null;toast('Mikrofon: '+err.message,'error');}
  }
  function stopRecording() { if(state.recorder?.state==='recording')state.recorder.stop(); }

  async function refreshSystem(notify=false) {
    if(!state.session)return;
    let healthy=false, omegaError='';
    try {
      await api('/health/live');$('stateMeetingApi').textContent='Elérhető';
      const status=await api('/health/omegaai');
      healthy=!!status.omegaAiOnline;
      $('stateOmega').textContent=healthy?(status.ready?'Online · modellek elérhetők':'Online · beállítás ellenőrzendő'):'Nem elérhető';
      $('stateOmega').classList.toggle('offline',!healthy);
      const model=status.modelAvailability || {};
      $('stateDevice').textContent=`Whisper: ${model.whisper?'igen':'nem'} · pyannote: ${model.pyannote?'igen':'nem'} · Qwen: ${model.qwen?'igen':'nem'}`;
    }catch(err){omegaError=String(err.message||'HTTP hiba').slice(0,180);$('stateOmega').textContent='Kapcsolati hiba: '+omegaError;$('stateOmega').classList.add('offline');$('stateMeetingApi').textContent='Elérhető';if(notify)toast(omegaError,'warning');}
    state.status.omega=healthy;
    $('connectionText').textContent=healthy?'OmegaAI elérhető':(omegaError?'API-kapcsolati hiba':'OmegaAI nem elérhető');
    $('connectionDot').className=`status-dot ${healthy?'is-good':'is-bad'}`;
    try {
      const queue=await api('/queue');state.status.queue=queue;
      const active=queue.activeJobs ?? 0, waiting=queue.waitingJobs ?? 0, cap=queue.capacity ?? 0;
      $('queueInfo').innerHTML=`<div><b>Aktív hangfeldolgozások:</b> ${Number(active)}</div><div><b>Várakozó feladatok:</b> ${Number(waiting)}</div><div><b>Munkasor teljes kapacitása:</b> ${Number(cap)}</div><div><b>Max. párhuzamos hangfeldolgozás:</b> ${Number(queue.maxParallelAudioJobs??1)}</div>`;
      if(!state.currentJob || done(state.currentJob.status)) $('statRunning').textContent=String(active);
    }catch(err){$('queueInfo').textContent='Munkasor lekérdezési hiba: '+String(err.message||'ismeretlen hiba').slice(0,200);}
  }
  const refreshAll=()=>Promise.allSettled([refreshSystem(),loadPeople()]);

  function setupListeners() {
    $('loginForm').addEventListener('submit',login);
    $('registerForm').addEventListener('submit',register);
    $('forgotForm').addEventListener('submit',forgot);
    $('resendForm').addEventListener('submit',resend);
    $('resetForm').addEventListener('submit',reset);
    $('changeForm').addEventListener('submit',change);
    $('changePasswordBtn').addEventListener('click',()=>showLogin('change'));
    $('closeChange').addEventListener('click',()=>{ $('loginBackdrop').hidden=true;$('loginBackdrop').style.display='none'; });
    all('[data-auth-mode]').forEach(button=>button.addEventListener('click',()=>authMode(button.dataset.authMode)));
    $('logoutBtn').addEventListener('click',logout);
    $('connectionPill').addEventListener('click',()=>nav('system'));
    $('menuBtn').addEventListener('click',()=>$('sidebar').classList.toggle('is-open'));
    document.addEventListener('change',ev=>{
      const select=ev.target.closest('[data-segment-person]');
      if(!select)return;
      for(const other of all('[data-segment-person]')) {
        if(other.dataset.segmentPerson===select.dataset.segmentPerson)other.value=select.value;
      }
    });
    document.addEventListener('click',ev=>{
      const btn=ev.target.closest('[data-nav]');if(btn)nav(btn.dataset.nav);
      const act=ev.target.closest('[data-action]');if(act?.dataset.action==='go-record'){nav('new');sourceMode('record');}
      if(act?.dataset.action==='go-upload'){nav('new');sourceMode('upload');}
      const job=ev.target.closest('[data-open-job]');if(job)openJob(job.dataset.openJob);
      const deleteBtn=ev.target.closest('[data-delete-job]');if(deleteBtn)deleteJob(deleteBtn.dataset.deleteJob);
      const person=ev.target.closest('[data-person-id]');if(person)selectPerson(person.dataset.personId);
      const delperson=ev.target.closest('[data-delete-person]');if(delperson)deletePerson(delperson.dataset.deletePerson);
      const playclip=ev.target.closest('[data-play-clip]');if(playclip)playClip(Number(playclip.dataset.playClip));
      const playspeaker=ev.target.closest('[data-play-speaker]');if(playspeaker)playClip(speakerClipIndex(playspeaker.dataset.playSpeaker));
      const assign=ev.target.closest('[data-approve-segment]');if(assign)approveSingleSpeaker(assign.dataset.approveSegment);
      const playsample=ev.target.closest('[data-play-sample]');if(playsample)playSample(playsample.dataset.playSample);
      const delsample=ev.target.closest('[data-delete-sample]');if(delsample)removeSample(delsample.dataset.deleteSample);
    });
    $('uploadTab').addEventListener('click',()=>sourceMode('upload'));
    $('recordTab').addEventListener('click',()=>sourceMode('record'));
    $('dropzone').addEventListener('click',()=>$('meetingFile').click());
    $('dropzone').addEventListener('keydown',e=>{if(['Enter',' '].includes(e.key)){e.preventDefault();$('meetingFile').click();}});
    ['dragenter','dragover'].forEach(type=>$('dropzone').addEventListener(type,e=>{e.preventDefault();$('dropzone').classList.add('dragover');}));
    ['dragleave','drop'].forEach(type=>$('dropzone').addEventListener(type,e=>{e.preventDefault();$('dropzone').classList.remove('dragover');}));
    $('dropzone').addEventListener('drop',e=>{if(e.dataTransfer.files[0])setMeetingFile(e.dataTransfer.files[0]);});
    $('meetingFile').addEventListener('change',e=>setMeetingFile(e.target.files[0]));
    $('clearFile').addEventListener('click',()=>setMeetingFile(null));
    $('recordStart').addEventListener('click',()=>startRecording('meeting'));
    $('recordStop').addEventListener('click',stopRecording);
    $('sampleRecordStart').addEventListener('click',()=>startRecording('sample'));
    $('sampleRecordStop').addEventListener('click',stopRecording);
    $('sampleFile').addEventListener('change',()=>{state.recordedSampleFile=null;$('samplePreview').hidden=true;});
    $('uploadForm').addEventListener('submit',submitMeeting);
    $('lookupBtn').addEventListener('click',()=>openJob($('lookupJob').value.trim()));
    $('restoreHiddenJobs').addEventListener('click',restoreHiddenJobs);
    $('deleteCurrentJob').addEventListener('click',()=>state.currentJobId && deleteJob(state.currentJobId));
    $('lookupJob').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();openJob(e.target.value.trim());}});
    $('refreshJob').addEventListener('click',()=>state.currentJobId&&pollJob(state.currentJobId));
    $('resumeSummaryBtn').addEventListener('click',resumeSummary);
    $('cancelJob').addEventListener('click',async()=>{
      if(!state.currentJobId || !confirm('Megszakítod ezt a hangfeldolgozást?'))return;
      try{await api(`/meetings/${state.currentJobId}/cancel`,{method:'POST'});await pollJob(state.currentJobId);}
      catch(err){toast(err.message,'error');}
    });
    all('[data-result-tab]').forEach(el=>el.addEventListener('click',()=>resultTab(el.dataset.resultTab)));
    $('transcriptSearch').addEventListener('input',renderTranscript);
    $('suggestedNamesInTranscript').addEventListener('change',renderTranscript);
    $('copyTranscript').addEventListener('click',async()=>{try{await navigator.clipboard.writeText(state.transcript);toast('Átirat másolva.');}catch{toast('A másolás nem sikerült.','error');}});
    $('downloadTranscript').addEventListener('click',()=>download(`atirat_${state.currentJobId || 'megbeszeles'}.txt`,state.transcript));
    $('downloadSummary').addEventListener('click',()=>download(`osszesito_${state.currentJobId || 'megbeszeles'}.md`,state.summary));
    $('regenerateSummary').addEventListener('click',()=>regenerateSummary());
    $('shareSummary').addEventListener('click',shareSummary);
    for(const id of ['voiceConsentSegments','voiceConsentMatching']) {
      $(id).addEventListener('change',ev=>{
        state.voiceConsent=ev.target.checked;
        for(const other of ['voiceConsentSegments','voiceConsentMatching'])$(other).checked=state.voiceConsent;
      });
    }
    $('downloadSegments').addEventListener('click',()=>download(`szakaszok_${state.currentJobId || 'megbeszeles'}.json`,state.lastSegments.length?JSON.stringify(state.lastSegments,null,2):'', 'application/json;charset=utf-8'));
    $('suggestBtn').addEventListener('click',()=>suggestPeople());
    $('approveBtn').addEventListener('click',approveMatches);
    $('personForm').addEventListener('submit',addPerson);
    $('reloadPeople').addEventListener('click',loadPeople);
    $('closeSampleManager').addEventListener('click',()=>{state.selectedPersonId=null;$('sampleManager').hidden=true;});
    $('enrollBtn').addEventListener('click',enrollSample);
    $('refreshSystem').addEventListener('click',()=>refreshSystem(true));
    window.addEventListener('beforeunload',()=>{stopJobMonitoring();stopRecorderTracks();});
  }
  function start() {
    setupListeners();
    $('releaseStamp').textContent='HTML '+RELEASE;
    $('todayDate').textContent = new Intl.DateTimeFormat('hu-HU',{year:'numeric',month:'long',day:'numeric'}).format(new Date());
    const now=new Date(); const localTime=new Date(now.getTime()-now.getTimezoneOffset()*60000).toISOString().slice(0,16);
    $('meetingDate').value=localTime;
    $('meetingTitle').value=`Megbeszélés – ${new Intl.DateTimeFormat('hu-HU',{year:'numeric',month:'2-digit',day:'2-digit'}).format(now)}`;
    // A bejelentkezést az első valódi API-ellenőrzés után engedjük feloldani.
    checkSession();
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);
  else start();
})();
