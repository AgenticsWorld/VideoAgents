// Project navigation and media telemetry. The chat/run stream remains the owner of turn state.
const Studio = (() => {
  const chat = '00-orchestration/workflow-orchestrator';
  let pollExternal, externalActive=false;
  let snapshot = null, polling = '', timer, filter = 'all';
  const zh = (cn,en) => I18N.lang === 'zh' ? cn : en;
  const pages = {
    motion3d:['3D Motion','3D Motion'],workflow:['工作流','Workflow'], refs:['参考素材','References'], novel:['原文','Source'],
    characters:['人物','Cast'], scenes:['场景','Scenes'], props:['道具','Props'],
    script:['剧本','Script'], board:['故事板','Board'], storyboard:['分镜与白模','Shots'],
    post:['后期','Post'], videos:['成片','Videos'], code:['动效','Motion'], worldview:['世界观','World']
  };
  const kinds = {image:'图片', video:'视频', music:'音乐', sfx:'音效', tts:'语音', reclaim:'取回视频',
    upscale:'超分', reference:'参考图', model3d:'三维模型', sketch:'手绘', plate:'背景图', world:'世界模型',
    pano:'全景', dialogue:'对白', offscreen:'画外音', post:'后期', board:'故事板', animatic:'动态样片', copy:'复制项目'};
  const labels = {running:['执行中','Active'],queued:['排队','Queued'],done:['完成','Done'],error:['失败','Failed'],interrupted:['中断','Interrupted']};
  const active = r => ['running','queued'].includes(r.status);
  const page = id => /^gt[123]$/.test(id)?'motion3d':/^g6s/.test(id)?'board':/^g[67]/.test(id)?'storyboard':/^g5/.test(id)?'script':
    /^g[34]/.test(id)?'characters':/^g2/.test(id)?'worldview':/^g9/.test(id)?'post':'workflow';

  function overview(data, phases, order) {
    const list=$('#project-overview'), nodes=data.nodes||[];
    const current=nodes.filter(n=>!['expanded','template','done','passed','passed_human_override','skipped','cancelled','waived'].includes(n.state));
    const waiting=current.filter(n=>n.human && n.state==='pending' && n.deps_ready && (!data.frontier || data.frontier.human_waiting?.includes(n.id)));
    const review=current.filter(n=>n.needs_review);
    const available=new Set(data.frontier?.runnable||[]);
    const focus=waiting[0]||current.find(n=>!n.needs_review&&['running','dispatched'].includes(n.state))||
      current.find(n=>available.has(n.id)&&!n.needs_review&&!Object.hasOwn(data.missing_roles||{},n.agent))||
      current.find(n=>n.human&&n.state==='blocked')||current.find(n=>n.state==='blocked');
    const missing=[...new Set(Object.entries(data.missing_roles||{}).map(([role,plugin])=>plugin||role))];
    const inactive=(data.inactive_skills||[]).map(s=>[s.scope,s.skill_id.split('/').pop()].filter(Boolean).join(' · '));
    const ep=focus?.id.match(/ep\d+/)?.[0]||(data.frontier?.current_episode?'ep'+String(data.frontier.current_episode).padStart(2,'0'):'');
    const link=(key,episode=ep)=>'/preview/'+key+'?project='+encodeURIComponent(curProj())+(episode?'&ep='+encodeURIComponent(episode):'');
    const name=key=>zh(...pages[key]);
    const count=order.reduce((n,k)=>n+phases.get(k).n,0);
    const done=order.reduce((n,k)=>n+phases.get(k).done,0);
    const keys=PROJ_TYPE==='film'?['refs','script','characters','scenes','props','storyboard','post','videos']:
      PROJ_TYPE==='3d-motion'?['refs','motion3d','workflow','videos']:
      ['refs',PROJ_TYPE==='code-video'?'code':'storyboard','post','videos'];
    const gates=waiting.slice(0,3).map(n=>`<a class="studio-gate" href="${link(page(n.id),n.id.match(/ep\d+/)?.[0])}">
      <small>${zh('待确认','Review')} · ${esc(n.id.match(/ep\d+/)?.[0]?.toUpperCase()||name(page(n.id)))}</small>
      <strong>${esc(n.checkpoint||n.id)} <span>↗</span></strong></a>`).join('');
    $('#studio-progress').innerHTML=`<div class="studio-line"><b>${zh('制作进度','Production')}</b><a href="${link('workflow')}">${name('workflow')} ↗</a></div>
      <div class="studio-figure">${count?Math.round(100*done/count)+'%':'—'} <small>${count?done+' / '+count+' '+zh('节点','steps'):zh('等待立项','No workflow yet')}</small></div>
      <progress max="${count||1}" value="${done}"></progress>
      ${review.length?`<a class="studio-alert" href="${link('workflow')}">${zh('待核对','Needs review')} · ${review.length} ${zh('项无活动运行记录','without active runs')} ↗</a>`:''}
      ${missing.length?`<div class="studio-alert">${zh('专业或插件未启用','Unavailable role or plugin')} · ${esc(missing.join(', '))}</div>`:''}
      ${inactive.length?`<button class="studio-alert" id="inactive-skills">${zh('指定技能未生效','Inactive selections')} · ${esc(inactive.join(', '))} ↗</button>`:''}
      ${gates || (focus?`<a class="studio-gate" href="${link('workflow')}"><small>${focus.state==='blocked'?zh('已暂缓','On hold'):zh('当前任务','Current task')}</small><strong>${esc(focus.id)} ↗</strong></a>`:'')}`;
    if(inactive.length)$('#inactive-skills').onclick=()=>openProjectSkills();
    list.innerHTML=`<div class="studio-line"><b>${zh('项目资料','Workspace')}</b></div>
      <div class="studio-links">${keys.map(k=>`<a href="${link(k)}">${name(k)} <span>↗</span></a>`).join('')}</div>
      ${order.length?`<div class="studio-line"><b>${zh('制作阶段','Stages')}</b><small>${zh('已完成 / 总数','Done / Total')}</small></div>`:''}
      ${order.map(k=>{const x=phases.get(k);
        const cls=x.fail?'bad':x.live?'focus':x.n===x.done?'complete':'';
        return `<a class="studio-phase ${cls}" href="${link('workflow')}"><i></i>${esc(t(STAGE_NAMES[k]||k))}<small>${x.done} / ${x.n}</small></a>`
      }).join('')}`;
  }

  function tasks() {
    const box=$('#parallel-jobs');
    if (!snapshot || snapshot.project!==curProj()) {
      box.textContent=zh('读取任务中…','Loading tasks…');return;
    }
    if(snapshot.error){box.textContent=zh('任务状态暂不可用，正在重试','Task status unavailable. Retrying…');return}
    const {counts, tasks:rows}=snapshot;
    const visible=rows.filter(r=>filter==='all'||filter===r.status||(filter==='error'&&!['queued','running','done'].includes(r.status)));
    const render=r=>{
      const cls=Object.hasOwn(labels,r.status)?r.status:'error';
      const sec=r.started?fmtRunDur((Number(r.ended)||Date.now()/1000)-Number(r.started)):'';
      const progress=r.total?` · ${Number(r.done)||0}/${Number(r.total)}`:'';
      return `<div class="media-row ${cls}"><i></i><div><b>${esc(zh(kinds[r.kind]||r.kind,r.kind))}${progress}</b>
        <small title="${esc(String(r.label||''))}">${esc(String(r.label||''))}</small></div>
        <small>${zh(...labels[cls])}<br>${esc(sec)}</small></div>`;
    };
    box.innerHTML=`<div class="studio-counts">${Object.keys(counts).map(k=>
      `<button type="button" data-state="${k}" aria-pressed="${filter===k}"><b>${counts[k]}</b>${zh(...labels[k])}</button>`).join('')}</div>
      <div class="studio-line"><b>${zh('媒体与后台任务','Media & tools')}</b>
      <button data-state="all">${filter==='all'?zh('近期','Recent'):zh('清除筛选','Clear filter')}</button></div>
      ${visible.map(render).join('')||`<div class="studio-empty">${filter==='all'?zh('暂无并行任务','No parallel tasks'):zh('没有匹配任务','No matches')}</div>`}`;
  }
  async function refresh() {
    const project=curProj();
    if(polling===project)return;
    clearTimeout(timer);
    polling=project;
    if(snapshot?.project!==project){filter='all';tasks()}
    try{
      const result=await api('/api/v1/projects/'+encodeURIComponent(project)+'/studio/tasks');
      if(project===curProj())snapshot={project,...result};
    }catch(e){if(project===curProj())snapshot={project,error:true}}
    finally{
      if(polling===project){
        polling='';tasks();
        const busy=snapshot?.tasks?.some(active)||Object.values(RUNS).some(r=>r.project===project&&active(r));
        timer=setTimeout(refresh,document.hidden?30000:busy||externalActive?2500:9000);
      }
    }
  }
  let archiveRequest=0;
  async function loadArchives(){
    const open=$('#archive-open'), modal=$('#archive'), role=$('#archive-role'), log=$('#archive-log');
    const project=curProj(), base='/api/v1/projects/'+encodeURIComponent(project);
    const seq=++archiveRequest;
    if(modal.open)modal.close();
    open.hidden=true;
    log.replaceChildren();role.replaceChildren();
    let archives;
    try{archives=await api(base+'/studio/archives')}catch{return}
    if(seq!==archiveRequest||project!==curProj()||!archives.length)return;
    open.textContent=zh('旧工位对话','Archived chats')+' · '+archives.length;
    open.hidden=false;
    $('#archive-title').textContent=project+' · '+zh('旧工位对话（只读）','Archived chats (read only)');
    $('#archive-close').ariaLabel=zh('关闭','Close');
    role.setAttribute('aria-label',zh('历史工位','Archived role'));
    for(const row of archives){
      const name=AGENTS.find(a=>a.id===row.agent)?.name;
      role.add(new Option(name?agentName(name)+' · '+row.agent:row.agent,row.agent));
    }
    const older=$('#archive-older'), newer=$('#archive-newer'), size=50;
    older.textContent=zh('更早消息','Older messages');newer.textContent=zh('较新消息','Newer messages');
    let offset=0, page=0;
    async function read(skip){
      const request=++page;
      older.disabled=newer.disabled=true;
      log.textContent=zh('读取中…','Loading…');
      try{
        const rows=await api(base+'/agents/'+encodeURIComponent(role.value)+'/messages?limit='+(size+1)+'&offset='+skip);
        if(seq!==archiveRequest||request!==page)return;
        offset=skip;
        older.disabled=rows.length<=size;newer.disabled=offset===0;
        log.replaceChildren();
        for(const row of rows.slice(-size)){
          const item=document.createElement('article'), label=document.createElement('small');
          label.textContent=(row.role==='user'?zh('用户','User'):role.value)+(row.ts?' · '+fmtTs(row.ts):'');
          item.append(label,document.createTextNode(row.text));log.append(item);
        }
        if(!rows.length)log.textContent=zh('暂无消息','No messages');
        log.scrollTop=log.scrollHeight;
      }catch(e){if(seq===archiveRequest&&request===page)log.textContent=e.message}
    }
    role.onchange=()=>read(0);
    older.onclick=()=>read(offset+size);newer.onclick=()=>read(Math.max(0,offset-size));
    open.onclick=()=>{modal.showModal();read(0)};
    $('#archive-close').onclick=()=>modal.close();
  }

  function externalProgress(next,prev){
    const box=$('#external-progress');
    if(!next){
      if(!box.hidden)box.querySelector('small').textContent=zh('连接中断，正在重试','Reconnecting…');
      return;
    }
    const s=next.session;
    externalActive=s?.status==='running';
    const transition=s?.status!==prev?.session?.status||s?.id!==prev?.session?.id;
    if(transition||prev&&next.dag!==prev.dag)loadStageRow();
    if(transition)refresh();
    box.hidden=!s;
    if(!s){box.replaceChildren();return}
    const labels={running:['执行中','Active'],waiting:['已暂停','Paused'],error:['失败','Failed'],
      done:['本轮完成','Finished'],stale:['长时间未更新','No recent update']};
    const heading=zh(...labels[s.status]);
    if(box.querySelector('small')?.textContent===heading&&JSON.stringify(next)===JSON.stringify(prev))return;
    const project=encodeURIComponent(curProj());
    const links=next.files.map(f=>{
      const url='/api/v1/projects/'+project+'/artifacts/'+f.path.split('/').map(encodeURIComponent).join('/')+'?v='+f.version;
      const thumb=/\.(png|jpe?g|webp|gif)$/i.test(f.path)?`<img loading="lazy" alt="" src="${esc(url)}">`:'';
      return `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer" title="${esc(f.path)}">${thumb}<span dir="auto">${esc(f.path)}</span> ↗</a>`;
    }).join('');
    box.dataset.status=s.status;
    box.innerHTML=`<div class="studio-line"><b>other</b><small>${heading}</small></div>
      <div class="ext-step"><a href="/preview/workflow?project=${project}">${esc(s.node||zh('项目工作流','Workflow'))}</a>
      <time>${new Date(s.updated*1000).toLocaleTimeString()}</time></div>
      ${s.note?`<p>${esc(s.note)}</p>`:''}
      ${links?`<div class="ext-output">${zh('最新产物','Latest outputs')}${links}</div>`:''}`;
  }

  let handoffRequest=0;
  async function openHandoff(){
    const project=curProj(),seq=++handoffRequest,dialog=$('#handoff'),prompt=$('#handoff-prompt');
    const status=$('#handoff-status'),warning=$('#handoff-warning'),copy=$('#handoff-copy');
    const current=()=>seq===handoffRequest&&dialog.open&&project===curProj();
    $('#handoff-title').textContent='other · '+project;
    $('#handoff-help').textContent=zh(
      '将提示词粘贴到能访问项目目录的 Codex 或 Claude Code 中。接手后，右栏会自动显示进度和最新产物。',
      'Paste this prompt into Codex, Claude Code or another tool with access to the paths below. Watch progress and outputs on the right.');
    const close=$('#handoff-close'),refresh=$('#handoff-refresh');
    close.textContent=zh('关闭','Close');close.onclick=()=>dialog.close();
    refresh.textContent=zh('刷新','Refresh');refresh.onclick=openHandoff;
    copy.textContent=zh('复制提示词','Copy prompt');copy.disabled=true;
    prompt.value='';warning.textContent='';status.textContent=zh('读取中…','Loading…');
    if(!dialog.open)dialog.showModal();
    try{
      const data=await api('/api/v1/projects/'+encodeURIComponent(project)+'/studio/handoff?lang='+encodeURIComponent(I18N.lang));
      if(!current())return;
      if(data.project!==project||!data.prompt)throw new Error(zh('项目已变化，请刷新','Project changed. Refresh to try again.'));
      warning.textContent=[
        data.external_id&&zh('已有外部会话正在执行，请勿重复接手。','An external session is active. Avoid starting a second one.'),
        data.busy&&zh('请等控制台任务结束后再接手，避免重复生成。','Wait for console tasks to finish to avoid duplicate work.'),
        data.automatic&&zh('接手前请关闭本项目的自动运行和全自动模式。','Disable auto-run and full automation before resuming.')
      ].filter(Boolean).join(' ');
      prompt.value=data.prompt;prompt.scrollTop=0;status.textContent='';copy.disabled=false;
      copy.onclick=async()=>{
        const ok=await copyText(prompt.value,prompt);
        if(!current())return;
        status.textContent=ok?zh('已复制','Copied'):zh('已全选，请手动复制','Text selected. Copy manually.');
      };
    }catch(e){
      if(!current())return;
      warning.textContent=e.message.startsWith('Project not found')
        ?zh('请先创建或选择一个已有项目。','Create or select an existing project first.'):e.message;
      status.textContent=zh('读取失败','Unable to load');
    }
  }

  function start(){
    pollExternal=HarnessLive.watch(externalProgress);
    $('#parallel-jobs').onclick=e=>{
      const btn=e.target.closest('[data-state]');if(!btn)return;
      filter=filter===btn.dataset.state?'all':btn.dataset.state;tasks();
    };
    document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});
    refresh();
  }
  function syncApprovals(){
    for(const el of document.querySelectorAll('#confirms .confirm-box')){
      el.hidden=!!el.dataset.project&&el.dataset.project!==curProj();
    }
  }
  return {chat,overview,start,refresh,refreshExternal:()=>pollExternal?.(),loadArchives,openHandoff,zh,active,syncApprovals};
})();
