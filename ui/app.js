(function(){
  var hero=document.getElementById('hero');
  var sel={site:hero.dataset.def||'0',day:'0',mod:'0'};
  function all(q){ return Array.prototype.slice.call(document.querySelectorAll(q)); }

  function apply(){
    all('.wk,.mg').forEach(function(el){ el.hidden = el.dataset.site!==sel.site; });
    all('.ap').forEach(function(el){ el.hidden = el.id!=='ap-'+sel.site+'-'+sel.day; });
    all('.site').forEach(function(el){ el.hidden = el.id!=='site-'+sel.site+'-'+sel.day+'-'+sel.mod; });
    all('[data-hero]').forEach(function(el){ el.hidden = el.dataset.hero!==sel.site+'-'+sel.day; });
    all('[data-days]').forEach(function(el){ el.hidden = el.dataset.days!==sel.site; });
    all('[data-segs]').forEach(function(el){ el.hidden = el.dataset.segs!==sel.site; });
    all('button[data-k]').forEach(function(b){ b.setAttribute('aria-pressed', String(b.dataset.v===sel[b.dataset.k])); });
    all('select[data-site-pick]').forEach(function(s){ s.value=sel.site; });
    var h=document.querySelector('.hl[data-hero="'+sel.site+'-'+sel.day+'"]');
    if(h) hero.dataset.sky=h.dataset.sky;
    var emit=loaded[sel.site];
    if(emit){
      hero.dataset.emit=emit;
      document.querySelector('.stamp b').textContent='Emitido '+emit.slice(0,5)+' · '+emit.slice(11);
      refreshStale();
    }
  }

  // web: cada despegue se baja al elegirlo; sin SITE_FILES (Artifact) ya vienen todos en la página
  var FILES=window.SITE_FILES, loaded={}, pending={}, pick=0, refreshStale=function(){};
  loaded[sel.site]=hero.dataset.emit;
  function load(i){
    if(!FILES || loaded[i]) return Promise.resolve();
    if(!pending[i]) pending[i]=fetch('sitios/'+FILES.keys[i]+'.html?v='+FILES.v)
      .then(function(r){ if(!r.ok) throw new Error(r.status); return r.text(); })
      .then(function(text){
        var box=document.createElement('template'); box.innerHTML=text;
        var emit=box.content.querySelector('[data-emit]').dataset.emit;
        Array.prototype.forEach.call(box.content.querySelectorAll('template[data-for]'),function(t){
          all('[data-slot="'+t.dataset.for+'"]').forEach(function(slot){ slot.appendChild(t.content.cloneNode(true)); });
        });
        loaded[i]=emit;
      })
      .catch(function(err){ delete pending[i]; throw err; });
    return pending[i];
  }
  function loadError(msg){ all('[data-loaderr]').forEach(function(el){ el.hidden=!msg; el.textContent=msg||''; }); }
  function choose(i){
    var mine=++pick;
    loadError('');
    document.body.classList.add('loading');
    load(i).then(function(){
      if(mine!==pick) return;
      sel.site=i; apply();
    }).catch(function(){
      if(mine!==pick) return;
      apply();   // el selector vuelve al despegue que se está mostrando
      loadError('No se pudo cargar ese despegue. Sin señal sólo se ven los que ya abriste.');
    }).then(function(){ if(mine===pick) document.body.classList.remove('loading'); });
  }

  document.addEventListener('click',function(e){
    var b=e.target.closest('button[data-k]');
    if(b){ sel[b.dataset.k]=b.dataset.v; apply(); }
    var m=e.target.closest('[data-map]');
    if(m) openMap(+m.dataset.map);
  });
  all('select[data-site-pick]').forEach(function(s){
    s.addEventListener('change',function(){ choose(s.value); });
  });

  // ayudas (i): un toque abre, otro toque (o fuera) cierra
  document.addEventListener('click',function(e){
    var t=e.target.closest('button.tt');
    all('button.tt.open').forEach(function(o){ if(o!==t) o.classList.remove('open'); });
    if(t) t.classList.toggle('open');
  });

  // mapa del punto de pronóstico (Leaflet + OpenStreetMap; en el Artifact sólo enlace externo)
  var mapDlg=document.getElementById('mapDlg'), mapEl=document.getElementById('map'), map=null, layer=null;
  var MAPDATA=JSON.parse(document.getElementById('mapdata').textContent);
  var LCSS='https://unpkg.com/leaflet@1.9.4/dist/leaflet.css', LJS='https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';
  function loadLeaflet(cb){
    if(window.L) return cb();
    var l=document.createElement('link'); l.rel='stylesheet'; l.href=LCSS;
    l.integrity='sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY='; l.crossOrigin=''; document.head.appendChild(l);
    var s=document.createElement('script'); s.src=LJS;
    s.integrity='sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo='; s.crossOrigin=''; s.onload=cb;
    s.onerror=function(){ mapEl.textContent='No se pudo cargar el mapa. Usa el enlace de abajo.'; };
    document.head.appendChild(s);
  }
  function pin(cls,txt){ return L.divIcon({className:'',html:'<span class="pin '+cls+'">'+txt+'</span>',iconSize:null}); }
  function draw(s){
    if(!map){
      map=L.map(mapEl,{scrollWheelZoom:false});
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:17,attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'}).addTo(map);
      layer=L.layerGroup().addTo(map);
    }
    layer.clearLayers();
    var pts=[[s.lat,s.lon]];
    s.cells.forEach(function(c,k){
      L.polyline([[s.lat,s.lon],[c.lat,c.lon]],{color:'#14210a',weight:1.5,dashArray:'4 5',opacity:.7}).addTo(layer);
      L.marker([c.lat,c.lon],{icon:pin('cell m'+k,c.m)}).addTo(layer);
      pts.push([c.lat,c.lon]);
    });
    L.marker([s.lat,s.lon],{icon:pin('site',s.code)}).addTo(layer);
    map.invalidateSize();
    map.fitBounds(pts,{padding:[46,46],maxZoom:14});
  }
  function openMap(i){
    var s=MAPDATA[i];
    document.getElementById('mapTitle').textContent=s.code+' · '+s.name;
    document.getElementById('mapSub').textContent=s.elev+' m · '+s.lat.toFixed(4)+', '+s.lon.toFixed(4);
    document.getElementById('mapKey').innerHTML='<li><i class="pin site">'+s.code+'</i>Despegue</li>'+s.cells.map(function(c,k){
      return '<li><i class="pin cell m'+k+'">'+c.m+'</i>Punto del pronóstico · a '+String(c.km).replace('.',',')+' km'+(c.shared.length?' · misma celda que '+c.shared.join(', '):'')+'</li>';
    }).join('');
    document.getElementById('mapExt').href='https://www.openstreetmap.org/?mlat='+s.lat+'&mlon='+s.lon+'#map=12/'+s.lat+'/'+s.lon;
    mapEl.hidden=!window.MAP_LIVE;
    mapDlg.showModal();
    if(window.MAP_LIVE) loadLeaflet(function(){ draw(s); });
  }
  document.getElementById('mapClose').addEventListener('click',function(){ mapDlg.close(); });
  mapDlg.addEventListener('click',function(e){ if(e.target===mapDlg) mapDlg.close(); });

  // ventanas: 7 días, y curva térmica / viento por altura (se copian desde su <template> al abrir)
  // meteograma: al tocar se lee la altura y la hora de ese punto
  var gramDlg=document.getElementById('gramDlg');
  document.addEventListener('click',function(e){
    if(e.target.closest('[data-gram]')) gramDlg.showModal();
    if(e.target===gramDlg) gramDlg.close();
    var svg=e.target.closest('.mg-plot'); if(!svg) return;
    var g=JSON.parse(svg.dataset.g), box=svg.getBoundingClientRect(), x=e.clientX-box.left, y=e.clientY-box.top;
    var nd=g.d.length, n=g.c.length/nd, CW=30, RH=28, TOP=40, GAP=6, day=Math.max(0,Math.min(nd-1,Math.floor((x+GAP/2)/(n*CW+GAP))));
    var col=Math.max(0,Math.min(n-1,Math.floor((x-day*(n*CW+GAP))/CW)));
    var k=Math.max(0,Math.min(g.z.length-1,Math.floor((TOP+g.z.length*RH-y)/RH)));
    var c=g.c[day*n+col], v=c[2][k];
    svg.closest('.mg').querySelector('.mg-read').textContent=g.d[day]+' · '+c[0]+' h · '+g.z[k]+' m: viento '+v[1]+' '+v[0]+' km/h'+
      (v[2]>=0.2?' · térmica '+v[2].toFixed(1)+' m/s':' · sin térmica')+' · techo '+c[1]+' m'+(c[3]?' · útil '+c[3]+' m':' · sin techo útil');
    var mark=svg.querySelector('.mg-mark');
    mark.setAttribute('x',day*(n*CW+GAP)+col*CW); mark.setAttribute('y',TOP+(g.z.length-1-k)*RH); mark.removeAttribute('hidden');
  });

  var weekDlg=document.getElementById('weekDlg'), popDlg=document.getElementById('popDlg'), popBody=document.getElementById('popBody');
  document.addEventListener('click',function(e){
    if(e.target.closest('[data-week]')) weekDlg.showModal();
    var p=e.target.closest('[data-pop]');
    if(p){
      var tpl=p.closest('.site').querySelector('template[data-tpl="'+p.dataset.pop+'"]');
      popBody.textContent=''; popBody.appendChild(tpl.content.cloneNode(true)); popDlg.showModal(); popDlg.scrollTop=0;
    }
    if(e.target.closest('[data-close]')) e.target.closest('dialog').close();
    if(e.target===weekDlg || e.target===popDlg) e.target.close();
    if(e.target.closest('a[href="#detalle"]')) document.getElementById('detalle').open=true;
  });
  popDlg.addEventListener('close',function(){ if(!popDlg.open) popBody.textContent=''; });

  var menu=document.getElementById('menu');
  document.getElementById('btnMenu').addEventListener('click',function(){ menu.showModal(); });
  menu.addEventListener('click',function(e){ if(e.target===menu || e.target.closest('a,button')) menu.close(); });

  var dlg=document.getElementById('dlgUpdate'), btnU=document.getElementById('btnUpdate');
  if(btnU && dlg){
    btnU.addEventListener('click',function(){ dlg.showModal(); });
    var copy=document.getElementById('updCopy'), msg=document.getElementById('updMsg'), done=document.getElementById('updCopied');
    copy.addEventListener('click',function(){
      msg.focus(); msg.select();
      function ok(){ done.hidden=false; setTimeout(function(){ done.hidden=true; },2000); }
      function old(){ try{ document.execCommand('copy'); ok(); }catch(e){} }
      if(navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(msg.value).then(ok).catch(old);
      else old();
    });
  }
  apply();

  // encuesta sobre el pronóstico (sólo web): si no hay señal, queda en el teléfono y se envía después
  var enc=document.getElementById('encDlg');
  if(enc){
    var form=enc.querySelector('form'), msgEl=enc.querySelector('.enc-msg'), send=enc.querySelector('.enc-send');
    var COLA='vav-encuestas', flushing=false;
    var readQ=function(){ try{ return JSON.parse(localStorage.getItem(COLA))||[]; }catch(e){ return []; } };
    var writeQ=function(q){ try{ localStorage.setItem(COLA,JSON.stringify(q)); return true; }catch(e){ return false; } };
    var post=function(row){
      return fetch(enc.dataset.url+'/rest/v1/encuestas',{method:'POST',body:JSON.stringify(row),
        headers:{apikey:enc.dataset.key,'Content-Type':'application/json',Prefer:'return=minimal'}})
        .then(function(r){
          if(r.ok || r.status===409) return 'ok';   // 409: ya había llegado
          return (r.status>=500 || r.status===429) ? 'later' : 'rejected';
        }).catch(function(){ return 'later'; });
    };
    var flush=function(){
      if(flushing) return;
      var q=readQ(); if(!q.length) return;
      flushing=true;
      post(q[0]).then(function(res){
        flushing=false;
        if(res==='later') return;
        writeQ(readQ().filter(function(x){ return x.envio!==q[0].envio; }));
        flush();
      });
    };
    var uuid=function(){
      if(window.crypto && crypto.randomUUID) return crypto.randomUUID();
      return 'xxxxxxxx-xxxx-4xxx-8xxx-xxxxxxxxxxxx'.replace(/x/g,function(){ return (Math.random()*16|0).toString(16); });
    };
    var dayOptions=function(){   // hoy y los 6 días anteriores, según la hora de Chile
      var p={}; new Intl.DateTimeFormat('en-GB',{timeZone:'America/Santiago',day:'2-digit',month:'2-digit',year:'numeric'})
        .formatToParts(new Date()).forEach(function(x){ p[x.type]=x.value; });
      var today=Date.UTC(+p.year,+p.month-1,+p.day), html='';
      for(var n=0;n<7;n++){
        var d=new Date(today-n*86400000);
        var label=d.toLocaleDateString('es-CL',{weekday:'short',day:'numeric',month:'short',timeZone:'UTC'});
        html+='<option value="'+d.toISOString().slice(0,10)+'">'+(n===0?'Hoy, ':n===1?'Ayer, ':'')+label+'</option>';
      }
      form.elements.fecha.innerHTML=html;
    };
    var flew=function(){
      var no=form.elements.volo.value==='no';
      Array.prototype.forEach.call(form.querySelectorAll('[data-volo]'),function(f){ f.hidden=no; f.disabled=no; });
    };
    // pronóstico de ese día junto a cada pregunta: el guardado en la base (el del mismo día) y, si no hay, el de esta página
    var fcData={}; try{ fcData=JSON.parse(document.getElementById('fcData').textContent)||{}; }catch(e){}
    var fcCache={}, fcSeq=0;
    var setFc=function(k,t){ var el=form.querySelector('[data-fc="'+k+'"]'); if(el){ el.hidden=!t; el.textContent=t||''; } };
    var showFc=function(f){
      var n=function(x){ return x!=null && isFinite(x); };
      var termicas=function(w){ return w>=2.2?'fuerte':w>=1.4?'moderada':w>=0.8?'débil':'muy débil'; };
      setFc('nota', f&&f.veredicto ? 'La app decía: '+f.veredicto.toLowerCase() : '');
      setFc('techo', f&&n(f.techo_m) ? 'Pronosticado: '+(Math.round(f.techo_m/10)*10)+' m' : '');
      setFc('termicas', f&&n(f.termicas_ms) ? 'Pronosticado: '+(+f.termicas_ms).toFixed(1)+' m/s · '+termicas(f.termicas_ms) : '');
      setFc('viento', f&&n(f.viento_kmh) ? 'Pronosticado en superficie: '+Math.round(f.viento_kmh)+' km/h'+(n(f.rachas_kmh)?', rachas de '+Math.round(f.rachas_kmh):'') : '');
      setFc('sobredesarrollo', f&&n(f.sobredesarrollo) ? 'Pronosticado: '+['riesgo bajo','posible','probable'][f.sobredesarrollo] : '');
    };
    var loadFc=function(){
      var site=form.elements.sitio.value, day=form.elements.fecha.value, key=day+'|'+site, mine=++fcSeq;
      if(key in fcCache){ showFc(fcCache[key]); return; }
      showFc(null);
      fetch(enc.dataset.url+'/rest/v1/rpc/pronostico_dia',{method:'POST',body:JSON.stringify({p_fecha:day,p_sitio:site}),
        headers:{apikey:enc.dataset.key,'Content-Type':'application/json'}})
        .then(function(r){ return r.ok ? r.json() : null; })
        .catch(function(){ return null; })
        .then(function(j){
          var f=j||fcData[key]||null;
          if(j) fcCache[key]=f;
          if(mine===fcSeq) showFc(f);
        });
    };
    form.addEventListener('change',function(e){
      if(e.target.name==='volo') flew();
      if(e.target.name==='sitio' || e.target.name==='fecha') loadFc();
      msgEl.textContent='';
    });
    document.addEventListener('click',function(e){
      if(!e.target.closest('[data-rate]')) return;
      form.reset(); dayOptions(); flew(); msgEl.textContent=''; send.disabled=false;
      form.elements.sitio.selectedIndex=+sel.site;
      loadFc();
      enc.showModal(); enc.scrollTop=0;
    });
    form.addEventListener('submit',function(e){
      e.preventDefault();
      var f=form.elements, volo=f.volo.value, nota=f.nota.value;
      if(!volo || !nota){ msgEl.textContent='Marca si volaste y pon una nota.'; return; }
      var flewIt=volo==='si';
      var row={envio:uuid(),sitio:f.sitio.value,fecha:f.fecha.value,volo:flewIt,nota:+nota,
        techo:(flewIt&&f.techo.value)||null, termicas:(flewIt&&f.termicas.value)||null, viento:f.viento.value||null,
        sobredesarrollo:f.sobredesarrollo.value?f.sobredesarrollo.value==='si':null,
        comentario:f.comentario.value.trim()||null};
      send.disabled=true; msgEl.textContent='Enviando…';
      post(row).then(function(res){
        if(res==='ok'){ msgEl.textContent='¡Gracias! Quedó registrado.'; return; }
        if(res==='later' && writeQ(readQ().concat([row]))){
          msgEl.textContent='Sin señal: quedó guardado en el teléfono y se enviará al volver la conexión.'; return;
        }
        msgEl.textContent='No se pudo registrar. Inténtalo más tarde.'; send.disabled=false;
      });
    });
    window.addEventListener('online',flush);
    flush();
  }

  // sólo en la web publicada: app instalable, aviso de datos atrasados y recarga al volver
  if(window.MAP_LIVE){
    if('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(function(){});
    var openedAt=Date.now();   // no llamarlo `loaded`: ese nombre guarda la hora de cada despegue
    var stale=function(){
      var p={}; new Intl.DateTimeFormat('en-GB',{timeZone:'America/Santiago',day:'2-digit',month:'2-digit',year:'numeric'})
        .formatToParts(new Date()).forEach(function(x){ p[x.type]=x.value; });
      var today=p.day+'-'+p.month+'-'+p.year, day=hero.dataset.day;
      var emit=hero.dataset.emit, old=emit.slice(0,10)!==today;
      all('[data-stale]').forEach(function(el){
        el.hidden=!(old || !navigator.onLine);
        el.textContent=(navigator.onLine?'':'Sin conexión · ')+(old?'Pronóstico atrasado: ':'')+
          'emitido el '+emit.slice(0,5)+' a las '+emit.slice(11)+(day!==today?'. «Hoy» se refiere al '+day.slice(0,5)+'.':'');
      });
    };
    refreshStale=stale;
    stale();
    window.addEventListener('online',stale); window.addEventListener('offline',stale);
    document.addEventListener('visibilitychange',function(){
      if(document.visibilityState!=='visible') return;
      if(navigator.onLine && Date.now()-openedAt>3600000) location.reload(); else stale();
    });
  }
})();
