JSON.stringify((function(){
  var nodes = [];
  function walk(root){
    if (!root) return;
    var els = root.querySelectorAll ? root.querySelectorAll('*') : [];
    for (var i=0;i<els.length;i++){
      var e = els[i];
      nodes.push(e);
      if (e.shadowRoot) walk(e.shadowRoot);
    }
  }
  walk(document);
  var labels = nodes.map(function(e){
    return e.getAttribute && (e.getAttribute('aria-label') || '');
  }).filter(Boolean);
  var joined = labels.join(' | ').toLowerCase();
  var inCall = /mute my microphone|unmute my microphone|start my video|stop my video|leave meeting|manage participants/.test(joined);
  var body = (document.body && document.body.innerText || '').slice(0, 4000).toLowerCase();
  var ended = /meeting has ended|you left the meeting|rejoin|meeting is over/.test(body);
  var nameCandidates = [];
  nodes.forEach(function(e){
    var c = (e.className && e.className.toString) ? e.className.toString() : '';
    var t = (e.textContent || '').trim();
    if (/participant/i.test(c) && t.length > 1 && t.length < 60 && (!e.children || e.children.length === 0)) {
      nameCandidates.push(t);
    }
  });
  var names = nameCandidates.filter(function(v,i,a){ return a.indexOf(v) === i; }).slice(0, 40);
  var count = 0;
  labels.forEach(function(l){
    var m = l.match(/(\d+)\s*part[i]?c[i]?pants/i);
    if (m) count = Math.max(count, parseInt(m[1], 10));
  });
  var tileInfo = [];
  nodes.forEach(function(el){
    var c = (el.className && el.className.toString) ? el.className.toString() : '';
    var t = (el.textContent || '').trim();
    if (/video|tile|gallery|speaker/i.test(c) && tileInfo.length < 12 && t.length > 1 && t.length < 80) {
      tileInfo.push({cls: c.slice(0, 50), text: t.split('\n')[0].slice(0, 40)});
    }
  });
  var nameFromTiles = [];
  tileInfo.forEach(function(t){
    var m = t.text.match(/^([A-Z][\w.'-]*(?:\s+[A-Z][\w.'-]*){0,3})$/);
    if (m && nameFromTiles.indexOf(m[1]) === -1) nameFromTiles.push(m[1]);
  });
  var speaking = "";
  nodes.forEach(function(el){
    var c = (el.className && el.className.toString) ? el.className.toString() : '';
    if (!speaking && /speaker-active-container/.test(c)) {
      var t = (el.textContent || '').trim().split('\n')[0];
      if (t && t.length < 60) speaking = t;
    }
  });
  nodes.forEach(function(el){
    var c = (el.className && el.className.toString) ? el.className.toString() : '';
    var a = (el.getAttribute && (el.getAttribute('aria-label') || '')) || '';
    if (!speaking && /speaking|active-speaker|audio-level/i.test(c)) {
      var row = el.closest ? el.closest('[class*=participant]') : null;
      var t = ((row && row.textContent) || el.textContent || '').trim();
      if (t && t.length < 60) speaking = t.split('\n')[0];
    }
    if (!speaking && /is speaking/i.test(a)) speaking = a.replace(/is speaking/i, '').trim();
  });
  var hostRow = null, paneClasses = [];
  nodes.forEach(function(e){
    var t = (e.textContent || '').trim();
    var c = (e.className && e.className.toString) ? e.className.toString() : '';
    if (!hostRow && t.length < 40 && /host,\s*me/i.test(t)) {
      hostRow = {cls: c, text: t};
    }
    if (/participant/i.test(c) && paneClasses.length < 6) {
      paneClasses.push({cls: c.slice(0, 60), text: t.slice(0, 40)});
    }
  });
  return {
    tileInfo: tileInfo,
    speaking: speaking,
    tileNames: nameFromTiles,
    hostRow: hostRow,
    paneClasses: paneClasses,
    inCall: inCall && !ended,
    ended: ended,
    muted: /unmute my microphone/.test(joined),
    labelCount: labels.length,
    labels: labels.slice(0, 30),
    names: names,
    count: count,
    title: document.title,
    snippet: (document.body && document.body.innerText || '').slice(0, 100)
  };
})())
