import './style.css'
import './database.css'
import {Stage} from './stage.js'
import {loadModel,fetchData,readClip} from './model.js'
import {assetURL,hosted} from './source.js'
import {Database} from './database.js'
import {Archive} from './archive.js'
import {exportModel} from './export.js'
import {converter} from './converter.js'
import {browse} from './files.js'
import './hades.css'
import {connect} from './settings.js'
import {$,$$,icon,esc,labels,option,outfits,outfitName,identity,partName,num,imageView,modal,notify,download} from './ui.js'
import {initTheme} from './theme.js'
import './theme.css'

initTheme()

$$('[data-i]').forEach(n=>n.outerHTML=icon(n.dataset.i))
let stage,db,current,variant,request,animation,profileView=false
const links=new Map()
const page=$('main'), dossier=$('#dossier')
const keyOf=(g,v)=>identity(g)+'/'+v.key
const routeTo=(g,v,profile)=>'#'+(profile&&g.kind==='hero'?'profile':'view')+'/'+keyOf(g,v)
const loading=(msg='')=>{
  $('#loader').hidden=!msg
  $('#loader span').textContent=msg
  $('#renderExport').disabled=$('#export').disabled=$('#photo').disabled=!!msg||!stage?.model
}
const closePanels=()=>{
  page.removeAttribute('data-panel')
  $('#filterLibrary').setAttribute('aria-expanded','false')
}
const menu=$('#menu')
function toggleMenu(open){
  menu.setAttribute('aria-expanded',String(open))
  menu.innerHTML=icon(open?'X':'Menu')
  if(open)closePanels()
}
menu.onclick=()=>toggleMenu(menu.getAttribute('aria-expanded')!=='true')
document.addEventListener('click',e=>{
  if(menu.getAttribute('aria-expanded')==='true'&&!e.composedPath().includes(menu))toggleMenu(false)
  if(page.dataset.panel==='library'&&!e.target.closest('#library,#showLibrary'))closePanels()
})
const on=(id,value)=>$(id).classList.toggle('on',value)
const showModalFile=key=>browse(raw,key).catch(e=>notify(e.message))
function nav(view) {
  $$('nav button').forEach(b=>b.classList.toggle('selected',view===(b.dataset.nav||b.id)))
}
function open(g,key) {
  const v=g.variants.find(x=>x.key===key)||g.variants[0]
  location.hash=routeTo(g,v,profileView||!$('#catalog').hidden)
  closePanels()
}
function raw(ref){
  location.hash='#raw/'+ref
}
async function route(){
  if(!location.hash)history.replaceState(null,'','#catalog/hero')
  const [mode,kind,code,key]=location.hash.slice(1).split('/')
  if(mode!=='archive')db.archive.stopInline?.()
  closePanels()
  if($('#modal').open)$('#modal').close()
  if(mode==='archive'||mode==='catalog'&&Object.hasOwn(labels,kind)){
    request?.abort();animation?.abort()
    loading()
    page.hidden=true;$('#catalog').hidden=false
    $('.divider').hidden=$('#renderExport').hidden=$('#photo').hidden=$('#export').hidden=true
    if(mode==='archive'){
      const section=kind?.split('?')[0]
      nav(['sigils','functors'].includes(section)?'referenceNav':['chapters','scripts','stories'].includes(section)?'storyNav':['events','event'].includes(section)?'eventsNav':'archiveNav')
      return db.archive.show(location.hash.slice(9))
    }
    nav(kind)
    db.catalogPage(kind)
    document.title=labels[kind]+' · Hades'
    return
  }
  let g=db.groups.find(x=>x.kind===kind&&x.code===code)||db.groups.find(x=>x.kind==='hero'&&x.code==='1084')||db.groups[0]
  if(mode==='raw'&&/^[a-f0-9]{32}$/.test(kind)&&/^-?\d+$/.test(code)){
    g={kind:'raw',name:'Mesh '+code,code,profile:{},variants:[{key:kind+'/'+code,mode:'Mesh',path:kind+'.ys',outfit:''}]}
  }
  if(!g)throw Error('No models found. Check your cache path.')
  const v=g.variants.find(v=>v.key===key)||g.variants[0]
  profileView=mode==='profile'&&g.kind==='hero'
  if(current!==g)dossier.dataset.section=0
  nav(profileView?'hero':'viewer')
  page.hidden=false;$('#catalog').hidden=true
  $('.divider').hidden=$('#renderExport').hidden=$('#photo').hidden=$('#export').hidden=false
  page.classList.toggle('profile',profileView)
  dossier.hidden=!profileView
  $('#inspector').hidden=profileView
  const still=profileView&&g.hasRig===false
  page.classList.toggle('still',still)
  $('#stillProfile').hidden=!still
  if(!still&&!stage)stage=new Stage($('#canvas'),syncPlayer)
  if(g.kind!=='raw'&&$('#category').value!==g.kind){$('#category').value=g.kind;$('#query').value=''}
  db.sidebar(g)
  $('#list .active')?.scrollIntoView({block:'center'})
  const same=stage?.model?.key===v.key&&current===g
  request?.abort()
  request=new AbortController()
  const {signal}=request
  const viewToggled=stage?.model&&same
  notify('')
  if(still){
    animation?.abort()
    if(stage)stage.playing=false
    current=null
    page.classList.remove('focus')
    $('#stillProfile').innerHTML=`${g.portrait?`<img src="${esc(assetURL('/api/picture/'+g.portrait))}" alt="${esc(g.name)}">`:icon('UserRound',48)}
      <p>Model bundle missing from ${esc(db.catalog.source)} · ${esc(g.code)}. This profile uses the available game artwork.</p>`
    $('.divider').hidden=$('#renderExport').hidden=$('#photo').hidden=$('#export').hidden=true
  }else if(!same){
    animation?.abort()
    stage.playing=false
    loading('Building model…')
    stage.scene.visible=false;stage.dirty=true
    $('#title').innerHTML='';$('#parts').innerHTML='';$('#stats').innerHTML='';$('#morphs').innerHTML=''
    dossier.innerHTML=''
    current=null
    try{
      const model=await loadModel(v.key,{signal,progress:(a,b)=>{if(!signal.aborted)loading('Textures · '+a+' / '+b)}})
      if(signal.aborted){model.dispose();return}
      stage.setModel(model)
      stage.scene.visible=true
      current=g;variant=v
      initPlayer(model)
      if(model.data.clips.length&&/stand|idle|wait|relax|normal/i.test(model.data.clips[0].name))await pickClip(0)
      if(signal.aborted)return
      stage.frame()
      loading()
      if(model.data.warnings.length)notify('Missing assets · '+model.data.warnings.length)
    } catch(e) {
      if(signal.aborted)return
      loading()
      $('#renderExport').disabled=$('#photo').disabled=$('#export').disabled=true
      notify(e.message,true)
      $('#title').innerHTML=`<h2>${esc(g.name)}</h2><button class="soft" id="retry">Retry</button>`
      $('#retry').onclick=route
      return
    }
  }
  loading()
  document.title=g.name+' · Hades'
  $('#title').innerHTML=`<div class="overline"><span></span>${esc(labels[g.kind]||'Mesh')} &nbsp; / &nbsp; ${esc(g.code)}</div><h1>${esc(g.name.split(' · ')[0])}</h1>
    <div class="row"><span>${esc(g.name.split(' · ')[1]||v.mode)}</span>${g.kind==='hero'&&!profileView?`<a href="${routeTo(g,v,true)}" class="inline">${icon('BookOpen',14)} Profile</a>`:''}</div>`
  if(g.owner)$('#title .row').insertAdjacentHTML('beforeend',`<a href="#profile/hero/${g.owner}" class="inline">${icon('BookOpen',14)} Character</a>`)
  if(g.nameNote)$('#title').insertAdjacentHTML('beforeend',`<small>${esc(g.nameNote)}</small>`)
  if(viewToggled)requestAnimationFrame(()=>stage.frame(stage.view))
  if(profileView){
    dossier.innerHTML='<p>Loading profile…</p>'
    try{
      if(!links.has(g.code))links.set(g.code,await fetchData('/api/hero/'+g.code,signal))
    }catch(e){if(signal.aborted)return;notify('Could not open related data. '+e.message)}
    if(signal.aborted)return
    db.showProfile(g,v,links.get(g.code)||{icons:[],related:[]},still?null:stage.model,pickClip,showModalFile,t=>{
      stage.playing=false;stage.seek(t);syncPlayer()
    })
    if(still){
      $('#toStudio').textContent='Browse character artwork'
      $('#toStudio').onclick=()=>location.hash='#archive/art?q='+g.code
    }else $('#toStudio').onclick=()=>location.hash=routeTo(g,v,false)
  }else renderInspector()
  if(stage)stage.dirty=true
}

function initPlayer(model){
  const opts=model.data.clips
  $('#clip').innerHTML=option(-1,opts.length?'Rest pose':'No animation')+opts.map((a,i)=>{
    const duplicate=opts.filter(x=>x.name===a.name).length>1
    return option(i,a.name+(duplicate?' · '+(a.path.split('/').at(-2)||i+1):''))
  }).join('')
  for(const id of ['#prev','#next','#clip','#rate','#lock','#loop'])$(id).disabled=!opts.length
  syncPlayer()
}
function syncPlayer(){
  if(!stage)return
  const t=stage.action?.time||0, d=stage.duration||0
  $('#seek').disabled=$('#play').disabled=!d
  $('#now').textContent=t.toFixed(2)
  $('#end').textContent=d.toFixed(2)
  $('#seek').value=d?t/d:0
  $('#seek').style.setProperty('--pos',(d?t/d*100:0)+'%')
  const name=stage.playing?'Pause':'Play'
  if($('#play').dataset.icon!==name){
    $('#play').dataset.icon=name;$('#play').innerHTML=icon(name)
  }
}
async function pickClip(i){
  animation?.abort()
  animation=new AbortController()
  const {signal}=animation
  const m=stage.model,c=m.data.clips[i]
  $('#clip').value=i
  stage.clearClip()
  syncPlayer()
  $$('[data-anim]').forEach(b=>b.classList.toggle('on',Number(b.dataset.anim)===i))
  if(!c){stage.frame();return}
  try{
    const raw=await readClip(m,c,stage.lock,signal)
    if(!signal.aborted&&m===stage.model){
      stage.animate(raw,c.name)
      stage.frame(stage.view||'front')
    }
  }catch(e){
    if(signal.aborted)return
    notify(e.message)
    $('#clip').value=-1
  }
  syncPlayer()
}
function nextClip(dir) {
  const n=stage.model?.data.clips.length
  if(n)pickClip((Number($('#clip').value)+dir+n)%n)
}
function play(){
  if(!stage.action)return
  if(stage.action.paused||stage.action.time>=stage.duration-.00001)stage.seek(0)
  stage.playing=!stage.playing
  syncPlayer()
}
$('#play').onclick=play
$('#seek').oninput=e=>{stage.playing=false;stage.seek(Number(e.target.value)*stage.duration);syncPlayer()}
$('#rate').onchange=e=>stage.speed=Number(e.target.value)
$('#clip').onchange=e=>pickClip(Number(e.target.value))
$('#prev').onclick=()=>nextClip(-1)
$('#next').onclick=()=>nextClip(1)
$('#loop').onclick=()=>{stage.setLoop(!stage.loop);on('#loop',stage.loop)}
$('#lock').onclick=()=>{stage.lock=!stage.lock;on('#lock',stage.lock);pickClip(Number($('#clip').value))}

function renderInspector(){
  const m=stage.model,{parts,materials,warnings}=m.data
  const v=variant,g=current
  const volumes=outfits(g)
  const variants=g.variants.filter(w=>w.outfit===v.outfit)
  const select=(title,id,items)=>`<label class="field"><small>${title}</small><div class="picker"><select id="${id}" aria-label="${title}" ${items.length<=1?'disabled':''}>${items.join('')}</select>${icon('ChevronDown',16)}</div></label>`
  $('#parts').innerHTML=`${g.kind==='hero'||volumes.length>1?select('Outfit','outfit',volumes.map(x=>option(x,outfitName(x,g),v.outfit===x))):''}
  ${select('Model variant','variant',variants.map(x=>option(x.key,x.mode,v===x)))}
  <hr><div class="row"><h3>Model parts</h3><span class="badge">${parts.length}</span><div class="spacer"></div><button id="all" class="inline">Show all</button></div>
  <div id="layers">${parts.map((p,i)=>`<button data-part="${i}" title="${esc(p.name)}"><span>${icon('Layers',15)} ${esc(partName(p.name))}</span>${icon('Eye',16)}</button>`).join('')}</div>
  ${materials.length?`<hr><details open><summary>Materials · ${materials.length}</summary><div id="mats">${materials.map((mat,i)=>`<button data-mat="${i}" title="${esc(mat.name)}">${mat.texture?`<img loading="lazy" src="${esc(assetURL('/api/texture/'+mat.texture+'?preview=1'))}" alt="">`:icon('Box',20)}<span>${esc(mat.name)}</span>${icon('ChevronRight',14)}</button>`).join('')}</div></details>`:''}
  ${warnings.length?`<details><summary>Missing resources · ${warnings.length}</summary><p>${warnings.map(esc).join('<br>')}</p></details>`:''}
  <p class="path">${esc(v.path)}</p>`
  if(m.data.meshList){
    const picker=select('Bundle mesh','rawMesh',m.data.meshList.map(x=>option(x.id,x.name,m.data.meshId===x.id)))
    $('#parts').insertAdjacentHTML('afterbegin',picker+'<p>Static geometry without particle systems or game materials.</p>')
    $('#rawMesh').onchange=e=>raw(v.key.split('/')[0]+'/'+e.target.value)
  }
  const allMaps=new Map()
  for(const mat of materials)for(const map of mat.maps)if(!allMaps.has(map.texture))allMaps.set(map.texture,mat.name+' '+map.slot)
  if(allMaps.size){
    $('#mats').insertAdjacentHTML('beforebegin',`<button id="saveMaps" class="soft wide">${icon('Download',16)}Texture maps · ZIP (${allMaps.size})</button>`)
    $('#saveMaps').onclick=e=>db.exportMaps(e.currentTarget,allMaps,g.code+v.outfit)
  }
  if($('#outfit'))$('#outfit').onchange=e=>{
    const candidates=g.variants.filter(x=>x.outfit===e.target.value)
    open(g,(candidates.find(x=>x.mode===v.mode)||candidates[0]).key)
  }
  $('#variant').onchange=e=>open(g,e.target.value)
  function visible(){
    $$('[data-part]').forEach((b,i)=>{
      const show=m.meshes[i].visible
      b.classList.toggle('off',!show)
      b.setAttribute('aria-pressed',String(show))
      b.lastElementChild.outerHTML=icon(show?'Eye':'EyeOff',16)
    })
    let tris=0,verts=0
    parts.forEach((p,i)=>{if(m.meshes[i].visible){verts+=p.vertices;tris+=p.attrs.index[1]/3}})
    $('#stats').innerHTML=`<span>${icon('Move3d',15)} ${num(verts)} vertices</span><span>${icon('Triangle',14)} ${num(tris)} tris.</span>`
    stage.dirty=true
  }
  visible()
  $$('[data-part]').forEach((b,i)=>b.onclick=()=>{m.meshes[i].visible=!m.meshes[i].visible;visible()})
  $('#all').onclick=()=>{m.meshes.forEach(x=>x.visible=true);visible()}
  $$('[data-mat]').forEach((b,i)=>b.onclick=()=>materialDialog(materials[i]))
  const shapes=parts.map((p,i)=>p.shapes.length?`<details open><summary>${esc(partName(p.name))} · ${p.shapes.length}</summary>${p.shapes.map((s,j)=>`<label class="range">${esc(s.name)}<output>${Math.round(m.meshes[i].morphTargetInfluences[j]*100)}%</output><input data-shape="${i},${j}" type="range" min="0" max="100" value="${Math.round(m.meshes[i].morphTargetInfluences[j]*100)}"></label>`).join('')}</details>`:'').join('')
  $('#morphs').innerHTML=shapes?'<p>Editing expressions pauses playback.</p><button class="wide soft" id="resetFace">Reset expression</button>'+shapes:'<p>This model has no morph targets.</p>'
  $$('[data-shape]').forEach(s=>s.oninput=()=>{
    const [i,j]=s.dataset.shape.split(',')
    stage.playing=false
    m.meshes[i].morphTargetInfluences[j]=Number(s.value)/100
    s.previousElementSibling.textContent=s.value+'%'
    stage.dirty=true
  })
  if($('#resetFace'))$('#resetFace').onclick=()=>{
    $$('[data-shape]').forEach(s=>{
      const [i,j]=s.dataset.shape.split(',')
      s.value=parts[i].shapes[j].weight*100
      s.oninput()
    })
  }
}
function materialDialog(mat){
  modal(mat.name,`<p>Color ${esc(mat.color)} · ${mat.transparent?'Translucent':'Opaque'}</p><div class="textures">${mat.maps.map(o=>`<button title="${esc(o.slot)}" data-map="${o.texture}"><img loading="lazy" src="${esc(assetURL('/api/texture/'+o.texture+'?preview=1'))}" alt=""><small>${esc(o.slot)}</small></button>`).join('')||'No texture maps'}</div>`)
  if(mat.maps.length){
    $('#body').insertAdjacentHTML('beforeend',`<button id="saveMaterial" class="accent">${icon('Download',16)}Download material maps · ZIP</button>`)
    $('#saveMaterial').onclick=e=>db.exportMaps(e.currentTarget,new Map(mat.maps.map(m=>[m.texture,mat.name+' '+m.slot])),mat.name)
  }
  $$('[data-map]').forEach(b=>b.onclick=()=>imageView('/api/texture/'+b.dataset.map,mat.name+' '+b.title,()=>materialDialog(mat)))
}

$$('[data-tab]').forEach(b=>b.onclick=()=>{
  $$('[data-tab]').forEach(x=>x.classList.toggle('selected',x===b))
  $$('#sections>section').forEach(x=>x.hidden=x.id!==b.dataset.tab)
  $('#sections').scrollTop=0
})
const views={front:'Front',angle:'¾',left:'Left',back:'Back',right:'Right',face:'Face'}
$('#views').innerHTML=Object.entries(views).map(([v,n])=>`<button data-view="${v}">${n}</button>`).join('')
$$('[data-view]').forEach(b=>b.onclick=()=>stage.frame(b.dataset.view))
$('#resetCam').onclick=$('#fit').onclick=()=>stage.frame()
$('#turn').onclick=()=>on('#turn',stage.controls.autoRotate=!stage.controls.autoRotate)
$('#bones').onclick=()=>{on('#bones',stage.showBones=!stage.showBones);stage.applySettings()}
$('#wire').onclick=()=>{on('#wire',stage.wire=!stage.wire);stage.applySettings()}
$('#grid').onclick=()=>{on('#grid',stage.pad.visible=!stage.pad.visible);stage.dirty=true}
$('#focus').onclick=()=>{
  const mode=page.classList.toggle('focus')
  $('#focus').innerHTML=icon(mode?'Minimize':'Maximize')
}
const backgrounds=[['Daylight','#eef4f7','#9aaec3'],['Midnight','#1d2332','#060a12'],['Light','#f1f3f5','#bbc4cc'],['Blue','#456996','#162440'],['Sage','#48665c','#132423'],['Pink','#94657b','#392a42'],['Hades','#555d88','#131322']]
$('#swatches').innerHTML=backgrounds.map(([n,c,e],i)=>`<button title="${n}" style="background:linear-gradient(145deg,${c},${e})" data-bg="${i}"></button>`).join('')
$$('[data-bg]').forEach((b,i)=>b.onclick=()=>{
  $$('[data-bg]').forEach(x=>x.classList.toggle('chosen',b===x))
  $('#stage').style.setProperty('--center',backgrounds[i][1]);$('#stage').style.setProperty('--edge',backgrounds[i][2])
  $('#stage').classList.toggle('light',i===0||i===2)
  $('#stage').classList.toggle('daylight',i===0)
})
$('[data-bg]').click()
$$('[data-light]').forEach(b=>b.onclick=()=>{
  stage.shading=b.dataset.light
  $$('[data-light]').forEach(x=>x.classList.toggle('on',b===x))
  stage.applySettings()
})
for(const id of ['angle','exposure','fov']){
  const input=$('#'+id)
  input.oninput=()=>{
    const n=Number(input.value)
    input.previousElementSibling.textContent=n+(id==='exposure'?'%':'°')
    if(id==='angle')stage.angle=n
    if(id==='exposure')stage.intensity=n/100
    if(id==='fov'){stage.camera.fov=n;stage.camera.updateProjectionMatrix()}
    stage.applySettings()
  }
}
$('#restore').onclick=()=>{
  for(const id of ['angle','exposure','fov']){
    const el=$('#'+id);el.value=el.defaultValue;el.oninput()
  }
  for(const id of ['turn','bones','wire'])if($('#'+id).classList.contains('on'))$('#'+id).click()
  if(!stage.pad.visible)$('#grid').click()
  $('[data-bg]').click();$('[data-light]').click()
  if(stage.model&&current){
    stage.model.meshes.forEach((m,i)=>m.visible=stage.model.data.parts[i].visible)
    $('#resetFace')?.click();renderInspector();stage.frame()
  }
}

$('#close').onclick=()=>$('#modal').close()
$('#modal').onclick=e=>{if(e.target===$('#modal')&&!$('#close').disabled)$('#modal').close()}
$('#modal').addEventListener('cancel',e=>{if($('#close').disabled)e.preventDefault()})
function showLibrary(){
  page.dataset.panel='library'
  $('#filterLibrary').setAttribute('aria-expanded','true')
  $('#query').focus()
  $('#list .active')?.scrollIntoView({block:'center'})
}
$('#showLibrary').onclick=showLibrary
$('#filterLibrary').onclick=showLibrary
$('#showSettings').onclick=()=>page.dataset.panel='settings'
$$('.closePanel,#shade').forEach(b=>b.onclick=closePanels)
$$('[data-nav]').forEach(b=>b.onclick=()=>location.hash='#catalog/'+b.dataset.nav)
$('#viewer').onclick=()=>location.hash=current&&current.kind!=='raw'?routeTo(current,variant,false):'#view'
$('#browse').onclick=()=>showModalFile()
$('#openConverter').onclick=()=>converter(db)
$('#archiveNav').onclick=()=>location.hash='#archive/gallery'
$('#storyNav').onclick=()=>location.hash='#archive/chapters'
$('#eventsNav').onclick=()=>location.hash='#archive/events'
$('#referenceNav').onclick=()=>location.hash='#archive/functors'
$('#global').onclick=()=>{
  if(location.hash.startsWith('#archive/all')&&$('#mediaQuery'))$('#mediaQuery').focus()
  else location.hash='#archive/all'
}
$('#help').onclick=()=>modal('Controls & sources',`<div class="help">
  <p>Hades by <a href="https://github.com/SfortzaPhantom" target="_blank" rel="noopener noreferrer">sfortzaphantom on GitHub</a></p>
  <h3>3D Viewer</h3>
  <p>Drag to orbit. Scroll to zoom, right-drag to pan. Use one or two fingers on a touch screen.</p>
  <p><kbd>Space</kbd> Play / pause &nbsp; <kbd>F</kbd> Fit &nbsp; <kbd>H</kbd> Panels &nbsp; <kbd>/</kbd> Search</p>
  <p><kbd>W</kbd> Wireframe &nbsp; <kbd>B</kbd> Skeleton &nbsp; <kbd>←</kbd> <kbd>→</kbd> Seek</p>
  <p>Lighting approximates the game. Physics and live effects are unavailable. GLB includes the visible parts and current clip.</p>
  <h3>Data sources</h3>
  ${db?`<p>${esc(db.catalog.source)} · ${esc(db.catalog.version)} · build ${db.catalog.build} · ${num(db.catalog.unity)} UnityFS. ${hosted?'Files load from the published collection.':'Change your installation in Settings. Use Refresh index after downloading game files.'}</p>
  <p>${esc(db.catalog.nameSource)}. Reference profiles fill gaps in the game data.</p>`:''}
  <p><a href="https://mimir.cat/" target="_blank" rel="noopener noreferrer">Mimir.cat</a> and
    <a href="https://aethergazer.nagami.moe/modifier" target="_blank" rel="noopener noreferrer">Skuld DB</a>
    provided character profiles, enemy names, functor and sigil references.</p>
  <p>Character names and IDs were cross-checked against
    <a href="https://wiki.biligame.com/dhmmr/index.php?title=筛选页面:修正者筛选&amp;oldid=22493" target="_blank" rel="noopener noreferrer">BWiki</a>,
    <a href="https://aethergazer.top/设定/角色id表" target="_blank" rel="noopener noreferrer">aethergazer.top</a> and
    <a href="https://www.pocketgamer.com/aether-gazer/tier-list/" target="_blank" rel="noopener noreferrer">Pocket Gamer</a>.</p>
  <h3>Design inspiration</h3>
  <p><a href="https://encore.moe/character?lang=en" target="_blank" rel="noopener noreferrer">Encore</a> inspired the character catalog and 3D viewer.
    <a href="https://wgaa-archive.com/en" target="_blank" rel="noopener noreferrer">WGAA Archive</a> inspired the media browser.</p>
  </div>`)
$('#renderExport').onclick=()=>exportModel(stage,current,variant,db.archive)
for(const [id,ext] of [['photo','png'],['export','glb']]){
  const button=$('#'+id)
  button.onclick=async()=>{
    if(!stage?.model||!current)return
    button.disabled=true
    const name=current.code+'-'+variant.mode
    try{
      const blob=await (id==='photo'?stage.png($('#transparent').checked):stage.glb())
      download(blob,name+'.'+ext)
    }catch(e){notify('Could not save · '+e.message)}
    finally{button.disabled=false}
  }
}
window.addEventListener('keydown',e=>{
  if(!db||$('#close').disabled)return
  if((e.ctrlKey||e.metaKey)&&e.code==='KeyK'){
    e.preventDefault();$('#modal').close();$('#global').click();return
  }
  if($('#modal').open)return
  if(e.key==='Escape'){
    if(menu.getAttribute('aria-expanded')==='true'){toggleMenu(false);menu.focus();return}
    if(page.dataset.panel){closePanels();return}
  }
  if(e.altKey||e.ctrlKey||e.metaKey||['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName))return
  if(e.code==='Slash'){
    e.preventDefault()
    if(page.hidden)($('#mediaQuery')||$('#dbQuery'))?.focus()
    else showLibrary()
    return
  }
  if(page.hidden||!stage||page.classList.contains('still'))return
  const binds={KeyF:'fit',KeyH:'focus',KeyB:'bones',KeyW:'wire',Space:'play'}
  if(binds[e.code]){e.preventDefault();$('#'+binds[e.code]).click()}
  if(e.key==='Escape'){closePanels();if(page.classList.contains('focus'))$('#focus').click()}
  if(e.code==='ArrowLeft'||e.code==='ArrowRight'){
    e.preventDefault();stage.playing=false;stage.seek((stage.action?.time||0)+(e.code==='ArrowLeft'?-.1:.1))
  }
})
async function run(){
  loading('Loading catalog…')
  if(!hosted&&!await connect()){loading();return}
  const data=await Promise.all(['/api/catalog','/api/profiles','/api/previews'].map(s=>fetchData(s)))
  db=new Database(...data,open)
  db.archive=new Archive(db)
  $('#version').textContent=data[0].source+'  '+data[0].version
  const handle=()=>route().catch(e=>{loading();notify(e.message,true);console.error(e)})
  window.addEventListener('hashchange',handle)
  await handle()
}
run().catch(e=>{
  loading()
  modal('Hades · Content unavailable','<p>'+esc(e.message)+'</p><button class="soft" id="retryIndex">Retry</button>')
  $('#retryIndex').onclick=()=>location.reload()
})
