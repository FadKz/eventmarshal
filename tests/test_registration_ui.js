const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {JSDOM}=require('jsdom');
const html=fs.readFileSync('static/registration.html','utf8');
const script=fs.readFileSync('static/registration.js','utf8');
const tick=()=>new Promise(resolve=>setImmediate(resolve));
async function fixture(people){
 const dom=new JSDOM(html,{url:'https://event.example.com/registration',runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window;const intervals=[];w.setInterval=(run,every)=>{intervals.push({run,every});return 0;};w.scrollTo=()=>{};
 w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
 w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event('close'));};
 let state={revision:'v1',roster_locked:false,rehearsal:true,teams:[
  {pair:1,partner:'Acme',station:2,round:1,scenario:'Customer A',members:[{id:1,name:'Zoë Example',checked_in:false,has_password:false},{id:2,name:'Sam Example',checked_in:true,checked_in_at:1800000000,has_password:true}]},
  {pair:10,partner:'Second company',station:3,round:2,scenario:'Customer B',members:[{id:1,name:'Alex Example',checked_in:false,has_password:true},{id:2,name:'',checked_in:false,has_password:false}]}
 ],...(people?{people}:{})};
 const calls=[];let pending,fail;
 w.confirm=()=>true;
 w.EM={esc:s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'),profile:{mount(){}},api:async(path,options)=>{
  if(!options)return structuredClone(state);
  const b=options.body;calls.push(b);if(pending)await pending;if(fail)throw fail;
  if(b.action==='checkin')for(const item of b.people||[b]){
   const person=state.teams.find(t=>t.pair===item.pair)?.members.find(p=>p.id===item.member);
   person.checked_in=b.checked_in;person.checked_in_at=b.checked_in?Date.now()/1000:null;
  }
  if(b.action==='walk_in'){const pair=Math.max(...state.teams.map(t=>t.pair))+1;state.teams.push({pair,partner:b.company||'',station:0,round:0,scenario:'',members:[{id:1,name:b.name,checked_in:b.checked_in,checked_in_at:Date.now()/1000,has_password:false}]});return {ok:true,pair,member:1,state:structuredClone(state)};}
  return {ok:true,state:structuredClone(state)};
 }};
 w.eval(script);await tick();
 return {w,doc:w.document,calls,close:()=>w.close(),hold:()=>new Promise(resolve=>{pending=new Promise(r=>resolve(r));}),fail:error=>{fail=error;},state,intervals,type(value){const input=w.document.querySelector('#registration-search');input.value=value;input.dispatchEvent(new w.Event('input'));},key(key){w.document.querySelector('#registration-search').dispatchEvent(new w.KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));}};
}

const names=f=>Array.from(f.doc.querySelectorAll('#registration-list .registration-who strong'),x=>x.textContent);
const plain=value=>JSON.parse(JSON.stringify(value));

test('search combines words, ignores accents, matches a team number exactly and forgives typos',async()=>{
 const f=await fixture();try{
  assert.deepEqual(names(f),['Alex Example','Zoë Example','Sam Example'],'people still waiting come first');
  f.type('zoe acme');assert.deepEqual(names(f),['Zoë Example']);
  f.type('1');assert.deepEqual(names(f),['Zoë Example','Sam Example']);
  f.type('Alxe');assert.deepEqual(names(f),['Alex Example']);
  assert.match(f.doc.querySelector('#registration-list').textContent,/Did you mean/);
  f.type('Nobody Known');assert.deepEqual(names(f),[]);
  assert.match(f.doc.querySelector('[data-add-typed]').textContent,/Add “Nobody Known” as a walk-in/);
 }finally{f.close();}
});

test('filters narrow the list and say when a match is outside them',async()=>{
 const f=await fixture();try{
  f.doc.querySelector('#registration-filter [data-filter=waiting]').click();
  assert.deepEqual(names(f),['Alex Example','Zoë Example']);
  f.type('Sam');assert.deepEqual(names(f),[]);
  f.doc.querySelector('[data-everyone]').click();assert.deepEqual(names(f),['Sam Example']);
 }finally{f.close();}
});

test('check-in sends one request for the named person and leaves a receipt with where to go',async()=>{
 const f=await fixture();try{
  let release;const wait=new Promise(r=>{release=r;});f.w.EM.api=((old)=>async(...args)=>{if(args[1])await wait;return old(...args);})(f.w.EM.api);
  const button=f.doc.querySelector('[data-action="checkin"][data-slot="1:1"]');button.click();button.click();
  assert.match(f.doc.querySelector('#registration-list').textContent,/Saving/);
  assert.equal(f.doc.querySelector('#registration-receipt').hidden,true,'nothing is claimed before it is saved');
  release();await tick();await tick();
  assert.deepEqual(plain(f.calls),[{action:'checkin',checked_in:true,pair:1,member:1,name:'Zoë Example'}]);
  const receipt=f.doc.querySelector('#registration-receipt');assert.equal(receipt.hidden,false);
  assert.match(receipt.textContent,/Zoë Example is checked in/);assert.match(receipt.textContent,/Station 2/);assert.match(receipt.textContent,/whole team is here/);
  assert.equal(f.doc.activeElement.id,'registration-receipt-title');
  f.doc.querySelector('#registration-next').click();assert.equal(receipt.hidden,true);assert.equal(f.doc.activeElement.id,'registration-search');
 }finally{f.close();}
});

test('Enter checks in the only match and is ready for the next name, but never guesses',async()=>{
 const f=await fixture();try{
  f.type('Example');f.key('Enter');await tick();
  assert.equal(f.calls.length,0);assert.match(f.doc.querySelector('#registration-status').textContent,/3 people match/);
  f.type('Alxe');f.key('Enter');await tick();assert.equal(f.calls.length,0,'a similar spelling needs a deliberate choice');
  f.key('ArrowDown');f.key('Enter');await tick();await tick();
  assert.equal(f.calls[0].name,'Alex Example');
  assert.equal(f.doc.querySelector('#registration-search').value,'');assert.equal(f.doc.activeElement.id,'registration-search');
  f.type('zoe');f.key('Enter');await tick();await tick();assert.equal(f.calls[1].name,'Zoë Example');
  f.type('sam');f.key('Enter');await tick();assert.equal(f.calls.length,2);
  assert.match(f.doc.querySelector('#registration-status').textContent,/already checked in/);
 }finally{f.close();}
});

test('a whole team is checked in with one press',async()=>{
 const f=await fixture();try{
  f.state.teams[0].members[1].checked_in=false;f.doc.querySelector('#refresh-registration').click();await tick();
  assert.equal(f.doc.querySelector('#registration-team').hidden,true);
  f.type('1');f.doc.querySelector('#registration-team button').click();await tick();await tick();
  assert.deepEqual(plain(f.calls),[{action:'checkin',checked_in:true,people:[{pair:1,member:1,name:'Zoë Example'},{pair:1,member:2,name:'Sam Example'}]}]);
  assert.match(f.doc.querySelector('#registration-receipt-title').textContent,/Zoë Example and Sam Example are checked in/);
 }finally{f.close();}
});

test('check-ins wait for a lost connection and are saved when it returns',async()=>{
 const f=await fixture();try{
  const flush=f.intervals.find(item=>item.every===5000).run;
  f.fail(new TypeError('Failed to fetch'));
  f.doc.querySelector('[data-action="checkin"][data-slot="1:1"]').click();await tick();await tick();
  assert.match(f.doc.querySelector('#registration-status').textContent,/No connection/);
  assert.match(f.doc.querySelector('#registration-list').textContent,/Not saved yet/);
  assert.equal(f.doc.querySelector('#registration-receipt').hidden,true);
  assert.equal(f.doc.querySelector('#total-present').textContent,'1','a waiting check-in is not counted');
  const leaving=new f.w.Event('beforeunload',{cancelable:true});f.w.dispatchEvent(leaving);assert.equal(leaving.defaultPrevented,true);
  f.fail(null);await flush();await tick();
  assert.equal(f.calls.length,2);assert.equal(f.state.teams[0].members[0].checked_in,true);
  assert.equal(f.doc.querySelector('#total-present').textContent,'2');
  assert.match(f.doc.querySelector('#registration-status').textContent,/Back online/);
 }finally{f.close();}
});

test('signing out names the check-ins that never reached the event',async()=>{
 const f=await fixture();try{
  f.fail(new TypeError('Failed to fetch'));
  f.doc.querySelector('[data-action="checkin"][data-slot="1:1"]').click();await tick();await tick();
  f.fail(Object.assign(new Error('Your sign-in has ended.'),{status:401}));
  await f.intervals.find(item=>item.every===5000).run();
  assert.match(f.doc.querySelector('#registration-status').textContent,/ended.*not saved: Zoë Example/);
  assert.equal(f.doc.querySelector('#registration-app').hidden,true);assert.equal(f.doc.querySelector('#registration-list').textContent,'');
 }finally{f.close();}
});

test('participant details show teammates and require confirmation to undo arrival',async()=>{
 const f=await fixture();try{
  f.doc.querySelector('[data-action="details"][data-slot="1:2"]').click();
  const panel=f.doc.querySelector('#registration-detail');assert.equal(panel.open,true);assert.match(panel.textContent,/Zoë Example/);
  f.w.confirm=()=>false;panel.querySelector('[data-action="checkin"]').click();await tick();assert.equal(f.calls.length,0);
  f.w.confirm=()=>true;panel.querySelector('[data-action="checkin"]').click();await tick();assert.equal(f.calls[0].checked_in,false);
 }finally{f.close();}
});

test('refusals keep the search and never claim a successful check-in',async()=>{
 const f=await fixture();try{
  f.fail(Object.assign(new Error('Zoë Example is no longer in this place. Search for them again.'),{status:409}));
  f.type('Zoë');
  f.doc.querySelector('#registration-list [data-action="checkin"]').click();await tick();await tick();
  assert.equal(f.doc.querySelector('#registration-search').value,'Zoë');assert.equal(f.doc.querySelector('#registration-receipt').hidden,true);
  assert.match(f.doc.querySelector('#registration-status').textContent,/Not saved: Zoë Example.*no longer in this place/);
  assert.equal(f.doc.querySelector('#registration-list [data-action="checkin"]').disabled,false);
 }finally{f.close();}
});

test('a replaced participant cannot inherit the previous arrival receipt',async()=>{
 const f=await fixture();try{
  f.doc.querySelector('[data-action="checkin"][data-slot="1:1"]').click();await tick();await tick();
  assert.equal(f.doc.querySelector('#registration-receipt').hidden,false);
  f.state.teams[0].members[0].name='Replacement Example';
  f.doc.querySelector('#refresh-registration').click();await tick();
  assert.equal(f.doc.querySelector('#registration-receipt').hidden,true);
 }finally{f.close();}
});

test('Help and notes is a bookmarkable destination',async()=>{
 const f=await fixture();try{
  f.doc.querySelector('#registration-desk-tab').click();
  assert.equal(f.w.location.hash,'#help');assert.equal(f.doc.querySelector('#registration-workspace').hidden,true);
  f.doc.querySelector('#registration-checkin-tab').click();assert.equal(f.w.location.hash,'#checkin');
 }finally{f.close();}
});

test('access recovery errors remain visible inside participant details',async()=>{
 const f=await fixture();try{
  f.doc.querySelector('[data-action="details"][data-slot="1:2"]').click();
  f.fail(Object.assign(new Error('Ask Admin to manage this staff password.'),{status:409}));
  f.doc.querySelector('#registration-detail [data-action="reset"]').click();await tick();await tick();
  assert.equal(f.calls[0].revision,'v1','password changes still need an up-to-date list');
  assert.equal(f.doc.querySelector('#registration-detail').open,true);
  assert.match(f.doc.querySelector('#registration-detail-error').textContent,/Ask Admin/);
 }finally{f.close();}
});

test('full teams explain unavailable moves inside details',async()=>{
 const f=await fixture();try{
  f.state.teams[1].members[1].name='Last arrival';
  f.doc.querySelector('#refresh-registration').click();await tick();
  f.doc.querySelector('[data-action="details"][data-slot="1:1"]').click();
  f.doc.querySelector('#registration-detail [data-action="move"]').click();
  assert.match(f.doc.querySelector('#registration-detail-error').textContent,/no open slots/i);
 }finally{f.close();}
});

test('a walk-in starts from the typed name and points at people already on the list',async()=>{
 const f=await fixture();try{
  f.type('Newcomer Person');f.doc.querySelector('[data-add-typed]').click();
  const form=f.doc.querySelector('#registration-form'),name=form.elements.participant;
  assert.equal(f.doc.querySelector('#registration-edit').open,true);assert.equal(name.value,'Newcomer Person');
  assert.equal(f.doc.querySelector('#registration-same-name').hidden,true);
  name.value='zoe example';name.dispatchEvent(new f.w.Event('input'));
  assert.equal(f.doc.querySelector('#registration-same-name').hidden,false);assert.equal(form.elements.same_name.required,true);
  f.doc.querySelector('#registration-lookalikes [data-action="checkin"]').click();await tick();await tick();
  assert.equal(f.doc.querySelector('#registration-edit').open,false);
  assert.equal(f.calls.length,1);assert.equal(f.calls[0].action,'checkin');assert.equal(f.calls[0].name,'Zoë Example');
 }finally{f.close();}
});

test('the QR card says when the phone has signed in',async()=>{
 const f=await fixture();try{
  const api=f.w.EM.api;f.w.EM.api=async(path,options)=>({...await api(path,options),...(options?{name:'Sam Example',qr_image:'data:,x',link:'https://event.example.com/join#x',expires_at:Date.now()/1000+300}:{})});
  f.doc.querySelector('[data-action="details"][data-slot="1:2"]').click();
  f.doc.querySelector('#registration-detail [data-action="qr"]').click();await tick();await tick();
  assert.equal(f.doc.querySelector('#registration-access').open,true);assert.equal(f.calls[0].name,'Sam Example');
  const watch=f.intervals.find(item=>item.every===3000).run;
  await watch();assert.equal(f.doc.querySelector('#registration-signed-in').hidden,true);
  f.state.teams[0].members[1].signed_in_at=Date.now()/1000;await watch();
  assert.equal(f.doc.querySelector('#registration-signed-in').hidden,false);assert.equal(f.doc.querySelector('#registration-qr').hasAttribute('src'),false);
 }finally{f.close();}
});

test('a check-in code finds its owner from the keyboard, and only its owner',async()=>{
 const f=await fixture();try{
  f.state.teams[0].members[0].code='ABCD0123';f.state.teams[1].members[0].code='WXYZ4567';
  f.doc.querySelector('#refresh-registration').click();await tick();
  f.type('abcd-o1z3');assert.deepEqual(names(f),[]);
  f.type('abcd-oi23');assert.deepEqual(names(f),['Zoë Example'],'O and I read as 0 and 1');
  f.type('EM-CHECKIN:WXYZ4567');f.key('Enter');await tick();await tick();
  assert.equal(f.calls[0].name,'Alex Example');
  f.type('EM-CHECKIN:00000000');assert.equal(f.doc.querySelector('[data-add-typed]'),null,'a code is never offered as a name');
 }finally{f.close();}
});

test('the camera checks people in one after another and explains what it cannot use',async()=>{
 const f=await fixture();try{
  f.state.teams[0].members[0].code='ABCD0123';f.state.teams[0].members[1].code='SAM00000';
  f.doc.querySelector('#refresh-registration').click();await tick();
  let seen=null,stopped=0,clock=1000;const frames=[];
  f.w.Date.now=()=>clock;
  f.w.setTimeout=(run,wait,...args)=>{if(wait===120)frames.push(()=>run(...args));return 0;};
  f.w.jsQR=()=>seen&&{data:seen};
  Object.defineProperty(f.w.navigator,'mediaDevices',{value:{getUserMedia:async()=>({getTracks:()=>[{stop(){stopped++;}}]})}});
  const video=f.doc.querySelector('#registration-video');video.play=async()=>{};
  Object.defineProperties(video,{videoWidth:{value:640},videoHeight:{value:480},srcObject:{value:null,writable:true}});
  f.w.HTMLCanvasElement.prototype.getContext=()=>({drawImage(){},getImageData:()=>({data:[]})});
  const show=async text=>{clock+=500;seen=text;frames.pop()();for(let i=0;i<4;i++)await tick();return f.doc.querySelector('#registration-scan-result').textContent;};
  f.doc.querySelector('#registration-scan').click();for(let i=0;i<4;i++)await tick();
  assert.equal(f.doc.querySelector('#registration-scanner').open,true);
  assert.match(await show('EM-CHECKIN:ABCD0123'),/Zoë Example.*Checked in · Team 1/);
  await show('EM-CHECKIN:ABCD0123');assert.equal(f.calls.length,1,'one phone is one check-in');
  assert.match(f.doc.querySelector('#registration-scan-result').textContent,/Checked in ·/,'the result stays while the phone is still there');
  assert.match(await show('EM-CHECKIN:SAM00000'),/Sam Example.*Already checked in/);
  assert.match(await show('https://example.com'),/Not a check-in code/);
  assert.match(await show('EM-CHECKIN:ZZZZZZZZ'),/not recognised/);
  assert.equal(f.calls.length,1);
  f.doc.querySelector('#registration-scanner-close').click();assert.equal(stopped,1,'closing turns the camera off');
 }finally{f.close();}
});

test('the bundled QR reader is the published one',()=>{
 const copy=fs.readFileSync('static/jsqr.js','utf8'),original=fs.readFileSync('node_modules/jsqr/dist/jsQR.js','utf8');
 assert.equal(copy.slice(copy.indexOf('\n')+1),original);
});

test('organizer PDF uses a fresh full snapshot and prints a minimized report',async()=>{
 const f=await fixture();
 try{
  const search=f.doc.querySelector('#registration-search');
  search.value='nobody';
  search.dispatchEvent(new f.w.Event('input'));
  f.state.teams[1].members[0].name='Alex <Example>';
  f.state.teams[0].members[1].password='synthetic-secret';
  f.doc.getElementById('open-registration-report').click();
  await tick();
  const report=f.doc.getElementById('registration-report');
  const arrivals=report.querySelector('[aria-label="Alphabetical check-in list"]');
  assert.equal(report.hidden,false);
  assert.match(report.textContent,/Rehearsal.*Organizer copy.*event time/);
  assert.deepEqual(Array.from(arrivals.querySelectorAll('tbody th'), th=>th.textContent),['Alex <Example>','Sam Example','Zoë Example']);
  assert.match(arrivals.textContent,/Checked in/);
  assert.match(report.querySelector('[aria-label="Team assignments"]').textContent,/Open slot.*Station 3Round 2.*Customer B/);
  assert.doesNotMatch(report.textContent,/synthetic-secret|password|QR/i);
  let printed=false;
  f.w.print=()=>{printed=true;};
  f.doc.getElementById('print-registration-report').click();
  assert.equal(printed,true);
  f.doc.getElementById('close-registration-report').click();
  assert.equal(report.hidden,true);
  assert.equal(report.querySelector('article').textContent,'');
  assert.equal(f.doc.activeElement.id,'open-registration-report');
  assert.equal(f.calls.length,0);
 }finally{f.close();}
});

test('PDF preview stops when the registration session cannot retrieve the roster',async()=>{
 const f=await fixture();
 try{
  f.w.EM.api=async()=>{throw Object.assign(new Error('Sign in to continue.'),{status:401});};
  f.doc.getElementById('open-registration-report').click();
  await tick();
  assert.equal(f.doc.getElementById('registration-report').hidden,true);
  assert.equal(f.doc.getElementById('registration-app').hidden,true);
  assert.equal(f.doc.getElementById('registration-signin').hidden,false);
 }finally{f.close();}
});

test('without teams the desk lists organisations and a walk-in needs no slot',async()=>{
 const f=await fixture({grouped:false,growable:true,judging:false,team_size:1});try{
  f.state.teams.forEach(team=>team.members.forEach(member=>{if(!member.name)member.name='Filled Example';}));
  f.doc.querySelector('#refresh-registration').click();await tick();
  assert.match(f.doc.querySelector('#registration-list').textContent,/Second company/);
  assert.doesNotMatch(f.doc.querySelector('#registration-list').textContent,/Team|Station|Round/);
  const add=f.doc.querySelector('#add-participant');assert.equal(add.disabled,false);
  add.click();
  assert.equal(f.doc.querySelector('#registration-slot-field').hidden,true);
  assert.match(f.doc.querySelector('#registration-edit-help').textContent,/new place is added/);
  const form=f.doc.querySelector('#registration-form');form.elements.participant.value='Walk Example';form.elements.company.value='Acme';
  form.dispatchEvent(new f.w.Event('submit',{cancelable:true}));await tick();await tick();
  assert.equal(f.calls.at(-1).action,'walk_in');assert.equal(f.calls.at(-1).name,'Walk Example');
  const receipt=f.doc.querySelector('#registration-receipt');assert.equal(receipt.hidden,false);assert.match(receipt.textContent,/Walk Example is checked in/);
  f.doc.querySelector('[data-action="details"][data-slot="1:2"]').click();
  const panel=f.doc.querySelector('#registration-detail');assert.doesNotMatch(panel.textContent,/Team|Swap participants/);
 }finally{f.close();}
});
