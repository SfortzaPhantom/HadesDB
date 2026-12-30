import {zipSync,strToU8} from 'three/addons/libs/fflate.module.js'
import {$,$$,icon,esc,modal,download,option} from './ui.js'
import {fetchData,readClip} from './model.js'
import {exportGLB} from './stage.js'
import {hosted,assetURL,readDownload} from './source.js'
import {browserMovie} from './browserMovie.js'
import {bvh,motionJSON} from './bvh.js'
import './export.css'

async function request(action,body,signal){
  const r=await fetch('/api/render/'+action,{method:'POST',headers:{'X-AG-Local':'1'},body,signal})
  if(!r.ok)throw Error((await r.json().catch(()=>({}))).error||'Could not encode the video.')
  return action.startsWith('finish')?r.blob():r.json()
}

export async function movie(size,fps,frames,source,progress,signal){
  if(hosted)return browserMovie(size,fps,frames,source,progress,signal)
  const {key}=await request('start',JSON.stringify({...size,fps,frames}),signal)
  try{
    let i=0
    while(i<frames){
      signal.throwIfAborted()
      const {blob,count}=await source(i)
      const next=await request(`frame?key=${key}&start=${i}&count=${count}`,blob,signal)
      i=next.index
      progress(`Rendering MP4 · ${i} / ${frames} frames`,i/frames)
    }
    return await request('finish?key='+key,null,signal)
  }catch(e){
    await request('cancel?key='+key).catch(()=>{})
    throw e
  }
}

const sizeOptions=`<label>Resolution<select id="resolution"><option value="1280x720">HD · 1280 × 720</option><option value="1920x1080">Full HD · 1920 × 1080</option><option value="1080x1920">Portrait · 1080 × 1920</option><option value="1080x1080">Square · 1080 × 1080</option><option value="3840x2160">4K · 3840 × 2160</option></select></label>`
const readSize=()=>{
  const [width,height]=$('#resolution').value.split('x').map(Number)
  return {width,height}
}
const buttons=`<div class="jobProgress" hidden><progress value="0" max="1"></progress><p role="status"></p></div>
  <div class="row dlgFoot"><small id="exportStatus" role="status"></small><div class="spacer"></div><button class="soft" id="cancelJob">Close</button><button class="accent" id="saveJob">${icon('Download',16)}Export</button></div>`
function form(title,content,make){
  modal(title,`<div id="exportForm"><fieldset>${content}</fieldset>${buttons}</div>`)
  const root=$('#exportForm'),dialog=$('#modal'),save=$('#saveJob'),cancel=$('#cancelJob'),status=$('#exportStatus')
  const text=root.querySelector('.jobProgress p'),bar=root.querySelector('progress')
  const progress=(label,n=0)=>{bar.value=n;text.textContent=label}
  let ctrl
  const stop=()=>ctrl?.abort()
  dialog.addEventListener('close',stop,{once:true})
  cancel.onclick=()=>ctrl?stop():dialog.close()
  save.onclick=async()=>{
    if(ctrl)return
    ctrl=new AbortController()
    save.disabled=root.querySelector('fieldset').disabled=true
    status.textContent=''
    bar.parentElement.hidden=false
    cancel.textContent='Cancel'
    progress('Preparing files…')
    try{
      const {file,name}=await make(progress,ctrl.signal)
      ctrl.signal.throwIfAborted()
      download(file,name)
      status.textContent='Saved '+name+' · '+(file.size/1048576).toFixed(1)+' MB'
    }catch(error){
      status.textContent=ctrl.signal.aborted?'Export canceled.':error.message
    }finally{
      bar.parentElement.hidden=true
      save.disabled=root.querySelector('fieldset').disabled=false
      cancel.textContent='Close'
      ctrl=null
    }
  }
}

export function slideshow(rows){
  const list=[...rows]
  form('Export slideshow',`<p>${list.length} images in selection order. Each image fits inside the frame on a dark background. Silent H.264 video.</p>
    <div class="settingsGrid">${sizeOptions}<label>Seconds per image<select id="hold">${[1,2,3,4,5,8].map(n=>option(n,n+' sec',n===3)).join('')}</select></label></div>`,async(progress,signal)=>{
    const size=readSize(),hold=Number($('#hold').value)*30
    const canvas=Object.assign(document.createElement('canvas'),size)
    const ctx=canvas.getContext('2d',{alpha:false})
    const file=await movie(size,30,hold*list.length,async i=>{
      const response=await fetch(assetURL('/api/picture/'+list[i/hold].key),{signal})
      if(!response.ok)throw Error('Image '+(i/hold+1)+' is unavailable.')
      const image=await createImageBitmap(await response.blob())
      const factor=Math.min(size.width/image.width,size.height/image.height)
      const w=image.width*factor,h=image.height*factor
      ctx.fillStyle='#10151d';ctx.fillRect(0,0,size.width,size.height)
      ctx.drawImage(image,(size.width-w)/2,(size.height-h)/2,w,h)
      image.close()
      return {blob:await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.98)),count:hold}
    },progress,signal)
    return {file,name:'Hades-slideshow.mp4'}
  })
}

const filePart=name=>String(name).replace(/[^a-zA-Z0-9._ -]+/g,'_').replace(/^(\.+)|[. ]+$/g,'').slice(0,95)||'asset'
export async function gameGLB(m,lock,scope,progress,signal){
  if(scope==='none')return exportGLB(m,[])
  const clips=[],names=new Set()
  for(const [i,entry] of m.data.clips.entries()){
    signal.throwIfAborted()
    progress(`Reading clip ${i+1} / ${m.data.clips.length} · ${entry.name}`,i/m.data.clips.length)
    const data=await readClip(m,entry,lock,signal)
    let name=entry.name
    if(names.has(name))name+='_'+(i+1)
    names.add(name)
    clips.push(m.clipFrom(data,name))
  }
  progress(`Writing ${clips.length} animations to GLB…`,.97)
  signal.throwIfAborted()
  return exportGLB(m,clips)
}

async function pack(stage,group,variant,base,glbFile,still,video,extras,progress,signal){
  const data=stage.model.data
  const files={},resources=new Map(),index={name:group.name,code:group.code,outfit:variant.outfit,variant:variant.mode,source:variant.path,
    parts:data.parts.map((p,i)=>({name:p.name,visible:stage.model.meshes[i].visible,materials:p.materials})),
    materials:data.materials.map(m=>({...m,maps:m.maps.map(t=>{
      if(!resources.has(t.texture))resources.set(t.texture,`textures/${resources.size+1}-${filePart(m.name+'-'+t.slot)}.png`)
      return {...t,file:resources.get(t.texture)}
    })})),profile:group.profile||{},warnings:data.warnings}
  const add=async(name,blob)=>{files[name]=new Uint8Array(await blob.arrayBuffer())}
  await add(base+'.glb',glbFile)
  await add(base+'.png',still)
  if(video)await add(base+'.mp4',video)
  const urls=[...resources].map(([key,path])=>[path,'texture/'+key])
  if(extras.icons&&group.kind==='hero'){
    const links=await fetchData('/api/hero/'+group.code,signal)
    index.icons=links.icons.map((icon,i)=>{
      const file=`icons/${i+1}-${filePart(icon.name)}.png`
      urls.push([file,'sprite/'+icon.id])
      return {...icon,file}
    })
  }
  if(extras.archive&&group.kind==='hero'){
    progress('Collecting character artwork and text…')
    await extras.archive.load()
    signal.throwIfAborted()
    const records=extras.archive.byHero.get(group.code)||[]
    const functor=records.find(r=>r.kind==='functors')
    if(functor){
      const {id,name,hero,zone,type,rarity,atk,keyAtk,effect,source}=functor
      index.functor={id,name,hero,zone,type,rarity,atk,keyAtk,effect,source}
    }
    const lines=records.filter(r=>r.kind==='text').flatMap(r=>r.lines)
    if(lines.length)files['text/battle-tips.json']=strToU8(JSON.stringify(lines,null,2))
    const scripts=records.filter(r=>r.kind==='scripts')
    for(const script of scripts){
      const dialogue=await fetchData('/api/script/'+script.id,signal)
      files['text/'+script.id+'-zh.json']=strToU8(JSON.stringify({title:script.snippet,dialogue},null,2))
    }
    index.art=[]
    for(const row of records){
      if(!['cg','sprite','expression','avatar','art','functorArt'].includes(row.kind))continue
      if(row.appearance&&row.appearance!==group.code+variant.outfit)continue
      const file=`art/${row.kind}/${index.art.length+1}-${filePart(row.id)}.png`
      index.art.push({file,title:row.title,source:row.path})
      urls.push([file,'image/'+row.key])
    }
  }
  for(const [i,[name,token]] of urls.entries()){
    signal.throwIfAborted()
    progress(`Saving assets · ${i+1} / ${urls.length}`,i/urls.length)
    await add(name,await readDownload(token,signal))
  }
  files['manifest.json']=strToU8(JSON.stringify(index,null,2))
  signal.throwIfAborted()
  progress('Packing ZIP…',1)
  return new Blob([zipSync(files,{level:0})],{type:'application/zip'})
}

export function exportModel(stage,group,v,archive){
  if(!stage?.model||!group)return
  const label=group.name,base=filePart(group.code+(v.outfit||'')+'-'+v.mode)
  const model=stage.model,clips=model.data.clips
  const current=stage.clip&&stage.duration>0
  const clip=stage.clip
  const formats=[['zip','Full ZIP'],['glb','GLB'],['mp4','MP4'],['png','PNG'],['jpeg','JPEG']]
  if(current&&clip.tracks.some(t=>/\.(position|quaternion|scale)$/.test(t.name)&&t.times.length>1)){
    formats.push(['bvh','BVH'])
  }
  if(clip)formats.push(['json','Motion JSON'])
  const size=stage.canvas
  const viewport=[size.width,size.height].map(n=>Math.max(2,Math.round(n/2)*2)).join('x')
  const content=`<p>${esc(label)} · ${esc(v.mode)} · ${esc(stage.clip?.name||'Rest pose')}</p>
    <div class="formats">${formats.map(([value,title])=>`<button data-format="${value}">${title}</button>`).join('')}</div>
    <p id="formatHint"></p>
    <div class="settingsGrid">
      <label id="animSetting">Animations in GLB<select id="clipScope">
        ${current?option('current','Selected clip'):''}${clips.length?option('all','All '+clips.length+' clips'):''}${option('none','No animation',!current)}
      </select></label>
      <label class="check" id="videoSetting"><input id="includeVideo" type="checkbox" checked>Include MP4</label>
      <label class="check" id="iconSetting"><input id="includeIcons" type="checkbox" checked>Include skill icons</label>
      <label class="check" id="artSetting"><input id="includeArt" type="checkbox" checked>Character art, functor & text</label>
      ${sizeOptions.replace('<select id="resolution">',`<select id="resolution">${option(viewport,'Viewport · '+viewport.replace('x',' × '))}`)}
      <label id="modeSetting">Motion<select id="motion">${current?option('clip','Full selected clip')+option('spinClip','Clip + 360° orbit'):''}${option('spin','360° orbit · current pose')}</select></label>
      <label id="fpsSetting">Frame rate<select id="fps">${[15,24,30,60].map(n=>option(n,n+' fps',n===30)).join('')}</select></label>
      <label id="secondsSetting">Orbit length<select id="seconds">${[2,4,6,8,12,20].map(n=>option(n,n+' sec',n===6)).join('')}</select></label>
      <label class="check" id="alphaSetting"><input id="alphaExport" type="checkbox" ${$('#transparent').checked?'checked':''}>Transparent PNG</label>
    </div><small id="clipInfo"></small>`
  let format='zip'
  form('Export model',content,async(progress,signal)=>{
    if(stage.model!==model)throw Error('The active model changed.')
    const {width,height}=readSize(),fps=Number($('#fps').value),motion=$('#motion').value,alpha=$('#alphaExport').checked
    if(format==='bvh'||format==='json'){
      const file=format==='bvh'?await bvh(model,clip,fps,progress,signal):motionJSON(model,clip)
      return {file,name:base+'-'+filePart(clip.name)+'.'+format}
    }
    const scope=$('#clipScope').value,needVideo=$('#includeVideo').checked
    const extra={icons:$('#includeIcons').checked,archive:$('#includeArt').checked?archive:null}
    const seconds=motion==='spin'?Number($('#seconds').value):stage.duration/stage.speed
    const frames=Math.max(1,Math.round(fps*seconds)),saved=stage.playing
    stage.playing=false
    const name=base+'.'+(format==='jpeg'?'jpg':format)
    try{
      const glbFile=['glb','zip'].includes(format)?await (scope==='current'?stage.glb():gameGLB(model,stage.lock,scope,progress,signal)):null
      if(format==='glb')return {file:glbFile,name}
      signal.throwIfAborted()
      let still,video
      await stage.capture(width,height,async render=>{
        if(format!=='mp4')still=await render(null,0,format==='jpeg'?'jpeg':'png',alpha&&format!=='jpeg')
        if(format==='mp4'||format==='zip'&&needVideo){
          video=await movie({width,height},fps,frames,async i=>{
            const t=i/frames,angle=motion==='clip'?0:2*Math.PI*t
            return {blob:await render(motion==='spin'?null:stage.duration*t,angle,'jpeg'),count:1}
          },progress,signal)
        }
      })
      const file=format==='zip'?await pack(stage,group,v,base,glbFile,still,video,extra,progress,signal):video||still
      return {file,name}
    }finally{if(stage.model===model)stage.playing=saved}
  })
  const hints={
    zip:'Selected outfit with visible parts in GLB, full-size PNG maps, a snapshot and a JSON manifest. Choose additional files below.',
    glb:'Visible meshes, skeletons, morph targets and materials in one binary glTF file. Choose how many animations to include.',
    bvh:'Skeleton motion for the selected clip at its original speed. Includes joint positions and rotations in the same orientation as GLB.',
    json:'Three.js AnimationClip with timing, rig transforms, scale and available facial animation. Geometry and textures are omitted.',
    mp4:'A silent H.264 render of the selected clip or an orbit around the model. Uses your lighting and camera.',
    png:'Lossless snapshot of the current view. A transparent background also hides the platform.',
    jpeg:'High-quality snapshot with your current backdrop.'
  }
  $('#resolution').selectedIndex=1
  const refresh=()=>{
    const video=format==='mp4'||format==='zip'&&$('#includeVideo').checked
    $$('[data-format]').forEach(b=>b.classList.toggle('on',b.dataset.format===format))
    $('#formatHint').textContent=hints[format]
    $('#animSetting').hidden=!['glb','zip'].includes(format)
    $('#artSetting').hidden=$('#iconSetting').hidden=group.kind!=='hero'||format!=='zip'
    $('#videoSetting').hidden=format!=='zip'
    $('#resolution').parentElement.hidden=['glb','bvh','json'].includes(format)
    $('#alphaSetting').hidden=!['png','zip'].includes(format)
    $('#modeSetting').hidden=!video
    $('#fpsSetting').hidden=!video&&format!=='bvh'
    const spin=$('#motion').value==='spin'
    $('#secondsSetting').hidden=!video||!spin
    const sec=spin?Number($('#seconds').value):stage.duration/stage.speed
    $('#clipInfo').textContent=video?`${sec.toFixed(2)} s · ${Math.max(1,Math.round(sec*Number($('#fps').value)))} frames · H.264 · No audio`:''
    if(format==='bvh'||format==='json'){
      $('#clipInfo').textContent=clip.duration.toFixed(2)+' s · '+(stage.lock?'In place':'Root motion')
    }
  }
  $$('[data-format]').forEach(b=>b.onclick=()=>{format=b.dataset.format;refresh()})
  $('#exportForm fieldset').onchange=refresh
  refresh()
}
