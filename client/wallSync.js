const wallSync=(()=>{
      const el=k=>document.getElementById('sync-'+k), key='bluewall_sync_meta_1', KEYSTORE='bluwall_device_key_v1', ARTSTORE='bluwall_art_sync_v1';
      let token='',myId='',device='',base=null,choice=null,working=false,timer,applying=false,paused=false,stale=false,artTimer,artRunning=false,artApplying=false,artLast=0,appVersion=null,syncKind='local',artKind='ok',urlSent=false,homeNet=false;
      // home network mode (switched on in the container settings): plain http also syncs, but only on home-network addresses
      const privateHost=h=>/^(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2}$/.test(h);
      const allowed=()=>!exportSnapshot && /^https?:$/.test(location.protocol) && (window.isSecureContext || (homeNet && privateHost(location.hostname)));
      const capture=()=>JSON.stringify({shelfItems,vinylItems,wishlistItems,stylusStats,room});
      const hex=a=>Array.from(a,x=>x.toString(16).padStart(2,'0')).join('');
      const sha256js=bytes=>{const K=new Uint32Array([0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]);
        const H=new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]),n=bytes.length,total=((n+9+63)>>6)<<6,m=new Uint8Array(total);m.set(bytes);m[n]=0x80;
        const dv=new DataView(m.buffer);dv.setUint32(total-8,Math.floor(n/0x20000000));dv.setUint32(total-4,(n<<3)>>>0);const W=new Uint32Array(64);
        for(let o=0;o<total;o+=64){for(let i=0;i<16;i++)W[i]=dv.getUint32(o+i*4);for(let i=16;i<64;i++){const a=W[i-15],b=W[i-2];W[i]=(((a>>>7|a<<25)^(a>>>18|a<<14)^(a>>>3))+W[i-7]+((b>>>17|b<<15)^(b>>>19|b<<13)^(b>>>10))+W[i-16])>>>0}
          let [a,b,c,d,e,f,g,h]=H;for(let i=0;i<64;i++){const t1=(h+((e>>>6|e<<26)^(e>>>11|e<<21)^(e>>>25|e<<7))+((e&f)^(~e&g))+K[i]+W[i])>>>0,t2=(((a>>>2|a<<30)^(a>>>13|a<<19)^(a>>>22|a<<10))+((a&b)^(a&c)^(b&c)))>>>0;h=g;g=f;f=e;e=(d+t1)>>>0;d=c;c=b;b=a;a=(t1+t2)>>>0}
          H[0]+=a;H[1]+=b;H[2]+=c;H[3]+=d;H[4]+=e;H[5]+=f;H[6]+=g;H[7]+=h}
        const out=new Uint8Array(32),ov=new DataView(out.buffer);H.forEach((v,i)=>ov.setUint32(i*4,v));return out};
      const hash=async text=>{const bytes=new TextEncoder().encode(text);return hex(window.crypto?.subtle?new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)):sha256js(bytes))};
      function state(msg,urgent=false){el('status').textContent=msg;el('summary').textContent=msg;el('summary').style.color=urgent?'#fbbf24':'#7dd3fc';el('alert').hidden=!urgent||el('dialog').open;el('alert').textContent=msg+' ›';
        syncKind=msg.startsWith('Synced')?'ok':urgent?'fail':/pending|Connecting|queued|finish editing/i.test(msg)?'busy':msg.startsWith('Local only')?'local':syncKind;badge();if(syncKind==='ok')sendUrl()}
      // ---- always-visible save status next to the Backup button ----
      const LOOK={ok:['#22c55e','Saved to Unraid','Everything, photos included, is saved on your server.'],busy:['#38bdf8','Syncing…','Sending your latest changes to the server.'],
        local:['#f59e0b','Saved locally only','Changes are only in this browser. Sign in under Backup → Unraid sync (on plain http, Home network mode must be on in the container).'],
        fail:['#ef4444','Not synced: tap to fix','Changes are waiting to reach the server. Tap for details.']};
      function badge(){if(location.protocol==='file:'||exportSnapshot)return;let b=document.getElementById('sync-badge');
        if(!b){const anchor=document.getElementById('header-backup-btn');if(!anchor)return;b=document.createElement('button');b.id='sync-badge';b.type='button';
          b.style.cssText='display:flex;align-items:center;gap:6px;padding:6px 10px;border-radius:12px;border:1px solid #ffffff26;background:#ffffff12;color:#e2e8f0;font:600 11px Inter,sans-serif;white-space:nowrap;flex-shrink:0;cursor:pointer';
          b.innerHTML='<i style="width:9px;height:9px;border-radius:50%;display:inline-block"></i><span></span>';b.onclick=()=>allowed()?show():openBackupModal();anchor.after(b)}
        const k=!allowed()||!token?'local':syncKind==='fail'||artKind==='fail'?'fail':syncKind==='busy'||artKind==='busy'?'busy':syncKind==='ok'?'ok':'busy';
        const [c,t,tip]=LOOK[k];b.dataset.state=k;b.title=tip;b.setAttribute('aria-label','Save status: '+t);b.querySelector('i').style.cssText=`width:9px;height:9px;border-radius:50%;display:inline-block;background:${c};box-shadow:0 0 8px ${c}`;b.querySelector('span').textContent=t;b.style.borderColor=c+'66'}
      async function sendUrl(){if(urlSent||!token||location.protocol!=='https:')return;urlSent=true;try{await req('PUT','public-url',{url:location.origin})}catch{}}
      // ---- plain-http address without Home Network Mode: offer a way to rescue local edits ----
      async function httpBanner(){if(location.protocol!=='http:'||/^(localhost|127\.|\[::1\])/.test(location.hostname)||sessionStorage.getItem('bw-http-ok'))return;
        let h;try{h=await (await fetch('/api/health',{cache:'no-store',signal:AbortSignal.timeout(4000)})).json()}catch{return}if(h?.app!=='bluwall')return;
        const bar=document.createElement('div');bar.id='sync-http-banner';bar.setAttribute('role','alert');
        bar.style.cssText='position:sticky;top:0;z-index:2147482500;display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:center;padding:10px 14px;background:#78350f;color:#fef3c7;font:600 13px Inter,sans-serif;border-bottom:2px solid #f59e0b';
        const btn=(t,f,hot)=>{const b=document.createElement('button');b.textContent=t;b.onclick=f;b.style.cssText=`padding:6px 12px;border-radius:10px;border:1px solid #fbbf24;background:${hot?'#fbbf24':'transparent'};color:${hot?'#1c1917':'#fef3c7'};font:700 12px Inter,sans-serif;cursor:pointer`;return b};
        const msg=document.createElement('span');msg.textContent="⚠️ You're on the local-only address. Changes here don't reach your server (turn on Home network mode in the container to sync here too).";bar.append(msg,btn('Export these edits',()=>exportShelfJSON()));
        if(h.publicUrl&&/^https:\/\//.test(h.publicUrl))bar.append(btn('Go to my synced BluWall →',()=>location.href=h.publicUrl,true));else{const s2=document.createElement('span');s2.textContent='Open your https Tailscale address instead.';s2.style.fontWeight='500';bar.append(s2)}
        bar.append(btn('✕',()=>{sessionStorage.setItem('bw-http-ok','1');bar.remove()}));document.body.prepend(bar)}
      function show(){closeBackupModal();el('dialog').showModal();el('alert').hidden=true;el('login').hidden=!!token||!allowed();el('tools').hidden=!token;if(!allowed())state(location.protocol==='http:'?'Sync is off on this plain-http address. Use your https address, or turn on Home network mode in the BluWall container settings.':'Use your BluWall server address, not a downloaded file.');}
      function remember(t,id){token=t;myId=id||'';try{localStorage.setItem(KEYSTORE,JSON.stringify({token:t,id:myId,device}))}catch{}}
      function forget(){token='';myId='';urlSent=false;try{localStorage.removeItem(KEYSTORE)}catch{}badge()}
      function init(){if(exportSnapshot||location.protocol==='file:'){el('open').hidden=true;return}
        try{base=JSON.parse(localStorage.getItem(key));device=base?.device||''}catch{}
        try{const k=JSON.parse(localStorage.getItem(KEYSTORE)||'null');if(k?.token){token=k.token;myId=k.id||'';device=k.device||device}}catch{}
        el('device').value=device||(innerWidth<700?'Phone':'Computer');
        el('dialog').onclose=()=>{el('pass').value='';if(choice||stale||paused)el('alert').hidden=false};
        window.addEventListener('storage',e=>{if(token&&[key,SHELF_STORAGE_KEY,VINYL_STORAGE_KEY,WISHLIST_STORAGE_KEY].includes(e.key)){stale=true;state('Other tab changed data · reload',true)}});
        window.addEventListener('online',()=>schedule(150));window.addEventListener('offline',()=>{if(token)state('Offline · retry pending',true)});
        window.addEventListener('focus',()=>schedule(800));setInterval(()=>{if(!document.hidden&&!working&&!choice&&!paused&&token)run()},25000);
        boot();
      }
      async function boot(){
        if(!window.isSecureContext&&location.protocol==='http:'){try{const h=await (await fetch('/api/health',{cache:'no-store',signal:AbortSignal.timeout(4000)})).json();homeNet=h?.app==='bluwall'&&h.homeNetwork===true}catch{}}
        if(token&&allowed()){el('login').hidden=true;el('tools').hidden=false;state('Connecting…');schedule(1200)}
        badge();if(!allowed())httpBanner();
        if(allowed()){checkApp();setInterval(checkApp,300000)}
      }
      function schedule(delay=1000){if(token&&!applying&&!choice&&!paused&&!stale){clearTimeout(timer);timer=setTimeout(()=>run(),delay)}}
      function changed(){if(!token||applying||choice||stale)return;state(navigator.onLine?'Local edits · sync pending':'Offline · changes queued',!navigator.onLine);schedule()}
      async function req(method,path,body,ms=15000){const res=await fetch('/api/'+path,{method,cache:'no-store',redirect:'error',mode:'same-origin',credentials:'omit',signal:AbortSignal.timeout(ms),headers:{Authorization:'Bearer '+token,...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined});
        if(res.status===401){const had=!!token;forget();disconnect();throw Error(had?'This device was signed out. Sign in again with the passphrase.':'Sign in first.')}
        if(res.status===429){throw Error('Wait one minute before trying again.')}
        if(res.status===413){if(path==='collection')paused=true;throw Error('Server size limit reached. Export JSON.')}
        if(!res.headers.get('content-type')?.includes('application/json')){disconnect();throw Error('BluWall server not found here.')}
        const data=await res.json();if(res.status===409)return {conflict:data.current};if(!res.ok)throw Error(data?.error||('Server error '+res.status));return data;
      }
      const api=(path,body)=>req(body?'PUT':'GET',path,body);
      function validate(d){if(!d||!Array.isArray(d.shelfItems)||!Array.isArray(d.vinylItems)||!Array.isArray(d.wishlistItems)||!d.stylusStats||!Object.hasOwn(d,'room'))throw Error('Unsupported server data. No changes made.');
        const w=readWishlist(d.wishlistItems);if(w.length!==d.wishlistItems.length)throw Error('Invalid server wishlist.');
        return {shelfItems:mergeCatalog(d.shelfItems,MY_PHOTO_SHELVES),vinylItems:mergeCatalog(d.vinylItems,MY_VINYL_RECORDS),wishlistItems:w,stylusStats:readStats(d.stylusStats),room:roomRead(d.room)};
      }
      function disconnect(){clearTimeout(timer);clearTimeout(artTimer);choice=null;paused=false;el('login').hidden=false;el('tools').hidden=true;el('choice').hidden=true;el('versions').replaceChildren();state('Local only · sign in to sync')}
      async function signOut(){if(!confirm('Sign this device out of your BluWall server? Your collection stays on the server and in this browser.'))return;try{if(myId)await req('DELETE','devices/'+myId)}catch{}forget();disconnect()}
      function decision(remote,reason){choice=remote;el('choice').hidden=false;el('pull').hidden=!remote.version;el('push').textContent=remote.version?'Keep this browser’s copy':'Start server with this collection';el('compare').textContent=remote.version?`Server v${remote.version} • ${remote.device} • ${new Date(remote.updatedAt).toLocaleString()} • ${remote.data.shelfItems.length} items. This browser: ${shelfItems.length} items. Choose which full collection to keep. No automatic merge.`:'Your server is empty. Import your JSON backup before starting if this browser does not have your current collection.';state(reason,true)}
      async function mark(version,text){const digest=await hash(text);base={version,digest,device};localStorage.setItem(key,JSON.stringify(base));choice=null;el('choice').hidden=true;el('versions').replaceChildren();if(text===capture())state('Synced · v'+version);else changed();artSoon(Date.now()-artLast>60000?300:null)}
      function apply(data){const next=validate(data);applying=true;try{[shelfItems,vinylItems,wishlistItems,stylusStats,room]=[next.shelfItems,next.vinylItems,next.wishlistItems,next.stylusStats,next.room];localStorage.setItem(roomKey,JSON.stringify(room));if(!saveShelfData())throw Error('Browser save failed. Export JSON.');renderAllShelves();renderTVDisplay();roomApply();}finally{applying=false}}
      async function upload(text,v,restore){const reply=await api('collection',{label:restore?'Restore v'+restore:'',baseVersion:v,data:JSON.parse(text)});if(reply.conflict)return decision(reply.conflict,'Both devices changed · review');
        if(reply.version!==v+1)throw Error('Server did not confirm save.');
        if(restore){if(restoreStart!==capture())return decision(await api('collection'),'Local edits during restore · review');apply(JSON.parse(text));text=capture()}
        await mark(reply.version,text);
      }
      async function pair(){device=el('device').value.trim().replace(/[^a-zA-Z0-9 ._()'-]/g,'').slice(0,34)||'Browser';const passphrase=el('pass').value;el('pass').value='';if(!passphrase)return false;
        const res=await fetch('/api/pair',{method:'POST',cache:'no-store',redirect:'error',mode:'same-origin',credentials:'omit',signal:AbortSignal.timeout(15000),headers:{'Content-Type':'application/json'},body:JSON.stringify({passphrase,device})});
        if(!res.headers.get('content-type')?.includes('application/json'))throw Error('BluWall server not found here.');
        const d=await res.json();if(res.status===429)throw Error('Wait one minute before trying again.');if(!res.ok||!d.token)throw Error(res.status===401?'Wrong passphrase.':(d.error||'Sign-in failed.'));
        remember(d.token,d.id);return true}
      async function devices(){const list=await req('GET','devices');el('versions').replaceChildren();const h=document.createElement('p');h.textContent='Signed-in devices. Remove any you no longer use; it is signed out straight away.';el('versions').append(h);
        for(const d of list){const row=document.createElement('div');row.style.cssText='display:flex;gap:8px;align-items:center;justify-content:space-between;margin:4px 0';const t=document.createElement('span');t.textContent=`${d.device}${d.current?' (this device)':''} · last seen ${d.lastSeen?new Date(d.lastSeen).toLocaleString():'—'}`;row.append(t);
          const b=document.createElement('button');b.textContent=d.current?'Sign out':'Remove';b.onclick=async()=>{if(d.current)return signOut();if(!confirm(`Remove "${d.device}"? It will need the passphrase to sign in again.`))return;try{await req('DELETE','devices/'+d.id);row.remove()}catch(e){state(e.message,true)}};row.append(b);el('versions').append(row)}}
      let restoreStart='';
      async function work(mode,n){
        if(mode==='login'){if(!allowed())return;if(!await pair())return;}
        if(!token||stale||!allowed())return;
        if(!navigator.onLine){state('Offline · retry pending',true);return}
        if(recoveryNotes.length){paused=true;state('Repair saved data before syncing. Reload after repair.',true);return}
        if(mode==='devices')return devices();
        if(mode==='history'){const list=await api('versions');el('versions').replaceChildren();for(const v of list){const btn=document.createElement('button');btn.id='sync-rev-'+v.version;btn.textContent=`Restore v${v.version} · ${v.device} · ${new Date(v.updatedAt).toLocaleString()}`;btn.onclick=()=>run('restore',v.version);el('versions').append(btn)}return}
        if(mode==='restore'){if(choice||!base||await hash(capture())!==base.digest){state('Sync pending edits before restoring.',true);return}if(!confirm(`Restore version ${n} on all devices? The current version stays in history.`))return;restoreStart=capture();const entry=await api('versions/'+n);const text=JSON.stringify(validate(entry.data));if(restoreStart!==capture())return changed();return upload(text,base.version,n)}
        if(mode==='push'&&choice){if(!confirm(choice.version?'Replace the server collection with this browser’s copy? The old version stays in history.':'Upload this collection to your private server?'))return;return upload(capture(),choice.version)}
        const remote=await api('collection');if(!Number.isSafeInteger(remote.version)||remote.version<0)throw Error('Invalid server response');
        el('login').hidden=true;el('tools').hidden=false;
        if(!remote.version)return decision(remote,'First sync · choose initial data');
        const normalized=JSON.stringify(validate(remote.data));const text=capture();if(text===normalized)return mark(remote.version,text);
        if(mode==='pull'&&choice){if(remote.version!==choice.version)return decision(remote,'Server changed again · review');if(!confirm('Replace this browser’s collection with the server copy? A local JSON backup will download first.'))return;if(artBusy)throw Error('Finish uploading photos first.');await exportShelfJSON();if(text!==capture())return decision(remote,'Local edits changed · review');apply(remote.data);return mark(remote.version,capture())}
        if(!base||!Number.isSafeInteger(base.version)||remote.version<base.version)return decision(remote,'Choose a collection');
        const localClean=await hash(text)===base.digest;if(text!==capture()||stale)return schedule();
        if(!localClean&&base.version!==remote.version)return decision(remote,'Both devices changed · review');
        if(!localClean)return upload(text,base.version);
        if(base.version===remote.version)return decision(remote,'Server data differs · review');
        if(document.querySelector('dialog[open]:not(#sync-dialog),[id$="-modal"]:not(.hidden)')||artBusy){state('Updated elsewhere · finish editing');return}
        apply(remote.data);await mark(remote.version,capture());
      }
      async function run(mode='auto',n){if(working||stale||(mode==='auto'&&(choice||paused)))return;working=true;el('dialog').querySelectorAll('button').forEach(b=>b.disabled=true);
        try{await work(mode,n)}catch(err){state(err instanceof TypeError||err.name==='TimeoutError'?'Server unavailable · retry pending':err.message,true)}finally{working=false;el('dialog').querySelectorAll('button').forEach(b=>b.disabled=false)}}
      // ---- artwork sync: photos live on the server too, so every device sees the same covers ----
      function artSoon(delay=1500){if(!token||!allowed()||delay===null)return;clearTimeout(artTimer);artTimer=setTimeout(artSync,delay)}
      function artChanged(){if(!artApplying&&token&&allowed()){artKind='busy';badge();artSoon(1500)}}
      async function artSync(){
        if(artRunning||!token||!allowed()||!navigator.onLine)return;if(artBusy){artSoon(3000);return}
        artRunning=true;artLast=Date.now();let worked=false;
        try{
          await artReady;if(!artDB)return;
          const idx=await req('GET','art'),items=idx.items||{},gone=idx.deleted||{};
          let known={};try{known=JSON.parse(localStorage.getItem(ARTSTORE)||'{}')||{}}catch{}
          const local={...artwork},next={...artwork};let changedLocal=false,up=0,down=0,del=0;
          const h=async v=>(await hash(v.src)).slice(0,24);
          for(const [k,v] of Object.entries(local)){
            const mine=await h(v),srv=items[k];
            if(srv&&srv.hash===mine){known[k]=mine;continue}
            if(known[k]!==mine||(!srv&&!gone[k])){if(!worked){worked=true;artKind='busy';badge()}await req('PUT','art/'+encodeURIComponent(k),{src:v.src,tint:v.tint},120000);known[k]=mine;up++;continue}
            if(srv){if(!worked){worked=true;artKind='busy';badge()}const a=await req('GET','art/'+encodeURIComponent(k),null,120000);next[k]={src:a.src,tint:a.tint};known[k]=a.hash;changedLocal=true;down++}
            else if(gone[k]){delete next[k];delete known[k];changedLocal=true;del++}
          }
          for(const [k,srv] of Object.entries(items)){
            if(k in local)continue;
            if(known[k]&&known[k]===srv.hash){await req('DELETE','art/'+encodeURIComponent(k));delete known[k];del++;continue}
            if(!worked){worked=true;artKind='busy';badge()}const a=await req('GET','art/'+encodeURIComponent(k),null,120000);next[k]={src:a.src,tint:a.tint};known[k]=a.hash;changedLocal=true;down++;
          }
          for(const k of Object.keys(known))if(!(k in next)&&!items[k])delete known[k];
          if(changedLocal){artApplying=true;try{await artWrite(artCheck(next))}finally{artApplying=false}renderAllShelves();renderTVDisplay()}
          localStorage.setItem(ARTSTORE,JSON.stringify(known));
          artKind='ok';badge();
          if(up||down||del)showToast(`Photos synced · ${up} up, ${down} down${del?`, ${del} removed`:''}`);
        }catch(err){artKind='fail';badge();if(token)state('Photo sync: '+(err instanceof TypeError||err.name==='TimeoutError'?'server unavailable · retry pending':err.message),true);artSoon(60000)}
        finally{artRunning=false}
      }
      // ---- tell open tabs when the server has a newer app ----
      async function checkApp(){try{const r=await fetch('/api/health',{cache:'no-store',mode:'same-origin',credentials:'omit',signal:AbortSignal.timeout(5000)});if(!r.ok)return;const h=await r.json();if(!h?.appVersion)return;
        if(appVersion===null){appVersion=h.appVersion;return}
        if(h.appVersion!==appVersion&&!document.getElementById('sync-update')){const b=document.createElement('button');b.id='sync-update';b.textContent='New BluWall version ready · Reload';b.style.cssText='position:fixed;left:16px;bottom:16px;z-index:2147483000;padding:10px 14px;border-radius:12px;background:#a5e3ff;color:#091321;font:700 13px Inter,sans-serif;border:0;box-shadow:0 8px 30px #000a;cursor:pointer';b.onclick=()=>location.reload();document.body.append(b)}}catch{}}
      let probing = false;
      async function checkServer(){
        // A static host may return index.html with status 200 for an unknown route.
        // Keep controls available during an outage once a server has been confirmed.
        if(!allowed() || probing || !el('open').hidden) return;
        probing = true;
        try {
          const r = await fetch('/api/health', {mode:'same-origin', credentials:'omit',
            redirect:'error', cache:'no-store', signal:AbortSignal.timeout(4000)});
          if(!r.ok || !r.headers.get('content-type')?.includes('application/json')) return;
          const health = await r.json();
          if(health?.ok === true && health.auth === true) el('open').hidden = false;
        } catch (_) { /* Offline or static site. Retry next time Backup opens. */ }
        finally { probing = false; }
      }
      return {show,run,changed,init,disconnect,signOut,checkServer,artChanged,artSync,checkApp,badge};
    })();
