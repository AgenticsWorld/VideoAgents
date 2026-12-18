/* One project creator receives preview edits, notes and workflow requests.
 * A structured target enables revision history and optional downstream work.
 * A task role supplies specialist requirements only. No agent lookup is needed.
 */
(function(){
  'use strict';
  var T=function(s){return (window.t||function(x){return x})(s)};
  var F=function(s,p){return window.I18N&&I18N.f?I18N.f(s,p):String(s).replace(/\{(\w+)\}/g,function(m,k){return k in p?p[k]:m})};
  var esc=function(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})};
  var HIDE_MS=4000;          // 已发送提示停留时长
  var root=null, hideTimer=null;

  var CSS=[
    '#edit-popup{position:fixed;right:16px;bottom:16px;z-index:97;width:min(420px,calc(100vw - 32px));',
      'background:var(--panel,#161a23);color:var(--text,#dde3ee);border:1px solid var(--accent,#6c9ef8);border-radius:10px;',
      'box-shadow:0 10px 32px rgba(0,0,0,.45);font:13px/1.55 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;display:flex;flex-direction:column;gap:8px;padding:10px 12px 12px}',
    '#edit-popup[hidden]{display:none}',
    '#edit-popup .ep-head{display:flex;align-items:center;gap:8px}',
    '#edit-popup .ep-title{font-weight:600;font-size:13px;flex:none}',
    '#edit-popup .ep-agent{flex:1;min-width:0;color:var(--dim,#8b93a7);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
    '#edit-popup .ep-agent b{color:var(--accent,#6c9ef8);font-weight:600}',
    '#edit-popup .ep-close{flex:none;background:none;border:0;color:var(--dim,#8b93a7);font-size:16px;line-height:1;cursor:pointer;padding:0 2px}',
    '#edit-popup .ep-close:hover{color:var(--text,#dde3ee)}',
    '#edit-popup textarea{width:100%;height:132px;resize:vertical;background:var(--panel2,#1c2130);color:var(--text,#dde3ee);',
      'border:1px solid var(--border,#2a3040);border-radius:8px;padding:8px 10px;font:inherit;line-height:1.5}',
    '#edit-popup textarea:focus{outline:none;border-color:var(--accent,#6c9ef8)}',
    '#edit-popup .ep-opt{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--dim,#8b93a7);cursor:pointer;user-select:none}',
    '#edit-popup .ep-opt[hidden]{display:none}',
    '#edit-popup .ep-opt input{margin:0}',
    '#edit-popup .ep-warn{color:var(--yellow,#fbbf24);font-size:12px;white-space:pre-wrap}',
    '#edit-popup .ep-warn:empty{display:none}',
    '#edit-popup .ep-foot{display:flex;align-items:center;gap:8px}',
    '#edit-popup .ep-hint{flex:1;min-width:0;color:var(--dim,#8b93a7);font-size:11.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
    '#edit-popup .ep-err{color:var(--red,#f87171);font-size:12px;white-space:pre-wrap}',
    '#edit-popup .ep-err:empty{display:none}',
    '#edit-popup button.ep-btn{background:var(--panel2,#1c2130);color:var(--text,#dde3ee);border:1px solid var(--border,#2a3040);border-radius:6px;padding:5px 12px;cursor:pointer;font-size:13px;font-family:inherit}',
    '#edit-popup button.ep-btn:hover{border-color:var(--accent,#6c9ef8)}',
    '#edit-popup button.ep-send{background:var(--accent,#6c9ef8);border-color:var(--accent,#6c9ef8);color:var(--on-accent,#fff);font-weight:600}',
    '#edit-popup button.ep-btn:disabled{opacity:.6;cursor:default}',
    /* 折叠态:发送后只剩一条小提示 */
    '#edit-popup.ep-sent{width:auto;max-width:min(420px,calc(100vw - 32px));padding:8px 14px;border-color:var(--green,#4ade80);cursor:default;',
      'animation:ep-fade 4s ease-in forwards}',
    '#edit-popup.ep-sent>*{display:none}',
    '#edit-popup.ep-sent .ep-done{display:block;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
    '@keyframes ep-fade{0%,75%{opacity:1}100%{opacity:0}}',
    '@media (prefers-reduced-motion:reduce){#edit-popup.ep-sent{animation:none}}',
  ].join('\n');

  // 语音输入按钮(设置「语音输入」开启时才显示):共用 /static/voice-input.js,未随页面加载时按需拉取
  function attachVoice(ta){
    if(window.VoiceInput){VoiceInput.attach(ta);return}
    if(document.querySelector('script[data-voice-input]'))return;
    var s=document.createElement('script');s.src='/static/voice-input.js?v=20261209-va';s.setAttribute('data-voice-input','1');
    s.onload=function(){if(window.VoiceInput)VoiceInput.attach(ta)};
    document.head.appendChild(s);
  }
  // 「+」附件按钮:共用 /static/file-attach.js,未随页面加载时按需拉取;就位前发送不带附件(按钮尚未出现,用户也选不了)
  var attach=null;
  function attachFiles(ta){
    var go=function(){if(window.FileAttach&&!attach)attach=FileAttach.attach(ta)};
    if(window.FileAttach){go();return}
    if(document.querySelector('script[data-file-attach]'))return;
    var s=document.createElement('script');s.src='/static/file-attach.js?v=20261209-va';s.setAttribute('data-file-attach','1');
    s.onload=go;
    document.head.appendChild(s);
  }
  function ensure(){
    if(root)return root;
    var st=document.createElement('style');st.textContent=CSS;document.head.appendChild(st);
    root=document.createElement('div');root.id='edit-popup';root.hidden=true;
    root.setAttribute('role','dialog');root.setAttribute('aria-modal','false');
    root.innerHTML=
      '<div class="ep-head"><span class="ep-title">✏️ '+esc(T('修改意见'))+'</span>'
      +'<span class="ep-agent">'+esc(T('发给:'))+'<b data-no-i18n></b></span>'
      +'<button type="button" class="ep-close" title="'+esc(T('关闭'))+'" aria-label="'+esc(T('关闭'))+'">×</button></div>'
      +'<textarea data-no-i18n placeholder="'+esc(T('接着写修改意见… (Enter 发送,Shift+Enter 换行)'))+'"></textarea>'
      +'<label class="ep-opt" hidden><input type="checkbox" class="ep-rerun"><span>'+esc(T('顺带重跑受影响的下游任务'))+'</span></label>'
      +'<div class="ep-warn" role="status"></div>'
      +'<div class="ep-err" role="alert"></div>'
      +'<div class="ep-foot"><span class="ep-hint">'+esc(T('发出后到控制台可看主创回复'))+'</span>'
      +'<button type="button" class="ep-btn ep-cancel">'+esc(T('取消'))+'</button>'
      +'<button type="button" class="ep-btn ep-send">'+esc(T('发送'))+'</button></div>'
      +'<div class="ep-done" role="status"></div>';
    document.body.appendChild(root);
    root.querySelector('.ep-close').onclick=close;
    root.querySelector('.ep-cancel').onclick=close;
    root.querySelector('.ep-send').onclick=send;
    var ta=root.querySelector('textarea');
    attachVoice(ta);
    attachFiles(ta);
    ta.addEventListener('keydown',function(e){
      if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){e.preventDefault();send();}   // 与控制台输入框同一快捷键;输入法选词中的 Enter 不发送
      else if(e.key==='Escape'){e.preventDefault();close();}         // 仅焦点在浮窗内时 Esc 关闭,不截获页面其它 Esc
    });
    return root;
  }

  function cleanTarget(t){
    if(!t||typeof t!=='object')return null;
    var files=Array.isArray(t.files)?t.files.filter(Boolean).map(String):[];
    var agents=Array.isArray(t.agents)?t.agents.filter(Boolean).map(String):[];
    return {kind:String(t.kind||''),id:String(t.id||''),ep:String(t.ep||''),label:String(t.label||''),files:files,agents:agents};
  }
  // 冲突提示:同项目正在跑/排队的任务里,消息含本对象 id / 集号 / 文件名的都算相关(启发式,不拦发送)
  function checkConflicts(mine){
    var el=root.querySelector('.ep-warn');el.textContent='';
    var t=mine.target;if(!t)return;
    var keys=[t.id,t.ep].concat((t.files||[]).map(function(f){return String(f).split('/').pop()})).filter(function(k){return k&&k.length>=3});
    if(!keys.length)return;
    fetch('/api/v1/runs').then(function(r){return r.ok?r.json():[]}).then(function(runs){
      if(cur!==mine)return;
      var hits=(runs||[]).filter(function(r){
        if(r.project!==mine.project||(r.status!=='running'&&r.status!=='queued'))return false;
        var m=String(r.message||'');
        return keys.some(function(k){return m.indexOf(k)>=0});
      });
      if(!hits.length)return;
      var names={};hits.forEach(function(r){names[r.agent_name||r.agent]=1});
      el.textContent=F('⚠ 相关任务正在运行:{list},修改可能与之冲突',{list:Object.keys(names).join('、')});
    }).catch(function(){});
  }

  var cur=null;
  function open(opt){
    opt=opt||{};
    var el=ensure();
    clearTimeout(hideTimer);hideTimer=null;
    el.classList.remove('ep-sent');
    el.querySelector('.ep-err').textContent='';
    el.querySelector('.ep-warn').textContent='';
    el.querySelector('.ep-send').disabled=false;el.querySelector('.ep-send').textContent=T('发送');
    var optRow=el.querySelector('.ep-opt');optRow.hidden=true;el.querySelector('.ep-rerun').checked=false;
    el.querySelector('.ep-agent b').textContent=T('项目主创');
    var hint=el.querySelector('.ep-hint');hint.textContent=opt.hint||T('发出后到控制台可看主创回复');hint.title=opt.hint||'';
    cur={project:opt.project||'demo',taskRole:opt.taskRole||opt.agent||'',text:opt.compose||'',
         target:cleanTarget(opt.target),
         onSent:typeof opt.onSent==='function'?opt.onSent:null};
    var ta=el.querySelector('textarea');
    ta.value=cur.text;
    if(attach)attach.clear();
    el.hidden=false;
    ta.focus({preventScroll:true});ta.setSelectionRange(ta.value.length,ta.value.length);
    if(cur.target){
      if(cur.taskRole)cur.target.agents=[cur.taskRole].concat(cur.target.agents.filter(function(id){return id!==cur.taskRole}));
      optRow.hidden=false;
      checkConflicts(cur);
    }
  }
  function close(){
    if(!root)return;
    clearTimeout(hideTimer);hideTimer=null;
    root.hidden=true;root.classList.remove('ep-sent');cur=null;
  }
  function send(){
    if(!root||!cur)return;
    var ta=root.querySelector('textarea'), btn=root.querySelector('.ep-send'), err=root.querySelector('.ep-err');
    var text=ta.value.trim();
    if(!text)return;
    if(attach)text=attach.compose(text);   // 附件:本机文件绝对路径拼在正文末尾,文件不上传
    if(btn.disabled)return;
    var mine=cur;
    err.textContent='';btn.disabled=true;btn.textContent=T('发送中…');
    var body={message:text,project:mine.project};
    if(mine.target){
      body.target=mine.target;
      body.target.rerun_downstream=!!root.querySelector('.ep-rerun').checked;
    }else if(mine.taskRole){
      body.task_role=mine.taskRole;
    }
    fetch('/api/v1/runs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(function(r){
      if(!r.ok)return r.json().catch(function(){return {}}).then(function(d){throw new Error(d.detail||String(r.status))});
      return r.json().catch(function(){return {}});
    }).then(function(j){
      if(cur!==mine)return;
      root.querySelector('.ep-done').textContent=F('✅ 已发送给 {agent}',{agent:T('项目主创')});
      root.classList.add('ep-sent');
      if(attach)attach.clear();
      hideTimer=setTimeout(close,HIDE_MS);
      if(mine.onSent){try{mine.onSent(j||{})}catch(_){}}
    }).catch(function(e){
      if(cur!==mine)return;
      err.textContent=T('发送失败:')+(e&&e.message||e);   // 失败保留原文,用户可改后重发
    }).then(function(){if(cur===mine){btn.disabled=false;btn.textContent=T('发送')}});
  }

  window.EditPopup={open:open,close:close};
})();
