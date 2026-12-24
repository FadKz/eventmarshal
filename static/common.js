// Shared helpers for EventMarshal.
const EM = {
  context: document.body.dataset.eventContext || '',
  workspaceMode: document.body.dataset.eventMode || '',
  workspaceChanging: false,
  checkContext(response, data) {
    const context = response.headers.get('X-Event-Context') || data?.workspace?.context;
    if (data?.code === 'workspace_changed' || (context && EM.context && context !== EM.context)) {
      if (!EM.workspaceChanging) {
        EM.workspaceChanging = true;
        location.reload();
      }
    }
    if (EM.workspaceChanging) {
      const error = new Error('The event dataset changed. Reloading this page.');
      error.status = 409;
      error.code = 'workspace_changed';
      throw error;
    }
    if (context) EM.context = context;
  },
  tokenKey: (role, st) => 'eventmarshal:token:' + role + (st ? ':' + st : ''),
  async api(path, opts, token) {
    opts = opts || {};
    const h = {'Content-Type': 'application/json'};
    if (EM.workspaceChanging) EM.checkContext({headers: {get: () => null}});
    if (token) h['X-Token'] = token;
    if (opts.body && EM.context) h['X-Event-Context'] = EM.context;
    const k = new URLSearchParams(location.search).get('key'); if (k) h['X-Key'] = k;     // shared public links carry a key
    const url = new URL(path, location.origin);
    if (['/api/public','/api/board'].includes(url.pathname) &&
      (EM.nav.query.get('names')==='0' || (EM.nav.compact && !EM.nav.query.has('key')))) url.searchParams.set('names','0');
    const accessRevision = EM.profile.revision;
    const r = await EM.profile.fetch(url.pathname + url.search, {method: opts.body ? 'POST' : 'GET', headers: h, body: opts.body ? JSON.stringify(opts.body) : undefined, signal: opts.signal, cache: 'no-store', credentials: 'same-origin'});
    let j = {};
    try { j = await r.json(); } catch (e) {}
    if (accessRevision !== EM.profile.revision && !['/api/access/login','/api/access/passkeys/login','/api/access/email/verify','/api/access/logout','/api/access/impersonate','/api/access/impersonate/end'].includes(url.pathname)) throw EM.profile.error();
    EM.profile.check(r,j,url.pathname,EM.profile.context);
    EM.checkContext(r, j);
    if (!r.ok) {
      const err = new Error(j.error || ('HTTP ' + r.status));
      err.status = r.status;
      err.code = j.code;
      if (j.code === 'preliminary_sheets_missing') err.details = {missing:j.missing, review_token:j.review_token};
      throw err;
    }
    if (url.pathname === '/api/access/login' && EM.profile.hosted) { EM.profile.transitioning=true; EM.profile.clearView('Opening your profile.'); EM.profile.identity=null; EM.profile.loaded=false; EM.profile.clearToken(); EM.profile.clearLegacy(); EM.profile.context = r.headers.get('X-Access-Context') || j.context || ''; EM.profile.signalChange(); }
    return j;
  },
  mmss(s) { s = Math.max(0, Math.floor(s)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); },
  esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c])); },
  memberList(i = {}) { return Array.isArray(i.members) ? i.members.map((m, n) => typeof m === 'string' ? {id: n + 1, name: m, coach: 0} : m) : [1, 2].map(id => ({id, name: i['p' + id] || '', coach: i['coach' + id] || 0})); },
  members(i = {}) { const names = EM.memberList(i).map(m => m.name).filter(Boolean); return names.length > 2 ? names.slice(0, -1).join(', ') + ' and ' + names.at(-1) : names.join(' and '); },
  finalStatus(f = {}) { return f?.status || (f?.active ? 'pitch' : ''); },
  finalLabel(f = {}) { return ({prepared: 'Finalists selected', ready: 'Ready for the stage', pitch: 'Final pitch', collecting: 'Judges are scoring', review: 'Judges are confirming results', completed: 'Final results published'})[EM.finalStatus(f)] || 'The Final'; },
  beep(n) {
    try {
      const a = EM._ac || (EM._ac = new (window.AudioContext || window.webkitAudioContext)());
      for (let k = 0; k < n; k++) {
        const o = a.createOscillator(), g = a.createGain();
        o.connect(g); g.connect(a.destination); o.frequency.value = 880;
        const t = a.currentTime + k * 0.35; g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.4, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.28);
        o.start(t); o.stop(t + 0.3);
      }
    } catch (e) {}
  },
  STEPS: ['Discover', 'Solution at Work', 'Solve', 'Close']
};

// One effective identity per tab. A child profile token never enters a URL or localStorage.
EM.profile = {
  identity: null, context: '', loaded: false, locked: false, transitioning: false, revision: 0,
  pending: null, hooks: {}, controllers: new Set(), polling: false,
  get hosted() { return document.body.dataset.scoped === '1'; },
  get token() { return this.hosted ? sessionStorage.getItem('eventmarshal:profile-token') || '' : ''; },
  get isPreview() { return this.identity?.impersonation?.mode === 'preview'; },
  get active() { return !this.locked && !this.transitioning; },
  label(role) { return ({guest:'Guest',participant:'Participant',judge:'Judge',desk:'Organizer',organizer:'Organizer',operator:'Engagement Operator',scoring:'Scoring Desk',admin:'Admin',registration:'Registration',home:'Home'})[role] || 'Profile'; },
  error(message='Your profile changed. Sign in again.', code='access_changed') { const error=new Error(message);error.code=code;error.status=code==='preview_read_only'?403:code==='profile_expired'?401:409;return error; },
  clearLegacy() {
    for (const key of Object.keys(localStorage)) if (key.startsWith('eventmarshal:token:') || key.startsWith('eventmarshal:judge-identity:') || key === 'eventmarshal:judgeName') localStorage.removeItem(key);
  },
  signalChange() { try { localStorage.setItem('eventmarshal:access-event',Date.now()+':'+Math.random()); } catch (error) {} },
  clearToken() { sessionStorage.removeItem('eventmarshal:profile-token');sessionStorage.removeItem('eventmarshal:profile-context'); },
  clearView(message) {
    this.revision++;
    EM.operations?.clear();
    for (const controller of this.controllers) controller.abort();
    EM.closeHelp?.();
    if(EM.nav.draftDialog?.open)EM.nav.draftDialog.close('stay');
    EM.nav.render();
    this.hooks.onEnd?.(message);
    document.querySelectorAll('input[type="password"]').forEach(input=>{input.value='';});
  },
  invalidate(message='Your profile changed in another tab. Sign in again.') {
    if (this.locked) return;
    this.locked=true;this.lockMessage=message;this.transitioning=false;this.clearView(message);this.identity=null;
    this.render(message);
  },
  check(response, data, path, expected) {
    if (!this.hosted) return;
    if (data?.code==='access_changed' || data?.code==='profile_expired') {
      this.invalidate(data.code==='profile_expired'?'This profile has ended. Return to Admin or sign in again.':'Your access has changed. Sign in again or ask the Event Desk for help.');
      throw this.error(data.error, data.code);
    }
    if(data?.code==='dashboard_forbidden' && this.identity?.authenticated){
      this.invalidate('Your access has changed. Open Home to check your assigned dashboards.');
      throw this.error(data.error);
    }
    const context=response.headers.get('X-Access-Context') || (path.startsWith('/api/access/') ? data?.context : '') || '';
    const transition=['/api/access/login','/api/access/passkeys/login','/api/access/email/verify','/api/access/logout','/api/access/impersonate','/api/access/impersonate/end'].includes(path);
    if (!transition && expected && context && expected!==context) { this.invalidate();throw this.error(); }
    if (response.status===401 && expected && path!=='/api/access/login') { this.invalidate('Your sign-in has ended. Sign in again.');throw this.error('Your sign-in has ended.','profile_expired'); }
  },
  async session(refresh=false, dashboard=EM.nav.dashboard) {
    if (!this.hosted) return EM.staff.session();
    if (this.locked || this.transitioning) throw this.error();
    if (this.loaded && !refresh) return this.identity;
    if (this.pending) return this.pending;
    this.pending=(async()=>{
      const revision=this.revision, headers={};
      const token=this.token, expected=this.context || (token ? sessionStorage.getItem('eventmarshal:profile-context') || '' : '');
      if (token) headers['X-Profile-Token']=token;
      else if (dashboard) headers['X-Dashboard']=dashboard;
      if (expected) headers['X-Access-Context']=expected;
      const response=await fetch('/api/access/me',{headers,credentials:'same-origin',cache:'no-store'});
      const data=await response.json();
      if (revision!==this.revision) throw this.error();
      this.check(response,data,'/api/access/me',expected);EM.checkContext(response,data);
      if (!response.ok) { const error=new Error(data.error || 'Cannot check your profile.');error.status=response.status;throw error; }
      if (this.identity?.authenticated && !data.authenticated) {this.invalidate('Your sign-in has ended. Sign in again.');throw this.error();}
      this.identity=data;this.context=response.headers.get('X-Access-Context') || data.context || '';this.loaded=true;
      this.render();return data;
    })();
    try {return await this.pending;} finally {this.pending=null;}
  },
  async fetch(path,opts={}) {
    const url=new URL(path,location.origin);
    if(url.origin!==location.origin) throw new Error('Use an event resource from this site.');
    const pathname=url.pathname, login=pathname==='/api/access/login';
    const exit=['/api/access/logout','/api/access/impersonate/end'].includes(pathname);
    const publicPath=['/api/info','/api/public','/api/board','/api/stations'].includes(pathname);
    if (this.hosted && !login && !exit && !publicPath) await this.session();
    if (this.hosted && !this.active && !login && !exit) throw this.error();
    if (this.hosted && this.isPreview && (opts.method || 'GET')!=='GET' && !['/api/sync','/api/access/login','/api/access/logout','/api/access/impersonate/end','/api/access/impersonate','/api/assistant/message','/api/assistant/cancel','/api/assistant/reset'].includes(pathname)) throw this.error('Preview is read-only. Return to Admin to make changes.','preview_read_only');
    const headers={...(opts.headers || {})};
    if(this.hosted) {
      for(const name of Object.keys(headers)) {
        if(['x-token','x-profile-token','x-access-context','x-dashboard'].includes(name.toLowerCase())) delete headers[name];
      }
      if(!login){
        if(this.token)headers['X-Profile-Token']=this.token;
        else if(EM.nav.dashboard)headers['X-Dashboard']=EM.nav.dashboard;
        if(this.context)headers['X-Access-Context']=this.context;
      }
    }
    if(EM.context)headers['X-Event-Context']=EM.context;
    const controller=new AbortController(), revision=this.revision, expected=login?'':this.context;
    const abort=()=>controller.abort();if(opts.signal){if(opts.signal.aborted)abort();else opts.signal.addEventListener('abort',abort,{once:true});}
    this.controllers.add(controller);
    try {
      const response=await fetch(url.pathname+url.search,{...opts,headers,signal:controller.signal,credentials:'same-origin',cache:'no-store'});
      if(revision!==this.revision && !login && !exit)throw this.error();
      this.check(response,null,pathname,expected);EM.checkContext(response);
      return response;
    } finally {this.controllers.delete(controller);opts.signal?.removeEventListener('abort',abort);}
  },
  async mount(options={}) {
    this.hooks={...this.hooks,...options};
    if(!this.hosted || !EM.nav.trackProfile)return null;
    if(!this.polling){this.polling=true;setInterval(()=>{if(!document.hidden && this.active && this.loaded)this.session(true).catch(()=>{});},5000);}
    try {const identity=await this.session();this.render();return identity;} catch(error){this.render(error.message);return null;}
  },
  render(message='') {
    EM.nav.render(message);
  },
  async allowChange() {return !this.hooks.beforeChange || (await this.hooks.beforeChange())!==false;},
  async start(target) {
    if(!await this.allowChange())return false;
    const result=await EM.api('/api/access/impersonate',{body:target});
    this.transitioning=true;this.clearView('Opening the selected profile.');
    sessionStorage.setItem('eventmarshal:profile-token',result.profile_token);sessionStorage.setItem('eventmarshal:profile-context',result.context);
    this.context=result.context;this.identity=result.identity;location.assign(result.next);return result;
  },
  async end() {
    if(!await this.allowChange())return false;
    if(!this.token){location.assign('/admin');return;}
    try {
      const result=await EM.api('/api/access/impersonate/end',{body:{}});
      this.transitioning=true;this.clearView('Returning to Admin.');this.clearToken();this.context=result.context;this.identity=result.identity;location.assign('/admin');
    } catch(error) {
      if(error.code!=='profile_expired' && !this.locked)throw error;
      this.clearView('Returning to Admin.');this.clearToken();this.context='';this.identity=null;this.loaded=false;this.locked=false;this.lockMessage='';this.transitioning=false;
      const root=await this.session(false,'home');
      location.assign(root.authenticated && (root.role==='admin' || root.dashboards?.some(d=>d.role==='admin'))?'/admin':'/home');
    }
  },
  async recoverSavedWork() {
    const me=await this.session(true);
    if(me.role!=='admin' || me.impersonation || me.actor)throw new Error('Return to your Admin profile to recover saved work.');
    const saved=Object.keys(localStorage).filter(key=>/^eventmarshal:(?:workspace-draft|workspace-outbox|draft|outbox):/.test(key)).flatMap(key=>{try{return [{key,data:JSON.parse(localStorage.getItem(key))}];}catch{return [];}});
    if(!saved.length)throw new Error('There is no saved judge work on this device.');
    EM.saveFile(new Blob([JSON.stringify({export_only:true,saved},null,2)],{type:'application/json'}),'eventmarshal-device-recovery.json');
    return saved.length;
  },
  async signOut({switching=false}={}) {
    if(!await this.allowChange())return false;
    this.transitioning=true;this.clearView('Signing out.');
    try {
      if(this.locked && this.token){this.clearToken();this.context='';}
      await EM.api('/api/access/logout',{body:{}});
      this.clearToken();this.clearLegacy();this.identity=null;this.context='';this.loaded=false;this.signalChange();location.replace(switching?'/?switch=1':'/');
    } catch(error){this.locked=true;this.transitioning=false;this.lockMessage='Sign-out was not confirmed. Your private information is hidden. Retry Sign out.';this.render();throw error;}
  },
  previewControls(container, selector) {
    if(!this.isPreview || !container)return;
    const apply=()=>container.querySelectorAll(selector).forEach(control=>{if(!control.disabled)control.disabled=true;});apply();
    new MutationObserver(apply).observe(container,{childList:true,subtree:true,attributes:true,attributeFilter:['disabled']});
  }
};
window.addEventListener('storage',event=>{if(event.key==='eventmarshal:access-event' && EM.profile.hosted && EM.profile.loaded && (EM.profile.identity?.authenticated || EM.profile.token))EM.profile.invalidate();});
document.addEventListener('visibilitychange',()=>{if(!document.hidden && EM.profile.hosted && EM.profile.loaded && EM.profile.active)EM.profile.session(true).catch(()=>{});});

// Shared site navigation keeps the route and profile disclosures independent of content polling.
EM.nav = {
  path: location.pathname.replace(/\/$/, '') || '/',
  query: new URLSearchParams(location.search),
  localAccess: false,
  get compact() {return this.query.get('embed')==='1' || this.query.get('hdr')==='0' || window.top!==window;},
  get privateDisplay() {return this.compact || (['/live','/board'].includes(this.path) && this.query.has('key'));},
  get trackProfile() {return !this.privateDisplay || (this.compact && !this.query.has('key') && !!EM.profile.token);},
  get dashboard() {
    if (this.privateDisplay && ['/live','/board'].includes(this.path)) return '';
    if (/^\/judge(?:\/\d+)?$/.test(this.path)) return 'judge';
    return ({'/':'home','/index.html':'home','/home':'home','/event':'guest','/guest':'guest','/participant':'participant',
      '/admin':'admin','/desk':'home','/organizer':'organizer','/operator':'operator','/scoring':'scoring','/registration':'registration',
      '/board':'home','/live':'home'})[this.path] || '';
  },
  get page() {
    const labels={'/':'Sign in','/index.html':'Sign in','/home':'Home','/event':'Event information','/guest':'Event information','/participant':'My Event',
      '/admin':'Event Administration','/desk':'Scoring Desk','/organizer':'Event Operations','/operator':'Engagement Operator','/scoring':'Judging Operations',
      '/registration':'Registration Desk','/judge':'Judge stations','/live':'Live View','/board':'Scoreboard'};
    return document.body.dataset.navPage || labels[this.path] || (/^\/judge\/\d+$/.test(this.path) ? 'Station '+this.path.split('/').pop() : 'Event');
  },
  mount() {
    if(!document.getElementById('eventmarshal-profile-css')){
      const link=document.createElement('link');
      link.id='eventmarshal-profile-css';link.rel='stylesheet';link.href='/static/profile.css';document.head.append(link);
      const roleStyles=document.createElement('link');
      roleStyles.rel='stylesheet';roleStyles.href='/static/roles.css';document.head.append(roleStyles);
    }
    const nav=document.createElement('header');
    nav.id='eventmarshal-nav';nav.className='eventmarshal-nav';
    nav.dataset.display=this.compact?'compact':this.privateDisplay?'presenter':'site';
    if(['/live','/board'].includes(this.path))nav.dataset.screen=this.path.slice(1);
    nav.innerHTML='<div class="eventmarshal-nav-inner">'+
      (this.compact?'':'<div class="eventmarshal-nav-brand">'+this.mark()+'</div>')+
      '<span id="workspace-badge" class="eventmarshal-nav-rehearsal" aria-label="Rehearsal — sample data" title="Rehearsal — sample data" hidden>Rehearsal</span>'+
      (this.compact?'':'<nav class="eventmarshal-nav-current" aria-label="Site navigation"></nav><div class="eventmarshal-nav-account"></div>')+
      '</div>';
    document.body.prepend(nav);
    this.element=nav;
    this.brand=nav.querySelector('.eventmarshal-nav-brand');
    this.current=nav.querySelector('.eventmarshal-nav-current');
    this.account=nav.querySelector('.eventmarshal-nav-account');
    document.addEventListener('click',event=>{
      if(this.open && !this.open.contains(event.target))this.closeMenu();
    });
    document.addEventListener('focusin',event=>{
      if(this.open && !this.open.contains(event.target))this.closeMenu();
    });
    nav.addEventListener('keydown',event=>{
      if(event.key==='Escape' && this.open){
        event.preventDefault();event.stopPropagation();this.closeMenu(true);
      }
    });
    const measure=()=>document.documentElement.style.setProperty('--eventmarshal-nav-height',nav.getBoundingClientRect().height+'px');
    if(typeof ResizeObserver!=='undefined')new ResizeObserver(measure).observe(nav);
    else window.addEventListener('resize',measure);
    this.measure=measure;
    this.render();
    if(EM.profile.hosted && this.trackProfile)EM.profile.mount();
  },
  // The event's own logo, set in Event basics, replaces the EventMarshal mark.
  // Room screens show the event name until there is one.
  mark() {
    const {eventLogo,eventLogoPlate,eventName}=document.body.dataset;
    if(eventLogo)return '<img class="eventmarshal-nav-logo" data-plate="'+EM.esc(eventLogoPlate || 'none')+'" src="'+EM.esc(eventLogo)+'" alt="'+EM.esc(eventName || 'Event')+'">';
    if(eventName)return '<strong>'+EM.esc(eventName)+'</strong>';
    return '<span class="eventmarshal-nav-mark" aria-hidden="true">EM</span><strong>EventMarshal</strong>';
  },
  closeMenu(focus=false) {
    if(!this.open)return;
    const menu=this.open;
    this.open=null;
    const toggle=menu.querySelector('[aria-expanded]');
    toggle.setAttribute('aria-expanded','false');
    menu.querySelector('.eventmarshal-nav-panel').hidden=true;
    if(focus)toggle.focus({preventScroll:true});
  },
  bindMenu(menu) {
    if(!menu)return;
    const toggle=menu.querySelector('[aria-expanded]');
    toggle.onclick=()=>{
      const wasOpen=this.open===menu;
      this.closeMenu();
      if(wasOpen)return;
      this.open=menu;
      toggle.setAttribute('aria-expanded','true');
      menu.querySelector('.eventmarshal-nav-panel').hidden=false;
    };
  },
  menu(panel, toggle, items, label='') {
    return '<div class="eventmarshal-nav-disclosure"><button type="button" class="eventmarshal-nav-toggle" aria-expanded="false" aria-controls="'+panel+'"'+label+'>'+
      toggle+'<span class="eventmarshal-nav-chevron" aria-hidden="true"></span></button><div id="'+panel+'" class="eventmarshal-nav-panel" hidden>'+items+'</div></div>';
  },
  link(href, label, current=false) {
    return '<a data-nav-link href="'+EM.esc(href)+'"'+(current?' aria-current="page"':'')+'>'+EM.esc(label)+'</a>';
  },
  dashboards(me) {
    if (!Array.isArray(me?.dashboards)) return [];
    return me.dashboards.filter(d => d && typeof d.label==='string' &&
      (d.role==='judge' ? /^\/judge\/\d+$/.test(d.url) : ({
        guest:['/event','/guest'],participant:['/participant'],admin:['/admin'],registration:['/registration'],
        organizer:['/organizer'],operator:['/operator'],scoring:['/scoring']
      })[d.role]?.includes(d.url)));
  },
  taskKey(me) {
    if (!me?.account_id || me.impersonation || EM.profile.token) return '';
    return 'eventmarshal:last-task:'+me.account_id+':'+me.account_revision+':'+EM.context;
  },
  remember(me) {
    const key=this.taskKey(me);
    if (!key || !this.dashboards(me).some(d=>d.url===this.path || (d.role==='guest' && this.dashboard==='guest'))) return;
    try {sessionStorage.setItem(key,this.path+location.hash);} catch (error) {}
  },
  resume(me) {
    const key=this.taskKey(me);
    if (!key) return null;
    try {
      const href=sessionStorage.getItem(key);
      return this.dashboards(me).find(d=>d.url===href?.split('#')[0]) ? href : null;
    } catch (error) {return null;}
  },
  home(me) {
    const homes={guest:['/guest','Guest'],participant:['/participant','Participant'],desk:['/desk','Scoring Desk'],admin:['/admin','Admin'],registration:['/registration','Registration Desk']};
    if(me?.role==='judge' && Number.isInteger(me.station) && me.station>0)return ['/judge/'+me.station,'Station '+me.station];
    return homes[me?.role];
  },
  entries(me, locked) {
    if(locked || this.privateDisplay)return '';
    const links=[];
    const views=[['/live','Live View'],['/board','Scoreboard']];
    if(!EM.profile.hosted && this.localAccess)links.push(['/','Home'],['/desk','Scoring Desk'],['/judge','Judge stations'],['/admin','Admin']);
    const home=this.home(me);
    if(home)links.push(home);
    if(me?.role==='admin')links.push(['/desk','Scoring Desk'],['/registration','Registration Desk']);
    let items=links.map(([href,label])=>this.link(href,label,href===this.path)).join('');
    if((me && me.role!=='registration') || this.localAccess)items+=views.map(([href,label])=>this.link(href+'?names=0',label,href===this.path)).join('');
    const help=this.help(me);
    if(help)items+='<button type="button" data-eventmarshal-help="'+help[0]+'" aria-haspopup="dialog">'+help[1]+'</button>';
    return items;
  },
  help(me) {
    const help={
      '/admin':['admin-help','Admin guide',['admin']],
      '/desk':['desk-help','Desk guide',['desk','admin']],
      '/guest':['guest-help','Guest guide',['guest']],
      '/participant':['participant-help','App guide',['participant']],
      judge:['judge-help','How to judge',['judge']]
    }[/^\/judge\/\d+$/.test(this.path)?'judge':
      ['/organizer','/scoring'].includes(this.path)?'/desk':this.path==='/event'?'/guest':this.path];
    if(!help || !me || !help[2].includes(me.role))return null;
    const trigger=document.getElementById(help[0]);
    return trigger && !trigger.closest('[hidden]') ? help : null;
  },
  update(node, html) {
    if(node.dataset.signature===html)return false;
    if(this.open && node.contains(this.open))this.closeMenu();
    node.dataset.signature=html;
    node.innerHTML=html;
    return true;
  },
  async action(control, run) {
    if(control.tagName==='A')control.setAttribute('aria-busy','true');
    else control.disabled=true;
    const error=this.account.querySelector('.eventmarshal-profile-error');
    if(error)error.textContent='';
    try {await run();}
    catch(problem){
      const currentError=this.account.querySelector('.eventmarshal-profile-error');
      if(currentError && !currentError.textContent)currentError.textContent=problem.message || 'Could not open this page. Try again.';
    } finally {
      if(control.tagName==='A')control.removeAttribute('aria-busy');
      else control.disabled=false;
    }
  },
  helpButton(help) {
    return help ? '<button type="button" data-eventmarshal-help="'+help[0]+'" aria-haspopup="dialog">'+help[1]+'</button>' : '';
  },
  async follow(href, guardedDashboard) {
    if (guardedDashboard && EM.profile.hooks.navigationBusy?.()) return;
    if (guardedDashboard && EM.profile.hooks.hasPendingWork?.()) {
      if (!this.draftDialog) {
        const dialog=document.createElement('dialog');
        dialog.className='card';
        dialog.setAttribute('aria-labelledby','eventmarshal-draft-title');
        dialog.innerHTML='<h2 id="eventmarshal-draft-title">You have saved judge work</h2>'+
          '<p>Your draft stays on this device until your sheet is accepted.</p>'+
          '<form method="dialog" class="row"><button class="btn ghost" value="stay" autofocus>Stay</button>'+
          '<button class="btn" value="switch">Keep draft and switch</button>'+
          '<a class="btn ghost" target="_blank" rel="noopener">Open other dashboard in a new tab</a></form>';
        dialog.querySelector('a').onclick=()=>dialog.close('stay');
        document.body.append(dialog);this.draftDialog=dialog;
      }
      const dialog=this.draftDialog;
      if (dialog.open) return;
      dialog.returnValue='stay';
      dialog.querySelector('a').href=href;
      const choice=await new Promise(resolve=>{
        dialog.addEventListener('close',()=>resolve(dialog.returnValue),{once:true});
        dialog.showModal();
      });
      if(choice!=='switch') return;
    } else if (!await EM.profile.allowChange()) return;
    this.closeMenu();
    this.remember(EM.profile.identity);
    location.assign(href);
  },
  render(message='') {
    if(!this.element)return;
    const nav=this.element;
    const badge=nav.querySelector('#workspace-badge');
    badge.hidden=EM.workspaceMode!=='rehearsal';
    nav.hidden=this.compact && badge.hidden;
    if(this.compact){this.measure();return;}
    const profile=EM.profile;
    const me=profile.identity?.authenticated && profile.active && !this.privateDisplay ? profile.identity : null;
    const locked=profile.hosted && profile.locked && !this.privateDisplay;
    const child=!!profile.token;
    const unified=profile.hosted && (Array.isArray(me?.dashboards) || child);
    const dashboards=child?[]:this.dashboards(me);
    const help=this.help(me);
    const entries=unified?dashboards.map(d=>this.link(d.url,d.label,d.role===me?.dashboard)).join(''):this.entries(me,locked);
    const brand=this.mark();
    const home=this.home(me);
    const homeUrl=profile.hosted?'/home':home?.[0] || '/';
    this.update(this.brand,this.privateDisplay || profile.transitioning ? brand :
      '<a data-nav-link href="'+homeUrl+'"'+(this.path==='/home'?' aria-current="page"':'')+'>'+brand+'</a>');
    const landing=this.path==='/' || this.path==='/index.html';
    const title='<span class="eventmarshal-nav-label">'+EM.esc(this.page)+'</span>';
    const switcher=entries && (!unified || dashboards.length>1) ?
      this.menu('eventmarshal-nav-links','<span>'+EM.esc(this.page)+'</span>',entries,
        unified?' aria-label="Switch dashboard from '+EM.esc(this.page)+'"':' aria-label="'+EM.esc(this.page)+' navigation"') :
      landing && !locked ? '' : title;
    this.update(this.current,switcher+(unified?this.helpButton(help):''));
    this.bindMenu(this.current.querySelector('.eventmarshal-nav-disclosure'));
    this.current.querySelectorAll('[data-eventmarshal-help]').forEach(button=>button.onclick=()=>{
      const trigger=document.getElementById(button.dataset.eventmarshalHelp);
      if(!trigger)return;
      this.helpReturn=button.closest('.eventmarshal-nav-disclosure')?.querySelector('[aria-expanded]') || button;
      this.closeMenu(true);
      try {trigger.click();} finally {this.helpReturn=null;}
    });
    document.body.classList.toggle('eventmarshal-nav-shared-help',!!help);
    let account='';
    if(me || locked){
      const mode=me?.impersonation?.mode;
      const role=profile.label(me?.dashboard || me?.role);
      const roles=dashboards.map(d=>profile.label(d.role)).join(', ');
      const name=locked?'Access changed':(me.account_label || me.label || role);
      const detail=(locked ? profile.lockMessage : message) || (mode==='preview'?'Preview — read-only. Changes are disabled.':mode==='support'?'Support mode — changes are recorded as Admin assistance.':'');
      const admin=!child && (dashboards.some(d=>d.role==='admin') || !unified && me?.role==='admin');
      const items=(roles?'<p class="eventmarshal-nav-roles">'+EM.esc(roles)+'</p>':'')+
        (admin?this.link('/admin#profiles','View as a person'):'')+
        (locked?this.link('/','Sign in again'):'<p class="eventmarshal-nav-roles">For password help, ask the Event Desk.</p><button type="button" data-profile="switch">Sign in as someone else</button>')+
        '<button type="button" data-profile="out">Sign out</button>';
      const initial=locked?'!':Array.from(name.trim())[0]?.toUpperCase() || '?';
      const identity='<span class="eventmarshal-nav-avatar" aria-hidden="true">'+EM.esc(initial)+'</span><span class="eventmarshal-profile-name"><strong>'+
        EM.esc(name)+'</strong>'+(locked?'':'<span>'+EM.esc(dashboards.length===1?profile.label(dashboards[0].role):role)+'</span>')+'</span>';
      account='<section id="eventmarshal-profile" class="eventmarshal-profile" data-mode="'+(mode==='preview'||mode==='support'?mode:'')+'" aria-label="Your profile">'+
        this.menu('eventmarshal-profile-actions',identity,items,' aria-label="'+EM.esc(locked?name:name+' · '+role)+'"')+
        (detail || child?'<div class="eventmarshal-profile-status">'+(detail?'<span role="status">'+EM.esc(detail)+'</span>':'')+
          (child?'<button type="button" data-profile="end">Return to Admin</button>':'')+'</div>':'')+
        '<p class="eventmarshal-profile-error" role="alert"></p></section>';
    }else if(!this.privateDisplay && !profile.transitioning){
      if(!profile.hosted && this.localAccess){
        account='<button class="eventmarshal-nav-signin" type="button" data-eventmarshal-local-signout>Sign out</button><p class="eventmarshal-profile-error" role="alert"></p>';
      }else if(landing){
        account='<a class="eventmarshal-nav-signin" href="#password" data-nav-link>Sign in</a>';
      }else account='<a class="eventmarshal-nav-signin" href="/" data-nav-link>Sign in</a>';
    }
    this.update(this.account,account);
    this.bindMenu(this.account.querySelector('.eventmarshal-nav-disclosure'));
    this.account.querySelectorAll('[data-profile]').forEach(button=>button.onclick=()=>this.action(button,()=>button.dataset.profile==='end' ?
      profile.end() : profile.signOut({switching:button.dataset.profile==='switch'})));
    const localSignOut=this.account.querySelector('[data-eventmarshal-local-signout]');
    if(localSignOut)localSignOut.onclick=()=>{
      const trigger=document.querySelector('[data-nav-signout]:not([hidden])');
      return this.action(localSignOut,async()=>{
        if(!await profile.allowChange())return;
        if(trigger)trigger.click();
        else {await EM.api('/api/site-logout',{body:{}});location.reload();}
      });
    };
    nav.querySelectorAll('[data-nav-link]').forEach(link=>{
      const follow=async event=>{
        if(event.type==='auxclick' && event.button!==1)return;
        if(event.metaKey || event.ctrlKey || event.shiftKey || event.type==='auxclick'){
          if(!profile.token) return;
          // A fresh tab has the parent cookie. Keep a preview or support navigation in this tab.
          event.preventDefault();
          return;
        }
        if(link.getAttribute('aria-busy')==='true'){event.preventDefault();return;}
        event.preventDefault();
        const href=link.getAttribute('href');
        await this.action(link,()=>this.follow(href,href==='/home' || dashboards.some(d=>d.url===href)));
      };
      link.onclick=follow;
      link.onauxclick=follow;
    });
    if(me)this.remember(me);
    this.measure();
  }
};
EM.nav.mount();
window.addEventListener('hashchange',()=>EM.nav.remember(EM.profile.identity));

// small version stamp on every page, so everyone can confirm they are on the same app and text
EM.stamp = function (v) {
  if (!v || typeof document === 'undefined') return;
  let el = document.getElementById('ppver');
  if (!el) { el = document.createElement('div'); el.id = 'ppver'; el.style.cssText = 'position:fixed;right:8px;bottom:2px;font:600 10px ui-monospace,Menlo,monospace;color:#8e8e93;opacity:.8;z-index:5;pointer-events:none'; (document.body || document.documentElement).appendChild(el); }
  el.textContent = 'app v' + v.app + ' · content v' + v.content + (v.content_source === 'edited' ? '*' : '');
};
EM.showWorkspace = function (mode) {
  if (!mode) return;
  EM.workspaceMode = mode;
  EM.nav.render();
};
EM.showWorkspace(EM.workspaceMode);
EM.refreshInfo = () => EM.api('/api/info').then(i => {
  EM.nav.localAccess = !EM.profile.hosted && !!i.authed;
  EM.showWorkspace(i.workspace?.mode || (i.rehearsal ? 'rehearsal' : 'live'));
  EM.stamp(i.version);
}).catch(() => {});
EM.refreshInfo();
if (['/', '/home', '/admin', '/participant', '/event', '/guest'].includes(location.pathname.replace(/\/$/, '') || '/')) {
  setInterval(EM.refreshInfo, 8000);
}

EM.focusedControl = function (container, el = document.activeElement) {
  if (!el || !container.contains(el)) return () => {};
  const attr = ['id', 'data-s', 'data-i', 'data-info', 'data-m', 'data-t', 'data-q', 'data-raise', 'data-fi', 'data-r', 'data-sa', 'data-a', 'data-k', 'data-sheet-download'].find(name => el.hasAttribute(name));
  if (!attr) return () => {};
  const value = el.getAttribute(attr);
  const station = el.getAttribute('data-st');
  const selection = typeof el.selectionStart === 'number' ? [el.selectionStart, el.selectionEnd] : null;
  return () => {
    const target = [...container.querySelectorAll('[' + attr + ']')].find(node => node.getAttribute(attr) === value && node.getAttribute('data-st') === station);
    if (!target || target.disabled) return;
    target.focus({preventScroll: true});
    if (selection) target.setSelectionRange(...selection);
  };
};

EM.finalClock = function (clock, secondsSinceUpdate = 0) {
  const seconds = Math.max(0, clock.round_left - (clock.running ? secondsSinceUpdate : 0));
  return {
    time: EM.mmss(Math.ceil(seconds)),
    label: seconds <= 0 ? 'Time is up' : clock.running ? 'Final pitch' : 'Final clock paused',
    ended: seconds <= 0
  };
};

// The local judging kit still accepts its organiser PIN. Hosted staff sessions
// come from the HttpOnly access cookie and never enter browser storage.
EM.staff = {
  get hosted() { return document.body.dataset.scoped === '1'; },
  get token() { return this.hosted ? null : localStorage.getItem(EM.tokenKey('desk')); },
  async session() {
    if (this.hosted) return EM.profile.session();
    return {authenticated: Boolean(this.token), role: 'admin', label: 'Organiser'};
  },
  async localLogin(pin) {
    if (this.hosted) throw new Error('Use the event sign-in page.');
    const result = await EM.api('/api/login', {body: {role: 'desk', pin}});
    localStorage.setItem(EM.tokenKey('desk'), result.token);
  },
  async signOut() {
    if (this.hosted) return EM.profile.signOut();
    localStorage.removeItem(EM.tokenKey('desk'));
  }
};

EM.saveFile = function (blob, name) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
};

EM.loadHelp = async function (panel, {token, path = '/api/help', title} = {}) {
  const esc = EM.esc;
  const moveFocus = panel.contains(document.activeElement);
  panel.innerHTML = '<p role="status">Loading help…</p>';
  if (moveFocus) panel.focus({preventScroll: true});
  try {
    const guide = await EM.api(path, null, token);
    if (!panel.isConnected || !panel.closest('dialog')?.open) return;
    if (title) title.textContent = guide.title;
    const downloads = guide.downloads.filter(file => /^[a-z0-9-]+$/.test(file.id) && file.url === '/api/resources/' + file.id);
    panel.innerHTML = '<p class="usage-summary">' + esc(guide.summary) + '</p><h3>Quick start</h3><ol class="usage-steps">' +
      guide.steps.map(step => '<li><strong>' + esc(step.title) + '</strong><p>' + esc(step.body) + '</p></li>').join('') + '</ol>' +
      guide.sections.map(section => '<details class="usage-topic"><summary>' + esc(section.title) + '</summary><ul>' +
        section.items.map(item => '<li>' + esc(item) + '</li>').join('') + '</ul></details>').join('') +
      (downloads.length ? '<h3 class="usage-download-title">Downloads</h3><div class="row usage-downloads">' + downloads.map(file =>
        '<button class="btn alt" type="button" data-help-resource="' + esc(file.id) + '">' + esc(file.label) + '</button>').join('') +
        '</div><p role="alert" class="usage-error"></p>' : '');
    for (const button of panel.querySelectorAll('[data-help-resource]')) {
      const file = downloads.find(entry => entry.id === button.dataset.helpResource);
      button.onclick = async () => {
        const error = panel.querySelector('[role="alert"]');
        button.disabled = true;
        error.textContent = '';
        try {
          if (EM.workspaceChanging) return;
          const response = await EM.profile.fetch(file.url, {headers: token ? {'X-Token': token} : {}, cache: 'no-store', credentials: 'same-origin'});
          EM.checkContext(response);
          if (!response.ok) { let data={};try{data=await response.json();}catch{}EM.profile.check(response,data,file.url,EM.profile.context);throw new Error('Resource unavailable'); }
          const blob = await response.blob();
          EM.checkContext(response);
          if (!panel.isConnected || !panel.closest('dialog')?.open) return;
          const filename = /filename="([^"/\\]+\.pdf)"/i.exec(response.headers.get('Content-Disposition') || '')?.[1];
          EM.saveFile(blob, filename || file.id + '.pdf');
        } catch {
          error.textContent = 'The PDF could not be downloaded. Try again or ask the scoring desk for a copy.';
        } finally {
          button.disabled = false;
        }
      };
    }
  } catch (error) {
    if (!panel.isConnected || error.code === 'workspace_changed') return;
    panel.innerHTML = '<p role="alert" class="usage-error">Could not load this guide.</p>' +
      '<button type="button" class="btn alt" data-help-retry>Try again</button>';
    panel.querySelector('[data-help-retry]').onclick = () => EM.loadHelp(panel, {token, path, title});
  }
};

EM.bindHelp = function (trigger, getToken = () => null, path = '/api/help') {
  trigger.setAttribute('aria-haspopup', 'dialog');
  trigger.onclick = () => {
    const returnFocus = EM.nav.helpReturn || trigger;
    const dialog = document.createElement('dialog');
    dialog.id = 'role-help-dialog';
    dialog.className = 'usage-dialog';
    dialog.setAttribute('aria-labelledby', 'role-help-title');
    dialog.innerHTML = '<header class="row"><h2 class="grow" id="role-help-title">' + EM.esc(trigger.textContent) +
      '</h2><button type="button" class="btn ghost">Close</button></header><div class="usage-content" tabindex="-1"></div>';
    const close = dialog.querySelector('button');
    close.onclick = () => dialog.close();
    dialog.addEventListener('cancel', event => { event.preventDefault(); dialog.close(); });
    dialog.addEventListener('close', () => {
      dialog.remove();
      if (returnFocus.isConnected && !returnFocus.closest('[hidden]')) returnFocus.focus({preventScroll: true});
    }, {once: true});
    document.body.append(dialog);
    dialog.showModal();
    close.focus({preventScroll: true});
    EM.loadHelp(dialog.querySelector('.usage-content'), {token: getToken(), path, title: dialog.querySelector('h2')});
  };
};

EM.closeHelp = function () {
  const dialog = document.getElementById('role-help-dialog');
  if (dialog?.open) dialog.close();
};

EM.copyInput = async function (input, status, label = 'Link') {
  try {
    await navigator.clipboard.writeText(input.value);
    status.textContent = label + ' copied.';
  } catch {
    input.focus();
    input.select();
    status.textContent = label + ' selected. Copy it from the field.';
  }
};

// Protected downloads always retain the tab's effective profile, including previews.
EM.download = async function(path, filename) {
  const revision=EM.profile.revision;
  const response=await EM.profile.fetch(path);
  if(!response.ok){let data={};try{data=await response.json();}catch{}EM.profile.check(response,data,new URL(path,location.origin).pathname,EM.profile.context);throw new Error(data.error || 'This download is unavailable.');}
  const blob=await response.blob();
  if(revision!==EM.profile.revision || !EM.profile.active)throw EM.profile.error();
  EM.saveFile(blob,filename || /filename="([^"/\\]+)"/i.exec(response.headers.get('Content-Disposition') || '')?.[1] || 'event-download.pdf');
};
document.addEventListener('click',async event=>{
  const link=event.target.closest('[data-resource],a[href^="/api/resources/"]');
  if(!link || (!EM.profile.hosted && !link.dataset.resource))return;event.preventDefault();
  let status=link.parentElement.querySelector('[data-download-status]');
  if(!status){status=document.createElement('span');status.dataset.downloadStatus='1';status.setAttribute('role','status');link.after(status);}
  status.textContent='Downloading…';
  try{await EM.download(link.dataset.resource ? '/api/resources/'+encodeURIComponent(link.dataset.resource) : link.getAttribute('href'));status.textContent='Downloaded.';}catch(error){if(status.isConnected)status.textContent=error.message;}
});

// Sidebar icon tiles: a colored rounded square with a stroke glyph beside each section, as on the landing page.
EM.icons = {
  today: 'M3 10 12 3l9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z',
  show: 'M4 6h16M4 12h16M4 18h10',
  msg: 'M4 5h16v11H8l-4 4z',
  quiz: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5M12 16.5h.01',
  qa: 'M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12zM8 12h.01M12 12h.01M16 12h.01',
  help: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 8v5M12 16.5h.01',
  people: 'M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM17 11a3 3 0 1 0 0-6M3 20c0-3 2.7-5 6-5s6 2 6 5M15 15c3 0 6 2 6 5',
  eye: 'M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  cal: 'M4 6h16v14H4zM4 10h16M8 3v5M16 3v5',
  doc: 'M6 3h9l4 4v14H6zM14 3v5h5M9 13h6M9 17h6',
  chart: 'M4 20V13h4v7M10 20V4h4v16M16 20V9h4v11',
  bell: 'M6 16V11a6 6 0 1 1 12 0v5l2 2H4zM10 21h4',
  globe: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3 12h18M12 3c2.5 3 2.5 15 0 18M12 3c-2.5 3-2.5 15 0 18',
  gear: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z',
  timer: 'M12 21a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM12 9v4l2 2M9 2h6',
  star: 'M12 3l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.3 6.8 19l1-5.8L3.5 9.2l5.9-.9z',
  trophy: 'M8 4h8v5a4 4 0 0 1-8 0zM8 6H4a3 3 0 0 0 4 4M16 6h4a3 3 0 0 1-4 4M12 13v4M8 21h8M9 17h6',
  sliders: 'M4 7h10M18 7h2M4 17h4M12 17h8M14 5v4M8 15v4',
  tv: 'M3 5h18v12H3zM8 21h8M12 17v4',
  dot: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z'
};
EM.navTiles = {
  overview: ['today', '#0a84ff'], home: ['today', '#0a84ff'], event: ['star', '#5e5ce6'], people: ['people', '#30d158'], profiles: ['eye', '#5e5ce6'],
  agenda: ['cal', '#ff453a'], content: ['doc', '#ff9f0a'], reports: ['chart', '#30b0c7'], notifications: ['bell', '#ff375f'],
  activity: ['globe', '#0a84ff'], system: ['gear', '#8e8e93'], ai: ['star', '#bf5af2'], run: ['timer', '#ff9f0a'], scores: ['star', '#ffd60a'],
  quiz: ['quiz', '#ff9f0a'], engagement: ['qa', '#bf5af2'], audience: ['qa', '#bf5af2'], participants: ['people', '#30d158'], display: ['show', '#5e5ce6'], design: ['tv', '#bf5af2'],
  final: ['trophy', '#ffd60a'], calib: ['sliders', '#30b0c7'], messages: ['msg', '#30b0c7'], attendees: ['help', '#ff453a']
};
EM.iconSvg = function (name, size = 16) {
  return '<svg aria-hidden="true" focusable="false" width="' + size + '" height="' + size + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="' + (EM.icons[name] || EM.icons.dot) + '"></path></svg>';
};
EM.decorateNav = function (nav) {
  for (const button of nav.querySelectorAll('button[data-t]')) {
    if (button.querySelector(':scope > .nav-tile')) continue;
    const [icon, color] = EM.navTiles[button.dataset.t] || ['dot', '#8e8e93'];
    const tile = document.createElement('span');
    tile.className = 'nav-tile';
    tile.setAttribute('aria-hidden', 'true');
    tile.style.setProperty('--tile', color);
    tile.innerHTML = EM.iconSvg(icon);
    button.prepend(tile);
    button.classList.add('has-tile');
  }
};
(function watchNavs() {
  const start = () => {
    for (const nav of document.querySelectorAll('.workspace-nav')) {
      EM.decorateNav(nav);
      new MutationObserver(() => EM.decorateNav(nav)).observe(nav, {childList: true, subtree: true});
    }
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
