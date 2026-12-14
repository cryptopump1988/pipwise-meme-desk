/* Pipwise Meme Desk - dashboard. Paper signals only. */
const C = {g:'#36e39a', g2:'#1f9e68', r:'#ff4d6a', a:'#f2b134', b:'#4aa3ff', c:'#45e0d0', p:'#9d8cff', t:'#cfd8e3', d:'#6b7a8f', l:'#1a2433'};
const REMOTE = 'https://raw.githubusercontent.com/cryptopump1988/pipwise-meme-desk/main/docs/data/';
const RAW = 'https://raw.githubusercontent.com/cryptopump1988/pipwise-meme-desk/main/docs/data/';
const $ = id => document.getElementById(id);
const pct = (x, d=1) => x==null||isNaN(x) ? '—' : (x>=0?'+':'') + (x*100).toFixed(d) + '%';
const pc0 = (x, d=1) => x==null||isNaN(x) ? '—' : (x*100).toFixed(d) + '%';
const usd = x => (x<0?'-':'+') + '$' + Math.abs(x).toLocaleString('en-US', {maximumFractionDigits:0});
let B = null, L = null, MODE = 'BACKTEST REPLAY';

async function getJSON(name) {
  const local = location.protocol.startsWith('http') && !location.host.includes('appassets');
  const urls = name === 'live.json'
    ? [RAW + name + '?t=' + Date.now(), REMOTE + name + '?t=' + Date.now(), 'data/' + name]
    : (local ? ['data/' + name] : ['data/' + name, REMOTE + name]);
  for (const u of urls) { try { const r = await fetch(u, {cache:'no-store'}); if (r.ok) return await r.json(); } catch (e) {} }
  return null;
}

/* ---------- canvas helpers ---------- */
function cv(id) {
  const c = $(id); const dpr = window.devicePixelRatio || 1;
  const w = c.clientWidth || 300, h = c.height_css || (c.height_css = c.getAttribute('height')|0 || c.clientHeight || 150);
  c.style.height = h + 'px'; c.width = w * dpr; c.height = h * dpr;
  const x = c.getContext('2d'); x.setTransform(dpr,0,0,dpr,0,0); x.font = '9px monospace'; return [x, w, h];
}
function grid(x, w, h, n=4) { x.strokeStyle = '#111a27'; x.lineWidth = 1; for (let i=1;i<n;i++){ x.beginPath(); x.moveTo(0, h*i/n); x.lineTo(w, h*i/n); x.stroke(); } }
function scale(arr, pad=0.08) { let lo=Math.min(...arr), hi=Math.max(...arr); if (lo===hi){lo-=1;hi+=1;} const p=(hi-lo)*pad; return [lo-p, hi+p]; }
function path(x, s, w, h, lo, hi, col, lw=1.4, fill=null) {
  if (!s.length) return; x.beginPath();
  s.forEach((v,i)=>{ const px = i*(w/(Math.max(1,s.length-1))), py = h - (v-lo)/(hi-lo)*h; i?x.lineTo(px,py):x.moveTo(px,py); });
  x.strokeStyle = col; x.lineWidth = lw; x.stroke();
  if (fill) { x.lineTo(w, h); x.lineTo(0, h); x.closePath(); x.fillStyle = fill; x.fill(); }
}
function hline(x, w, h, lo, hi, v, col, dash=[3,3]) { const y = h-(v-lo)/(hi-lo)*h; x.setLineDash(dash); x.strokeStyle=col; x.beginPath(); x.moveTo(0,y); x.lineTo(w,y); x.stroke(); x.setLineDash([]); return y; }
function spark(el, s, col) { const c = document.createElement('canvas'); c.setAttribute('height', 26); el.appendChild(c); requestAnimationFrame(()=>{ const [x,w,h]=cv2(c); const [lo,hi]=scale(s); path(x,s,w,h,lo,hi,col,1.2); }); }
function cv2(c){ const dpr=window.devicePixelRatio||1, w=c.clientWidth||200, h=+c.getAttribute('height'); c.style.height=h+'px'; c.width=w*dpr; c.height=h*dpr; const x=c.getContext('2d'); x.setTransform(dpr,0,0,dpr,0,0); return [x,w,h]; }

/* ---------- data shaping ---------- */
function coins() {
  if (MODE.startsWith('LIVE')) return L.coins;
  return B.replay.map(r => ({sym: r.sym || (r.name||'').slice(0,8), name: r.name, mint: r.mint_address, mig_ts: r.mig_ts,
    score: r.score, signal: r.score >= B.threshold ? 'BUY' : 'SKIP', chg: r.net, age_min: null,
    feat: {grads_last_1h: r.grads_last_1h, reg_wr_6h: r.reg_wr_6h, n_socials: r.n_socials, hour_utc: r.hour_utc}, checks: null, label: r.label}));
}
function wallet() {
  const P = L && L.paper;
  if (P && P.trades > 0) return {mode:'LIVE PAPER', pnl: P.equity - P.start, n: P.trades, wr: P.win_rate, aw: P.avg_win, al: P.avg_loss,
    avg: (P.equity - P.start) / P.trades / 100, med: null, hist: P.hist, tpd: null, safe: null};
  const s = B.test_selected;
  return {mode:'BACKTEST', pnl: s.expectancy * 100 * s.n, n: s.n, wr: s.win_rate, aw: s.avg_win, al: s.avg_loss, avg: s.expectancy,
    med: s.median, hist: B.pnl_hist.counts, tpd: s.trades_per_day, safe: s.not_high_risk};
}

/* ---------- panels ---------- */
function header() {
  const cs = coins(); const top = cs[0] || {};
  $('mode').textContent = MODE;
  $('h-sol').textContent = L && L.sol ? '$' + (+L.sol).toFixed(2) : (B.sol_hist ? '$' + B.sol_hist.at(-1).toFixed(2) : '—');
  $('h-score').textContent = top.score != null ? top.score.toFixed(3) : '—';
  $('h-thr').textContent = (L ? L.threshold : B.threshold).toFixed(3);
  $('h-edge').textContent = pct(B.test_selected.expectancy);
  const items = cs.slice(0, 14).map(c => c.signal === 'BUY'
    ? `<span class="g">BUY</span> · $${c.sym} · SCORE ${c.score.toFixed(3)} ≥ ${B.threshold.toFixed(3)} · <span class="g">PAPER ENTRY AT GRADUATION</span>`
    : `NO BUY · $${c.sym} · SCORE ${c.score.toFixed(3)} &lt; ${B.threshold.toFixed(3)} · <span class="w">WAIT FOR A STRONGER SETUP</span>`);
  $('tape').innerHTML = items.join(' &nbsp;·&nbsp; ');
}
function walletPanel() {
  const W = wallet();
  $('w-mode').textContent = W.mode;
  $('w-pnl').textContent = usd(W.pnl); $('w-pnl').className = 'big' + (W.pnl < 0 ? ' neg' : '');
  $('w-avg').textContent = pct(W.avg, 2);
  $('w-tpd').textContent = W.tpd ? W.tpd.toFixed(1) : (W.n + ' total');
  $('w-wr').textContent = pc0(W.wr);
  $('w-safe').textContent = W.safe != null ? pc0(W.safe) : '—';
  $('w-base').textContent = 'ALL COINS ' + pc0(B.test_all.win_rate) + ' WIN';
  $('w-aw').textContent = pct(W.aw, 0); $('w-al').textContent = pct(W.al, 0); $('w-med').textContent = pct(W.med, 0);
  const [x,w,h] = cv('c-hist'); grid(x,w,h);
  const hc = W.hist || [], mx = Math.max(1, ...hc), bw = w / Math.max(1, hc.length);
  const zeroIdx = W.mode === 'BACKTEST' ? B.pnl_hist.edges.findIndex(e => e >= 0) : Math.round(hc.length/3);
  hc.forEach((v,i) => { const bh = v/mx*(h-12); x.fillStyle = i < zeroIdx ? '#a83246' : C.g; x.fillRect(i*bw+1, h-bh, bw-2, bh); });
  x.strokeStyle = C.a; x.beginPath(); x.moveTo(zeroIdx*bw, 0); x.lineTo(zeroIdx*bw, h); x.stroke();
  x.fillStyle = C.d; x.fillText('-100%', 2, 10); x.fillText('+300%', w-36, 10);
}
function edgePanel() {
  const cs = coins().slice(0, 60).reverse(); const thr = L ? L.threshold : B.threshold;
  const s = cs.map(c => c.score), e = cs.map(c => c.score - thr);
  const [x,w,h] = cv('c-edge'); grid(x,w,h);
  const h1 = h*0.58, [lo,hi] = scale(s.concat([thr]));
  x.save(); path(x, s, w, h1, lo, hi, '#e8eef7', 1.3); hline(x, w, h1, lo, hi, thr, C.a); x.restore();
  x.fillStyle = C.d; x.fillText('SCORE · BUY LINE · ' + cs.length + ' GRADS', 4, 10);
  x.save(); x.translate(0, h1+8); const h2 = h-h1-8, [l2,h2v] = scale(e.concat([0]));
  const z = h2 - (0-l2)/(h2v-l2)*h2;
  e.forEach((v,i)=>{ const px=i*(w/Math.max(1,e.length-1)), py=h2-(v-l2)/(h2v-l2)*h2; x.fillStyle = v>=0?'rgba(54,227,154,.6)':'rgba(255,77,106,.45)'; x.fillRect(px-1, Math.min(py,z), Math.max(2,w/e.length-1), Math.abs(py-z)); });
  x.restore();
  $('e-edge').textContent = pct(B.test_selected.expectancy, 2);
  $('e-auc').textContent = B.auc_test.toFixed(3);
  $('e-thr').textContent = thr.toFixed(3);
  const top = cs.at(-1); $('e-fill').textContent = top ? (top.score - thr >= 0 ? '+' : '') + (top.score - thr).toFixed(3) : '—';
}
function regimePanel() {
  const s = B.rolling_all; const [x,w,h] = cv('c-regime');
  x.fillStyle = 'rgba(255,77,106,.10)'; x.fillRect(0, 0, w, h);
  const [lo,hi] = [0.08, 0.36]; const y = v => h-(v-lo)/(hi-lo)*h;
  x.fillStyle = 'rgba(54,227,154,.10)'; x.fillRect(0, 0, w, y(0.22));
  grid(x,w,h); path(x, s, w, h, lo, hi, C.c, 1.3);
  hline(x,w,h,lo,hi,B.test_all.win_rate,C.a); hline(x,w,h,lo,hi,B.test_selected.win_rate,C.g);
  x.fillStyle = C.g; x.fillText('PICKS ' + pc0(B.test_selected.win_rate), 4, y(B.test_selected.win_rate)-3);
  x.fillStyle = C.a; x.fillText('ALL ' + pc0(B.test_all.win_rate), 4, y(B.test_all.win_rate)-3);
  x.fillStyle = C.d; x.fillText(B.test_period.join(' → '), w-130, h-4);
  $('o-safe').textContent = pc0(B.test_selected.not_high_risk);
  $('o-pw').textContent = pc0(B.test_selected.win_rate);
  $('o-aw').textContent = pc0(B.test_all.win_rate);
}
function solPanel() {
  const liveSol = L && L.sol_hist && L.sol_hist.length > 3; const s = liveSol ? L.sol_hist : B.sol_hist;
  $('s-lbl').textContent = liveSol ? 'SOL/USD · 1H · LIVE' : 'SOL/USD · 1H · BACKTEST DATA';
  const [x,w,h] = cv('c-sol'); grid(x,w,h); const [lo,hi] = scale(s);
  // candles from consecutive hours
  const bw = w / s.length;
  for (let i=1;i<s.length;i++){ const o=s[i-1], c=s[i], up=c>=o; x.fillStyle = up?C.g:C.r; const y1=h-(Math.max(o,c)-lo)/(hi-lo)*h, y2=h-(Math.min(o,c)-lo)/(hi-lo)*h; x.fillRect(i*bw, y1, Math.max(1,bw-1), Math.max(1,y2-y1)); }
  path(x, s, w, h, lo, hi, 'rgba(74,163,255,.6)', 1);
  const chg = s.at(-1)/s[0]-1; $('s-px').innerHTML = '$' + s.at(-1).toFixed(2) + ' <span class="' + (chg>=0?'gv':'rv') + '">' + pct(chg,2) + '</span>';
  const cs = coins().slice(0, 12); const thr = L ? L.threshold : B.threshold;
  $('s-grads').textContent = (L && L.grads_last_1h != null ? L.grads_last_1h : '—') + ' grads/1h';
  const up = cs.filter(c=>c.score>=thr), dn = cs.filter(c=>c.score<thr);
  const row = (c, cls) => `<tr><td class="${cls}">${(c.score*100).toFixed(1)}</td><td>$${(c.sym||'').slice(0,9)}</td><td style="text-align:right" class="${c.chg>0?'gv':'rv'}">${c.chg==null?'—':pct(c.chg,0)}<span class="bar" style="width:${Math.min(100,c.score*200)}%;background:${cls==='gv'?C.g:C.r}"></span></td></tr>`;
  $('ladder').innerHTML = dn.slice(0,5).map(c=>row(c,'rv')).join('') + `<tr class="last"><td>Line: ${(thr*100).toFixed(1)}</td><td></td><td style="text-align:right">Picks above</td></tr>` + up.slice(0,5).map(c=>row(c,'gv')).join('');
}
function shellPanel() {
  const cs = coins(); const f = (cs[0] && cs[0].feat) || {};
  const hist = k => cs.slice(0, 30).map(c => (c.feat||{})[k]).filter(v => v!=null).reverse();
  const items = [
    ['GRAD PACE', (f.grads_last_1h ?? '—') + '/H', 'GRADUATIONS IN LAST HOUR · FEWER = BETTER', 'grads_last_1h', C.a],
    ['REGIME WIN', f.reg_wr_6h!=null ? pc0(f.reg_wr_6h) : '—', 'WIN RATE OF GRADS 1-7H AGO', 'reg_wr_6h', C.g],
    ['SOCIALS', (f.n_socials ?? '—') + '/3', 'X · WEBSITE · TELEGRAM', 'n_socials', C.b],
    ['HOUR UTC', (f.hour_utc ?? '—') + 'H', 'BEST 07-12 UTC IN BACKTEST', 'hour_utc', C.p],
    ['DESC LEN', (f.desc_len ?? '—'), 'LONGER DESCRIPTION = BETTER', 'desc_len', C.c],
    ['BUY LINE', (L ? L.threshold : B.threshold).toFixed(3), 'P98 OF TRAINING SCORES', null, C.a],
  ];
  $('inputs').innerHTML = '';
  items.forEach(([k,v,d,key,col]) => { const el = document.createElement('div'); el.className='it';
    el.innerHTML = `<div class="t"><span class="k" style="color:#e8eef7">${k}</span><span class="v" style="color:${col}">${v}</span></div><div class="k">${d}</div>`;
    $('inputs').appendChild(el); const s = key ? hist(key) : coins().slice(0,30).map(c=>c.score).reverse(); if (s.length>2) spark(el, s, col); });
  const st = B.test_selected;
  $('sv1').textContent = `AVG ${pct(st.expectancy,1)} · ${st.n} PICKS · WIN ${pc0(st.win_rate)} · ALL ${pc0(B.test_all.win_rate)}`;
  $('sv2').textContent = `GRADS SCANNED ${B.n_total.toLocaleString()} · AUC ${B.auc_test.toFixed(3)}`;
  $('sv3').textContent = `P(EDGE>0) ${pc0(B.posterior.p_gt_0,0)} · 95% CI ${pct(B.posterior.ci95[0],1)} TO ${pct(B.posterior.ci95[1],1)}`;
  // fill orbit list
  const top = [...cs].sort((a,b)=>b.score-a.score)[0];
  if (top) { $('fo-sym').textContent = '$' + top.sym + ' · ' + (top.signal||''); $('fo-n').textContent = (top.score*100).toFixed(1); $('fo-d').textContent = (top.name||'') + (top.mint ? ' · ' + top.mint.slice(0,6) + '…' : ''); }
  $('events').innerHTML = cs.slice(0, 15).map((c,i) => {
    const ev = c.signal === 'BUY' ? 'ENTRY' : (c.signal === 'WATCH' || c.signal === 'PENDING' ? 'WATCH' : 'SKIP');
    const out = c.chg != null ? ' · 1H ' + pct(c.chg,0) : '';
    const chk = (c.checks||[]).map(k => `<span class="chk ${k.ok===true?'y':k.ok===false?'n':'u'}" title="${k.name}"></span>`).join('');
    return `<div class="ev"><div class="a"><span class="t"><span class="k">${String(i+1).padStart(3,'0')}</span> <span class="${ev}">${ev}</span></span><span class="n ${ev}">${(c.score*100).toFixed(1)}</span></div><div class="d">$${c.sym} · ${c.signal==='BUY'?'PAPER BUY AT GRAD':'NO ENTRY'}${out} ${chk}</div></div>`;
  }).join('');
}
let orbitT = 0, orbitPts = null;
function orbit() {
  const c = $('c-orbit'); const dpr = window.devicePixelRatio||1, w = c.clientWidth, h = c.clientHeight || 560;
  if (c.width !== w*dpr) { c.width = w*dpr; c.height = h*dpr; }
  const x = c.getContext('2d'); x.setTransform(dpr,0,0,dpr,0,0); x.clearRect(0,0,w,h);
  const cx = w/2, cy = h/2+10, R = Math.min(w, h)*0.40;
  if (!orbitPts) orbitPts = Array.from({length: 900}, () => { const a = Math.random()*Math.PI*2, r = Math.sqrt(Math.random())*R; return [a, r, Math.random()]; });
  const g = x.createRadialGradient(cx, cy, R*0.1, cx, cy, R); g.addColorStop(0,'rgba(40,70,110,.25)'); g.addColorStop(1,'rgba(10,20,35,.05)');
  x.fillStyle = g; x.beginPath(); x.arc(cx,cy,R,0,7); x.fill();
  orbitPts.forEach(([a,r,z]) => { const aa = a + orbitT*0.0008*(0.5+z); x.fillStyle = `rgba(160,200,255,${0.15+z*0.35})`; x.fillRect(cx+Math.cos(aa)*r, cy+Math.sin(aa)*r*0.95, 1, 1); });
  // shell arcs
  x.lineWidth = 2; x.strokeStyle = C.c; x.beginPath(); x.arc(cx, cy, R, Math.PI*0.55, Math.PI*1.45); x.stroke();
  x.strokeStyle = 'rgba(69,224,208,.25)'; x.lineWidth = 1; x.beginPath(); x.arc(cx, cy, R, -Math.PI*0.45, Math.PI*0.45); x.stroke();
  // threads
  for (let i=0;i<14;i++){ const yy = cy - R*0.6 + i*(R*1.2/13); x.strokeStyle = 'rgba(220,230,255,.18)'; x.beginPath(); x.moveTo(cx-R*0.15, yy); x.bezierCurveTo(cx-R*0.05, yy-12+Math.sin(orbitT/60+i)*6, cx+R*0.05, yy+12, cx+R*0.25, yy); x.stroke(); }
  // coins
  const cs = coins().slice(0, 40); const thr = L ? L.threshold : B.threshold;
  cs.forEach((cn, i) => {
    const right = cn.score >= (L ? L.watch_threshold : thr*0.85);
    const ang = (right ? -Math.PI/2 : Math.PI/2) + ((i*0.618)%1) * Math.PI + orbitT*0.0006;
    const rr = R * (0.35 + Math.min(0.6, cn.score*1.3));
    const px = cx + Math.cos(ang)*rr*(right?1:-1)*Math.sign(Math.cos(ang)||1), py = cy + Math.sin(ang)*rr*0.9;
    const col = cn.signal === 'BUY' ? C.g : (right ? C.b : C.r);
    x.strokeStyle = col + '55'; x.beginPath(); x.moveTo(cx, cy); x.lineTo(px, py); x.stroke();
    x.shadowColor = col; x.shadowBlur = 10; x.fillStyle = col; x.beginPath(); x.arc(px, py, cn.signal==='BUY'?5:3.2, 0, 7); x.fill(); x.shadowBlur = 0;
    if (cn.signal === 'BUY' || i < 3) { x.fillStyle = '#e8eef7'; x.fillText('$' + (cn.sym||'').slice(0,8) + ' ' + (cn.score*100).toFixed(1), px+7, py-5); }
  });
  x.fillStyle = C.g; x.fillText('BUY HALF · SCORE ≥ ' + thr.toFixed(3), cx-60, cy+R+18);
  x.fillStyle = C.r; x.fillText('SKIP HALF · SCORE < LINE', cx+R*0.45, cy+R*0.95);
  orbitT++; requestAnimationFrame(orbit);
}
function quantPanel() {
  const D = B.deciles; const [x,w,h] = cv('c-dec'); grid(x,w,h);
  const mx = 0.4, bw = w/D.length/2;
  D.forEach((d,i) => { const bh = d.win_rate/mx*(h-14); x.fillStyle = d.win_rate > B.test_all.win_rate ? C.g2 : '#7a2433'; x.fillRect(i*bw, h-bh, bw-2, bh); });
  const cum = []; let s = 0; D.forEach(d => { s += d.expectancy; cum.push(s); });
  x.save(); x.translate(w/2+4, 0); const [lo,hi] = scale(cum); path(x, cum, w/2-6, h, lo, hi, C.a, 1.5, 'rgba(242,177,52,.12)'); x.restore();
  x.fillStyle = C.d; x.fillText('DECILE 1 → 10', 2, 10); x.fillText('EDGE CUM.', w/2+8, 10);
  $('q1').textContent = '+' + ((B.test_selected.win_rate - B.test_all.win_rate)*100).toFixed(1) + 'pt';
  $('q2').textContent = B.threshold.toFixed(3);
  $('q3').textContent = pct(B.test_selected.expectancy, 2);
  $('q4').textContent = usd(B.test_selected.expectancy * 100);
  $('qm-tag').textContent = 'TEST ' + B.test_period.join(' → ');
  // bars: recent picks pnl
  const R = (L && L.paper && L.paper.recent && L.paper.recent.length) ? L.paper.recent.slice(0,10).map(p=>({s:p.sym, v:p.ret})) : B.replay.slice(0,10).map(r=>({s:r.sym, v:r.net}));
  const [y,w2,h2] = cv('c-bars'); const rh = h2/Math.max(1,R.length); const m = Math.max(1, ...R.map(r=>Math.abs(r.v)));
  const mid = w2*0.42;
  R.forEach((r,i) => { const bl = Math.abs(r.v)/m*(w2*0.4); y.fillStyle = r.v>0 ? C.g : '#c23a52'; y.fillRect(r.v>0?mid:mid-bl, i*rh+3, bl, rh-6);
    y.fillStyle = C.d; y.fillText('$'+(r.s||'').slice(0,7), 2, i*rh+rh/2+3); y.fillStyle = r.v>0?C.g:C.r; y.fillText(pct(r.v,0), w2-36, i*rh+rh/2+3); });
  y.strokeStyle = C.d; y.setLineDash([2,3]); y.beginPath(); y.moveTo(mid,0); y.lineTo(mid,h2); y.stroke(); y.setLineDash([]);
  // monte carlo
  const [z,w3,h3] = cv('c-mc'); grid(z,w3,h3); const P = B.monte_carlo; const all = P.paths.flat(); const [l3,u3] = scale(all, 0.02);
  const cols = [C.b, C.p, C.c, '#6f7dff', '#4dd0ff'];
  P.paths.forEach((p,i) => path(z, p, w3, h3, l3, u3, cols[i%5] + '55', 0.8));
  P.pct.forEach((p,i) => path(z, p, w3, h3, l3, u3, i===2?'#fff6c8':'rgba(242,177,52,.6)', i===2?2:1));
  hline(z,w3,h3,l3,u3,0,C.d);
  z.fillStyle = C.a; z.fillText('E[PnL] 100 TRADES · ' + usd(P.pct[2].at(-1)*100) + ' AT $100 EACH', w3-210, 12);
  z.fillStyle = C.d; z.fillText(usd(u3*100), 2, 10); z.fillText(usd(l3*100), 2, h3-3);
  // model table
  const sel = B.test_selected, a = B.test_all;
  const rows = [['MODEL · ' + B.strategy, ''], ['ENTRY', 'AT GRADUATION'], ['EXIT', 'WITHIN 60 MIN'], ['COST', pc0(B.cost,0) + ' ROUND TRIP'],
    ['BUY LINE', B.threshold.toFixed(3)], ['PICKS', sel.n + ' / ' + a.n], ['WIN RATE', pc0(sel.win_rate) + ' vs ' + pc0(a.win_rate)],
    ['AVG WIN / LOSS', pct(sel.avg_win,0) + ' / ' + pct(sel.avg_loss,0)], ['EXPECTANCY', pct(sel.expectancy,2) + ' vs ' + pct(a.expectancy,0)],
    ['P(EDGE>0)', pc0(B.posterior.p_gt_0,0)], ['TRAIN', B.train_period.join('→')], ['TEST', B.test_period.join('→')]];
  $('mtab').innerHTML = rows.map(r => `<tr><td class="k">${r[0]}</td><td>${r[1]}</td></tr>`).join('');
}
function edgeSig() {
  // PCA
  const [x,w,h] = cv('c-pca'); const E = B.pca.explained; const bw = w*0.45/E.length;
  E.forEach((e,i) => { const bh = e/E[0]*(h*0.6); x.fillStyle = i? C.b : C.a; x.fillRect(4+i*bw, h*0.72-bh, bw-6, bh); x.fillStyle = C.t; x.fillText(Math.round(e*100)+'%', 4+i*bw, h*0.72-bh-3); });
  B.pca.loadings.forEach((l,i) => { const y = 14 + i*20; x.fillStyle = C.d; x.fillText(l.f.slice(0,13).toUpperCase(), w*0.5, y+8); const L2 = l.v/B.pca.loadings[0].v*(w*0.25); x.fillStyle = [C.b,C.p,C.c,C.a][i]; x.fillRect(w*0.5, y+11, L2, 5); x.fillStyle = C.t; x.fillText(l.v.toFixed(2), w-26, y+16); });
  const imp = B.importance.slice(0, 8).map(i=>i.drop); x.save(); x.translate(0, h*0.78); const [lo,hi] = scale(imp); path(x, imp, w, h*0.2, lo, hi, C.a, 1.2, 'rgba(242,177,52,.15)'); x.restore();
  $('pca-a').textContent = 'PC1 ' + Math.round(E[0]*100) + '%';
  // correlation heatmap
  const [y,w2,h2] = cv('c-corr'); const M = B.corr.m, n = M.length, cs = Math.min(h2-16, w2*0.55)/n;
  B.corr.cols.forEach((c,i) => { y.fillStyle = C.d; y.fillText(c, 2+ (i+0.5)*cs + 26 - 12, 9); y.fillText(c, 0, 16 + i*cs + cs/2 + 3); });
  M.forEach((r,i) => r.forEach((v,j) => { const a = Math.min(1, Math.abs(v)); y.fillStyle = i===j ? '#1a2433' : `rgba(242,177,52,${0.15+a*0.85})`; y.fillRect(36+j*cs, 14+i*cs, cs-2, cs-2); y.fillStyle = i===j?C.d:'#100a00'; y.fillText(i===j?'1':v.toFixed(2), 36+j*cs+cs/2-10, 14+i*cs+cs/2+3); }));
  const reg = B.rolling_all; const ox = 40 + n*cs; y.save(); y.translate(ox, 14); const [l2,u2] = scale(reg); path(y, reg, w2-ox-2, n*cs-4, l2, u2, C.g, 1); y.restore();
  // P&L filtered vs all
  const [z,w3,h3] = cv('c-pl'); grid(z,w3,h3); const sA = B.equity.selected, sB = B.equity.all; const [l3,u3] = scale(sA.concat(sB));
  path(z, sB, w3, h3, l3, u3, C.a, 1.3); path(z, sA, w3, h3, l3, u3, C.g, 1.6); hline(z,w3,h3,l3,u3,0,C.d);
  z.fillStyle = C.g; z.fillText('FILTERED ' + usd(sA.at(-1)*100), 4, 12); z.fillStyle = C.a; z.fillText('BUY ALL ' + usd(sB.at(-1)*100), 4, 24);
  $('pl-a').textContent = sA.length + ' TRADES · $100 EACH';
  // posterior
  const [q,w4,h4] = cv('c-post'); const P = B.posterior; const mx = Math.max(...P.counts); const bw4 = w4/P.counts.length;
  const zeroAt = P.edges.findIndex(e => e >= 0);
  q.beginPath(); P.counts.forEach((c,i) => { const px = i*bw4+bw4/2, py = h4-14-c/mx*(h4-30); i?q.lineTo(px,py):q.moveTo(px,py); }); q.lineTo(w4,h4-14); q.lineTo(0,h4-14); q.closePath(); q.fillStyle='rgba(54,227,154,.25)'; q.fill(); q.strokeStyle=C.g; q.stroke();
  if (zeroAt>0) { q.strokeStyle = C.r; q.setLineDash([3,3]); q.beginPath(); q.moveTo(zeroAt*bw4,0); q.lineTo(zeroAt*bw4,h4-14); q.stroke(); q.setLineDash([]); }
  q.fillStyle = C.d; q.fillText('MEAN PnL/TRADE ' + pct(P.edges[0],0) + ' … ' + pct(P.edges.at(-1),0), 2, h4-2);
  q.fillStyle = C.g; q.fillText('μ ' + pct(P.mean,1), w4/2-14, 12);
  $('post-a').textContent = 'P(μ>0) ' + pc0(P.p_gt_0,0);
}
function screener() {
  const cs = coins().slice(0, 60);
  $('scr-tag').textContent = MODE + (L && L.updated ? ' · UPDATED ' + new Date(L.updated*1000).toISOString().slice(11,16) + ' UTC' : '');
  const head = '<tr><th>COIN</th><th>GRADUATED</th><th>SCORE</th><th>SIGNAL</th><th>SINCE ENTRY</th><th>LIQ</th><th>PACE/H</th><th>SOCIALS</th><th>SAFETY CHECKS</th><th></th></tr>';
  $('scr').innerHTML = head + cs.map(c => {
    const t = c.mig_ts ? new Date(c.mig_ts*1000).toISOString().replace('T',' ').slice(5,16) : '—';
    const chk = (c.checks||[]).map(k => `<span class="chk ${k.ok===true?'y':k.ok===false?'n':'u'}" title="${k.name}${k.val!=null?': '+k.val:''}"></span>`).join('') || '<span class="k">n/a in replay</span>';
    const link = c.mint ? `<a href="https://dexscreener.com/solana/${c.mint}" target="_blank" rel="noopener">chart</a>` : '';
    return `<tr><td>$${c.sym} <span class="k">${(c.name||'').slice(0,18)}</span></td><td>${t}</td><td>${(c.score*100).toFixed(1)}</td><td class="${c.signal}">${c.signal}</td><td class="${(c.chg||0)>0?'gv':'rv'}">${c.chg==null?'—':pct(c.chg,0)}</td><td>${c.liq?'$'+Math.round(c.liq/1000)+'k':'—'}</td><td>${(c.feat||{}).grads_last_1h ?? '—'}</td><td>${(c.feat||{}).n_socials ?? '—'}/3</td><td>${chk}</td><td>${link}</td></tr>`;
  }).join('');
}
function clock() { $('clock').textContent = new Date().toISOString().slice(11,19) + ' UTC'; }

function renderAll() { header(); walletPanel(); edgePanel(); regimePanel(); solPanel(); shellPanel(); quantPanel(); edgeSig(); screener(); }
async function boot() {
  B = await getJSON('backtest.json');
  L = await getJSON('live.json');
  MODE = (L && L.coins && L.coins.length) ? 'LIVE PAPER' : 'BACKTEST REPLAY';
  if (!B) { document.body.insertAdjacentHTML('afterbegin', '<p style="padding:20px">Could not load data.</p>'); return; }
  renderAll(); orbit(); clock(); setInterval(clock, 1000);
  setInterval(async () => { const n = await getJSON('live.json'); if (n) { L = n; MODE = (L.coins && L.coins.length) ? 'LIVE PAPER' : MODE; renderAll(); } }, 120000);
  let rt; window.addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(renderAll, 200); });
}
boot();
