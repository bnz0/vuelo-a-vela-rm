(function(){
  var sel={site:'0',day:'0',mod:'0'};
  var hero=document.getElementById('hero');
  function all(q){ return Array.prototype.slice.call(document.querySelectorAll(q)); }

  function apply(){
    all('.wk').forEach(function(el){ el.hidden = el.dataset.site!==sel.site; });
    all('.ap').forEach(function(el){ el.hidden = el.id!=='ap-'+sel.site+'-'+sel.day; });
    all('.site').forEach(function(el){ el.hidden = el.id!=='site-'+sel.site+'-'+sel.day+'-'+sel.mod; });
    all('[data-hero]').forEach(function(el){ el.hidden = el.dataset.hero!==sel.site+'-'+sel.day; });
    all('[data-days]').forEach(function(el){ el.hidden = el.dataset.days!==sel.site; });
    all('button[data-k]').forEach(function(b){ b.setAttribute('aria-pressed', String(b.dataset.v===sel[b.dataset.k])); });
    all('select[data-site-pick]').forEach(function(s){ s.value=sel.site; });
    var h=document.querySelector('.hl[data-hero="'+sel.site+'-'+sel.day+'"]');
    if(h) hero.dataset.sky=h.dataset.sky;
  }

  all('button[data-k]').forEach(function(b){
    b.addEventListener('click',function(){ sel[b.dataset.k]=b.dataset.v; apply(); });
  });
  all('select[data-site-pick]').forEach(function(s){
    s.addEventListener('change',function(){ sel.site=s.value; apply(); });
  });

  // ayudas (i): un toque abre, otro toque (o fuera) cierra
  document.addEventListener('click',function(e){
    var t=e.target.closest('button.tt');
    all('button.tt.open').forEach(function(o){ if(o!==t) o.classList.remove('open'); });
    if(t) t.classList.toggle('open');
  });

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
})();
