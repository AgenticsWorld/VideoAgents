// Poll a small, project-scoped snapshot. A local CLI may write it without a live API connection.
(() => {
  const project = () => document.getElementById('project')?.value.trim() || 'demo';
  function watch(onChange) {
    let previous, pending = false, lastProject = '';
    async function poll() {
      if (pending || document.hidden) return;
      const name = project();
      pending = true;
      try {
        const response = await fetch('/api/v1/projects/'+encodeURIComponent(name)+'/studio/external', {cache:'no-store'});
        if (!response.ok) throw new Error(String(response.status));
        const next = await response.json();
        if (name !== project() || !Array.isArray(next.files)) return;
        onChange(next, lastProject === name ? previous : null);
        previous = next;
        lastProject = name;
      } catch {
        if (name === project()) onChange(null, lastProject === name ? previous : null);
      } finally {
        pending = false;
      }
    }
    document.addEventListener('visibilitychange', poll);
    setInterval(poll, 2000);
    poll();
    return poll;
  }

  if (!location.pathname.startsWith('/preview/')) {
    window.HarnessLive = {watch};
    return;
  }
  // Use each preview's own refresh action so the active episode and selection are preserved.
  const page = location.pathname.split('/').pop();
  const sources = {
    novel: /^novel\//, refs: /^refs\//, script: /^story\//, worldview: /^bible\//,
    characters: /^(bible|assets\/concepts|assets)\/(characters|costumes|voices)/,
    scenes: /^(bible|assets\/concepts|assets)\/(scenes|environments)/, creatures: /^(bible|assets\/concepts|assets)\/creatures/,
    props: /^(bible|assets\/concepts|assets)\/props/, board: /^(directing|assets\/storyboards?|bible)\//,
    storyboard: /^(directing|assets|bible)\//, post: /^(assets|directing|edit)\//,
    videos: /^(edit|publish|codevideo|digital-human|mashup|av)\//, code: /^codevideo\//
  };
  const reload = document.getElementById('reload');
  if (!reload) return;
  let changed = false, edited = false;
  document.addEventListener('input', e => {
    if (e.target.matches('textarea,input[type=text],[contenteditable=true]')) edited = true;
  });
  reload.addEventListener('click', () => { changed = edited = false; });
  watch((next, prev) => {
    if (!next || !prev) return;
    if (page === 'workflow') {
      changed ||= next.dag !== prev.dag || next.session?.status !== prev.session?.status;
    } else if (next.session || prev.session) {
      const versions = data => data.files.filter(f => sources[page]?.test(f.path)).map(f => [f.path,f.version]);
      changed ||= JSON.stringify(versions(next)) !== JSON.stringify(versions(prev));
    }
    if (!changed || edited || document.hidden || document.querySelector('dialog[open],:focus:is(input,textarea,select,[contenteditable])')) return;
    if ([...document.querySelectorAll('video,audio')].some(m => !m.paused && !m.ended)) return;
    if ([...document.querySelectorAll('.modal,[role=dialog]')].some(m => m.getClientRects().length)) return;
    reload.click();
  });
})();
