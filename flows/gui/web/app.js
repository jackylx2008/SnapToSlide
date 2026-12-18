const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="session-token"]').content;
let current = {}, fingerprint = null, pollBusy = false, ready = false;
const controls = ['start', 'end', 'gap', 'capacity', 'cloud'];
const localValue = date => `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}T${String(date.getHours()).padStart(2,'0')}:${String(date.getMinutes()).padStart(2,'0')}`;
const today = new Date(); today.setHours(0,0,0,0);
const tomorrow = new Date(today); tomorrow.setDate(tomorrow.getDate()+1);
$('start').value = localValue(today); $('end').value = localValue(tomorrow);
const signature = () => JSON.stringify(controls.map(id => $(id).type === 'checkbox' ? $(id).checked : $(id).value));
function isoWithOffset(value) {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime()) || localValue(date) !== value) throw new Error('选择的本地时间无效，请检查夏令时或日期。');
  const offset = -date.getTimezoneOffset(), sign = offset >= 0 ? '+' : '-';
  return `${value}:00${sign}${String(Math.floor(Math.abs(offset)/60)).padStart(2,'0')}:${String(Math.abs(offset)%60).padStart(2,'0')}`;
}
async function api(path, data, binary=false) {
  const response = await fetch(path, {method: data === undefined ? 'GET' : 'POST', headers: {'X-Session-Token': token, 'Content-Type': 'application/json'}, body: data === undefined ? undefined : JSON.stringify(data)});
  if (!response.ok) {const error = await response.json(); throw new Error(error.error || '请求失败');}
  return binary ? response.blob() : response.json();
}
const formatDate = value => new Date(value).toLocaleString('zh-CN', {hour12:false});
function updateButtons() {
  const busy = current.status === 'running';
  $('scan').disabled = !ready || busy;
  $('authorize').disabled = !ready || busy;
  controls.forEach(id => $(id).disabled = busy);
  $('cancel').hidden = !busy;
  $('export').disabled = busy || !current.scan_id || !current.preview?.photo_count || signature() !== fingerprint;
}
function render(state) {
  current = state;
  $('status').textContent = state.status !== 'running' && state.preview && signature() !== fingerprint
    ? '设置已更改或页面已重新打开，请重新读取照片并预览分组。' : state.message;
  $('badge').textContent = ({idle:'等待开始', running:'处理中', complete:'已完成', error:'需要处理', cancelled:'已取消'})[state.status] || '';
  $('progress').hidden = state.status !== 'running';
  if (state.total > 0) { $('progress').max = state.total; $('progress').value = state.done; }
  else $('progress').removeAttribute('value');
  $('progress-label').textContent = state.status === 'running' && state.total > 0 ? `${state.done} / ${state.total}` : '';
  const preview = state.preview;
  $('preview').hidden = !preview; $('empty').hidden = !!preview;
  if (preview) {
    $('metrics').replaceChildren(...[[preview.photo_count,'张照片'],[preview.group_count,'个时间分组'],[preview.slide_count,'页预计幻灯片']].map(([n,label]) => {
      const item=document.createElement('div'); item.className='metric'; const b=document.createElement('b'), span=document.createElement('span'); b.textContent=n; span.textContent=label; item.append(b,span); return item;
    }));
    $('warnings').textContent = preview.warnings.join('；');
    // 分组列表最多展示 200 项，统计与导出始终包含全部照片。
    $('groups').replaceChildren(...preview.groups.slice(0,200).map(group => {
      const row=document.createElement('div'); row.className='group';
      const number=document.createElement('span'); number.className='group-number'; number.textContent=String(group.number).padStart(2,'0');
      const date=document.createElement('span'); date.className='group-date'; date.textContent=`${formatDate(group.start)} — ${formatDate(group.end)}`;
      const count=document.createElement('span'); count.className='group-count'; count.textContent=`${group.count} 张 / ${group.slides} 页`;
      row.append(number,date,count); return row;
    }));
    if(preview.groups.length>200) {const note=document.createElement('p');note.className='hint';note.textContent='预览显示前 200 组，PPT 包含全部分组。';$('groups').append(note);}
  }
  $('download').hidden = !state.result;
  if(state.result) {
    $('result-title').textContent=`PPT 已准备好 · ${state.result.slide_count} 页`;
    $('result-detail').textContent=`${state.result.filename}${state.result.failed_count ? ` · ${state.result.failed_count} 张照片无法读取，已保留占位。详情见处理报告。` : ' · 所有照片处理完成。'} 文件也已保存到本机输出目录。`;
  }
  updateButtons();
}
$('controls').addEventListener('submit', async event => {
  event.preventDefault();
  try {
    const start=isoWithOffset($('start').value), end=isoWithOffset($('end').value);
    if(new Date(start)>=new Date(end)) throw new Error('结束时间必须晚于开始时间。');
    const selected=signature();
    await api('/api/scan', {start, end, gap_seconds:Number($('gap').value), photos_per_slide:Number($('capacity').value), allow_icloud_download:$('cloud').checked});
    fingerprint=selected;
    await poll();
  } catch(error) { $('status').textContent=error.message; }
});
controls.forEach(id => $(id).addEventListener('input', () => {updateButtons(); if(current.preview && signature()!==fingerprint) $('status').textContent='设置已更改，请重新读取照片并预览分组。';}));
$('export').addEventListener('click', async () => {try {await api('/api/export', {scan_id:current.scan_id});await poll();} catch(error){$('status').textContent=error.message;}});
$('cancel').addEventListener('click', async () => {try {await api('/api/cancel', {});$('status').textContent='正在取消，请等待当前步骤收尾…';} catch(error){$('status').textContent=error.message;}});
$('authorize').addEventListener('click', async () => {try {await api('/api/photos/authorize', {});fingerprint=null;await poll();} catch(error){$('status').textContent=error.message;}});
$('photo-settings').addEventListener('click', async () => {try {await api('/api/photos/settings', {});$('status').textContent='已打开系统照片权限设置；允许 SnapToSlide Photos 后，回到此页面重新请求权限。';} catch(error){$('status').textContent=error.message;}});
async function download(kind) {
  const result=current.result; if(!result) return;
  const filename=kind==='ppt' ? result.filename : result.report;
  try {const blob=await api('/api/download',{filename},true);const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);} catch(error){$('status').textContent=error.message;}
}
$('ppt').onclick=()=>download('ppt'); $('report').onclick=()=>download('report');
async function poll() {
  if(pollBusy) return; pollBusy=true;
  try {const state=await api('/api/status');ready=true;render(state);} catch(error){$('status').textContent=`无法连接工作台：${error.message}。请检查启动窗口是否仍在运行。`;ready=false;updateButtons();} finally {pollBusy=false;}
}
async function init() {
  try {const {defaults}=await api('/api/settings');$('gap').value=defaults.gap_seconds;$('capacity').value=defaults.photos_per_slide;$('cloud').checked=defaults.allow_icloud_download;ready=true;await poll();} catch(error){$('status').textContent=error.message;}
  setInterval(poll,1000);
}
init();
