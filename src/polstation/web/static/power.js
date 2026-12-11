'use strict';
/* Power monitoring deliberately independent of camera preview refresh. */
const NS = 'http://www.w3.org/2000/svg';
const selectPower = id => document.getElementById(id);
const finitePower = value => typeof value === 'number' && Number.isFinite(value);
const powerValue = (v, digits, unit) => finitePower(v) ? `${v.toFixed(digits)} ${unit}` : '—';
const sourceState = s => s?.state === 'live' ? `Live · ${Math.round(s.age_seconds)}s old` : s?.state || 'unavailable';
function setPower(id, text) { selectPower(id).textContent = text; }

// Round axis spacing to readable engineering values rather than arbitrary decimals.
function nicePowerStep(raw) {
  const magnitude=Math.pow(10,Math.floor(Math.log10(Math.max(raw,1e-9))));
  const scaled=raw/magnitude;
  const factor=scaled<=1?1:scaled<=2?2:scaled<=2.5?2.5:scaled<=5?5:10;
  return factor*magnitude;
}
function axisNumber(value,step) {
  const decimals=step<0.01?3:step<0.1?2:step<1?1:0;
  const n=Math.abs(value)<step/1000?0:value;
  return n.toFixed(decimals);
}

function drawPowerGraph(id, rows, key, {positive=false}={}) {
  const svg=selectPower(id);
  svg.replaceChildren();
  const top=10,bottom=112,left=67,right=590;
  const end=Date.now(),start=end-86400000;
  const pts=rows.filter(r=>r.state==='live' && finitePower(r[key]))
    .map(r=>({t:Date.parse(r.time),v:r[key]}))
    .filter(p=>Number.isFinite(p.t)&&p.t>=start&&p.t<=end)
    .sort((a,b)=>a.t-b.t);
  const values=pts.map(p=>p.v);
  if(positive) values.push(0);
  const min=values.length?Math.min(...values):0;
  const max=values.length?Math.max(...values):1;
  // An expanded range makes a nearly flat SOC or voltage trace readable.
  const minimumSpan=key==='soc'?1:key==='voltage'?0.1:1;
  const span=Math.max(max-min,minimumSpan);
  let low=min-span*0.12, high=max+span*0.12;
  if(positive) low=Math.min(low,0);
  // Use sensible interval spacing and keep the whole measured range visible.
  const step=nicePowerStep((high-low)/4);
  const lo=Math.floor(low/step)*step;
  const hi=Math.ceil(high/step)*step;
  const X=t=>left+(t-start)/(end-start)*(right-left);
  const Y=v=>bottom-(v-lo)/(hi-lo)*(bottom-top);
  const elem=(name,attrs,label)=>{
    const n=document.createElementNS(NS,name);
    for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));
    if(label!=null)n.textContent=label;
    svg.append(n);
    return n;
  };
  const unit=key==='soc'?'%':key==='voltage'?'V':'W';
  // Label every horizontal gridline, with values aligned against the plot.
  const ticks=Math.round((hi-lo)/step);
  for(let i=0;i<=ticks;i++) {
    const value=lo+step*i, y=Y(value);
    elem('line',{x1:left,x2:right,y1:y,y2:y,stroke:'#496064',
                 'stroke-width':.65,'stroke-dasharray':'3 5'});
    elem('text',{x:left-7,y:y+3.5,'text-anchor':'end',fill:'#a2b3ba',
                 'font-size':11},axisNumber(value,step));
  }
  elem('line',{x1:left,x2:left,y1:top,y2:bottom,stroke:'#758b90','stroke-width':.8});
  elem('text',{x:5,y:10,fill:'#a2b3ba','font-size':10},unit);
  for(const [i,label] of ['−24h','−18h','−12h','−6h','Now'].entries())
    elem('text',{x:left+i*(right-left)/4,y:127,
                 'text-anchor':i===0?'start':i===4?'end':'middle',
                 fill:'#a2b3ba','font-size':10},label);
  if(lo<0&&hi>0)
    elem('line',{x1:left,x2:right,y1:Y(0),y2:Y(0),
                 stroke:'#9aadb2','stroke-width':1.1});

  // Break traces across missing samples, failures and gaps >150 seconds.
  let segment=[],previous=null;
  function flush(){
    if(segment.length>1)
      elem('polyline',{points:segment.map(p=>`${X(p.t).toFixed(1)},${Y(p.v).toFixed(1)}`).join(' '),
           fill:'none',stroke:key==='soc'?'#9bd4bf':'#79bbd8',
           'stroke-width':2.5,'stroke-linecap':'round','stroke-linejoin':'round'});
    else if(segment.length===1)
      elem('circle',{cx:X(segment[0].t),cy:Y(segment[0].v),r:2.3,fill:'#9bd4bf'});
    segment=[];
  }
  for(const row of rows){
    const t=Date.parse(row.time),v=row[key];
    if(!Number.isFinite(t)||t<start||t>end)continue;
    if(row.state!=='live'||!finitePower(v)){flush();previous=null;continue;}
    if(previous!==null&&t-previous>150000)flush();
    segment.push({t,v});previous=t;
  }
  flush();
  if(!pts.length)
    elem('text',{x:310,y:70,'text-anchor':'middle',fill:'#a2b3ba',
                 'font-size':14},'No recorded samples');
  else {
    const latest=pts[pts.length-1];
    elem('circle',{cx:X(latest.t),cy:Y(latest.v),r:3,fill:'#edf3f4'});
  }
}

async function refreshPower() {
  try {
    const [current, hist]=await Promise.all([
      fetch('/api/power',{cache:'no-store'}),fetch('/api/power/history',{cache:'no-store'})
    ]);
    if(!current.ok || !hist.ok) throw new Error('API unavailable');
    const data=await current.json(), history=await hist.json();
    const s=data.summary || {}, sources=data.sources || {};
    setPower('power-soc',powerValue(s.soc_percent,1,'%'));
    setPower('power-fogstar-soc',powerValue(s.fogstar_soc_percent,0,'%'));
    setPower('power-current',powerValue(s.current_a,3,'A'));
    setPower('power-voltage',powerValue(s.voltage_v,2,'V'));
    setPower('power-net',powerValue(s.net_battery_power_w,1,'W'));
    setPower('power-solar',powerValue(s.solar_power_w,1,'W'));
    setPower('power-runtime',finitePower(s.remaining_mins_estimate) ? `${(s.remaining_mins_estimate/60).toFixed(1)} hours` : '—');
    setPower('power-charge-stage',s.charging_state || '—');
    setPower('power-charge-current',powerValue(s.charging_current_a,2,'A'));
    setPower('power-battery-temp',powerValue(s.fogstar_temperature_c,1,'°C'));
    setPower('power-bp-output',s.batteryprotect_output_state || '—');
    setPower('power-bp-voltage',`${powerValue(s.batteryprotect_input_voltage_v,2,'V')} / ${powerValue(s.batteryprotect_output_voltage_v,2,'V')}`);
    setPower('power-bp-alarm',[s.batteryprotect_alarm,s.batteryprotect_warning].filter(x=>x && x!=='NO_ALARM').join(' · ') || (s.batteryprotect_alarm==='NO_ALARM' && s.batteryprotect_warning==='NO_ALARM' ? 'None' : '—'));
    setPower('power-batteryprotect',`BatteryProtect · ${sourceState(sources.batteryprotect)} · ${s.batteryprotect_device_state || '—'} · ${s.batteryprotect_off_reason || '—'}`);
    setPower('power-fogstar',`Fogstar BMS · ${sourceState(sources.fogstar)} · SOC ${powerValue(s.fogstar_soc_percent,0,'%')}`);
    setPower('power-mppt',`SmartSolar · ${sourceState(sources.smartsolar)} · today ${powerValue(s.yield_today_kwh,2,'kWh')}`);
    setPower('power-last-sample',`SmartShunt · ${sourceState(sources.smartshunt)}`);
    const monitor=data.low_voltage_monitor || {};
    const enabled=monitor.armed===true ? 'ARMED' : monitor.armed===false ? 'DRY RUN' : 'NOT RUNNING';
    setPower('power-shutdown-status',`Low-voltage monitor · ${enabled} · ${monitor.state || 'unavailable'} · threshold ${powerValue(monitor.shutdown_threshold_v,2,'V')}`);
    const count=Object.values(sources).filter(x=>x.state==='live').length;
    setPower('power-health',`${count}/4 sources live · read-only`);
    selectPower('power-monitor').dataset.state=count===4?'live':'degraded';
    const rows=history.series?.smartshunt || [];
    drawPowerGraph('power-soc-graph',rows,'soc');
    drawPowerGraph('power-flow-graph',rows,'power_w',{positive:true});
    drawPowerGraph('power-voltage-graph',rows,'voltage');
    drawPowerGraph('power-solar-graph',history.series?.smartsolar || [],'solar_power_w',{positive:true});
  } catch(e) {
    setPower('power-health','Power telemetry unavailable');
    for(const id of ['power-fogstar-soc','power-current','power-bp-output','power-bp-voltage','power-bp-alarm','power-soc','power-voltage','power-net','power-solar','power-runtime','power-charge-stage','power-charge-current','power-battery-temp'])setPower(id,'—');
    setPower('power-batteryprotect','BatteryProtect · unavailable');
    setPower('power-shutdown-status','Low-voltage monitor unavailable');
    selectPower('power-monitor').dataset.state='unavailable';
  }
}
refreshPower();
setInterval(refreshPower,30000);
