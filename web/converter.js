import {strToU8,zipSync} from 'three/addons/libs/fflate.module.js'
import {$,esc,icon,option,modal,download,norm,outfitName} from './ui.js'
import {assetURL,fetchData,hosted,readDownload} from './source.js'
import {convertGLB,convertGameModel,inspectGLB} from './convertModel.js'
import './converter.css'

const audio={wav:'WAV',flac:'FLAC',mp3:'MP3'}
const formats={
  glb:{gltf:'glTF + BIN · ZIP',obj:'OBJ · geometry',png:'PNG · transparent',mp4:'MP4 · silent'},
  model:{glb:'GLB'},audio,bank:audio,video:{mp4:'MP4',...audio},timeline:{json:'Animation clips · JSON'},
  image:{png:'PNG',jpg:'JPEG',webp:'WebP'}
}
const stem=name=>name.replace(/\.[^.]+$/,'')
const ext=name=>name.split('.').pop().toLowerCase()
const nameOf=name=>name.replace(/[^\p{L}\p{N}._ -]+/gu,'_').replace(/^\.+|[. ]+$/g,'').slice(0,110)||'asset'
const choices=(items,selected)=>Object.entries(items).map(([v,n])=>option(v,n,v===selected)).join('')
const sizeOf=bytes=>bytes>=1048576?(bytes/1048576).toFixed(1)+' MiB':Math.ceil(bytes/1024)+' KiB'
const supported='glb png jpg jpeg webp bmp'+(hosted?'':' wav flac mp3 ogg m4a aac adx hca acb awb mp4 mkv webm ivf usm ys')
const maxBytes=384*1024*1024

async function fileJob(file,files){
  let type=ext(file.name)
  if(type==='ys'){
    const magic=await file.slice(0,4).text()
    type=({CRID:'usm',AFS2:'awb','@UTF':'acb'})[magic]||'ys'
  }
  const kind=type==='glb'?'glb':/^(png|jpg|jpeg|webp|bmp)$/.test(type)?'image':
    /^(mp4|mkv|webm|ivf|usm)$/.test(type)?'video':/^(acb|awb)$/.test(type)?'bank':
    /^(wav|flac|mp3|ogg|m4a|aac|adx|hca)$/.test(type)?'audio':null
  if(!kind)throw Error('Unsupported file. Open Unity bundles through Cache files.')
  if(hosted&&kind!=='glb'&&kind!=='image')throw Error('Use Hades Local for file audio and video conversion.')
  const companion=type==='acb'&&files.find(f=>ext(f.name)==='awb'&&stem(f.name)===stem(file.name))
  const info=kind==='glb'?await inspectGLB(file):null
  const note=kind==='bank'?'Export readable tracks · ZIP':type==='webp'?'First frame only':''
  return {file,companion,kind,info,name:file.name,format:kind==='glb'?'gltf':kind==='image'?'png':
    kind==='video'?'mp4':type==='wav'?'flac':'wav',size:'1280x720',clip:info?.clips.length?0:-1,track:0,note}
}

async function mediaRequest(path,signal,body,headers={}){
  const response=await fetch(path,{method:'POST',headers:{'X-AG-Local':'1',...headers},body,signal})
  if(!response.ok)throw Error((await response.json().catch(()=>({}))).error||'Conversion failed.')
  return response.blob()
}

async function convertMedia(job,signal){
  const {kind,format,file,companion,row}=job
  if(row&&kind==='video'&&format==='mp4'){
    const token='movie/'+row.key
    if(hosted){
      if(!job.published)throw Error('This edition has no verified MP4 for this cutscene.')
      return readDownload(token,signal)
    }
    return mediaRequest(assetURL('/api/'+token),signal)
  }
  let body=file
  if(row){
    if(job.track===-1){
      return mediaRequest('/api/convert/bank/'+row.key+'/'+format,signal)
    }
    const track=job.tracks?.find(t=>t.id===job.track)
    if(track?.error)throw Error(track.error)
    if(track?.published===false)throw Error('This edition has no verified WAV for this track.')
    const token='audio/'+row.key+'/'+job.track
    body=await readDownload(token,signal)
    if(format==='wav')return body
  }
  const headers={'X-AG-Track':String(row?0:job.track)}
  if(kind==='bank'&&file)headers['X-AG-Name']=encodeURIComponent(file.name)
  if(companion){
    body=new Blob([file,companion])
    headers['X-AG-AWB-Size']=String(companion.size)
  }
  return mediaRequest('/api/convert/'+(kind==='bank'?'bank':'file')+'/'+format,signal,body,headers)
}

async function convertImage(job){
  const image=await createImageBitmap(job.file)
  try{
    if(image.width*image.height>64e6)throw Error('Image exceeds 64 megapixels.')
    const canvas=Object.assign(document.createElement('canvas'),{width:image.width,height:image.height})
    const ctx=canvas.getContext('2d')
    if(job.format==='jpg'){ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height)}
    ctx.drawImage(image,0,0)
    const type='image/'+(job.format==='jpg'?'jpeg':job.format)
    const file=await new Promise(resolve=>canvas.toBlob(resolve,type,.95))
    if(!file||file.type!==type)throw Error('The browser cannot encode '+type+'.')
    return file
  }finally{image.close()}
}

async function convert(job,progress,signal){
  if(job.kind==='glb')return convertGLB(job,progress,signal)
  if(job.kind==='model')return convertGameModel(job,progress,signal)
  if(job.kind==='image')return convertImage(job)
  if(job.kind==='timeline'){
    const data=await fetchData('/api/timeline/'+job.row.key,signal)
    if(data.errors.length)job.note=data.errors.map(e=>e.id+' · '+e.error).join(' · ')
    return new Blob([JSON.stringify(data,null,2)],{type:'application/json'})
  }
  return convertMedia(job,signal)
}

function outputName(job){
  const suffix=job.kind==='bank'||job.format==='gltf'||job.track===-1?'zip':job.format
  const label=job.file?stem(job.name):job.name
  return nameOf(label)+(job.row&&job.format!=='mp4'&&job.track>=0?'-'+job.track:'')+'.'+suffix
}

function settings(job){
  const {kind,format}=job
  const select=(field,label,values)=>'<label>'+label+'<select data-setting="'+field+'">'+values+'</select></label>'
  const outputs=hosted&&kind==='audio'?{wav:'WAV'}:kind==='video'&&job.row&&!job.tracks?{mp4:'MP4'}:formats[kind]
  let html=select('format','Output',choices(outputs,format))
  if(kind==='model')html+=select('scope','Animations',choices({none:'None',all:'All clips'},job.scope))
  if(kind==='glb'&&['png','mp4'].includes(format)){
    html+=select('size','Resolution',choices({'1280x720':'1280 × 720','1920x1080':'1920 × 1080','1080x1920':'1080 × 1920','1080x1080':'1080 × 1080'},job.size))
    if(format==='mp4'){
      html+=select('clip','Motion',option(-1,'360° orbit · 6 s',job.clip===-1)+job.info.clips.map((name,i)=>option(i,name,i===job.clip)).join(''))
    }
  }
  if(job.tracks&&format!=='mp4'){
    const all=job.row.kind==='audio'&&!hosted&&job.tracks.length>1?option(-1,'All tracks · ZIP',job.track===-1):''
    html+=select('track','Track',all+job.tracks.map(t=>option(t.id,(t.id+1)+' · '+t.name,t.id===job.track)).join(''))
  }
  if(kind==='video'&&job.file&&format!=='mp4')html+='<label>Audio stream<input type="number" min="1" max="256" data-setting="track" value="'+(job.track+1)+'"></label>'
  return html
}

function modelJob(group,variant){
  return {kind:'model',variant,name:group.code+variant.outfit+'-'+variant.mode,format:'glb',scope:'none',
    description:group.name+' · '+outfitName(variant.outfit,group)}
}

export function converter(db,rows=[],initialTrack){
  const jobs=[]
  const library=db?.groups.filter(g=>g.hasRig!==false).sort((a,b)=>Number(b.kind==='hero')-Number(a.kind==='hero'))||[]
  const canFiles=hosted?'GLB, PNG, JPEG, WebP, BMP':'GLB, images, USM, video, audio, ACB + AWB'
  modal('Converter',`<section id="converter">
    <div class="row convertNav">
      <button class="soft" id="chooseFiles">${icon('Upload')}Choose files</button>
      <input type="file" id="convertFiles" multiple accept="${supported.split(' ').map(s=>'.'+s).join(',')}" hidden>
      ${library.length?'<button id="pickModel" class="soft">'+icon('Box')+'Game models</button>':''}
      ${db?'<a class="inline" href="#archive/video">Cutscenes</a><a class="inline" href="#archive/timeline">Timelines</a><a class="inline" href="#archive/audio">Sound banks</a>':''}
    </div>
    <div id="convertPicker" hidden>
      <label class="search">${icon('Search')}<input type="search" id="convertQuery" placeholder="Find a model by name or ID"></label>
      <div class="row"><select id="convertGroup" aria-label="Model"></select><select id="convertVariant" aria-label="Variant"></select>
      <button class="soft" id="addModel">Add</button></div>
    </div>
    <div id="convertDrop">Drop files here · ${canFiles}</div>
    <div id="convertList"></div>
    <div class="row dlgFoot"><small id="convertStatus" role="status"></small><div class="spacer"></div>
      <button class="soft" id="cancelConvert" hidden>Cancel</button>
      <button class="accent" id="runConvert" disabled>${icon('Download')}Convert</button></div>
  </section>`)
  const root=$('#converter'),list=$('#convertList'),status=$('#convertStatus'),run=$('#runConvert'),cancel=$('#cancelConvert')
  const ctrl=new AbortController()
  let busy=false,task
  const close=()=>{ctrl.abort();task?.abort()}
  $('#modal').addEventListener('close',close,{once:true})
  const draw=()=>{
    list.innerHTML=jobs.map((j,i)=>`<div class="convertItem" data-index="${i}">
      <div class="row"><b>${esc(j.name)}</b><div class="spacer"></div>
      <button class="icon" title="Remove" data-remove>${icon('X',16)}</button></div>
      <small>${esc(j.error||[j.file&&sizeOf(j.file.size),j.companion?.name,j.row?.path,j.description,j.note].filter(Boolean).join(' · '))}</small>
      ${j.error?'':'<div class="convertSettings">'+settings(j)+'</div>'}
      <small role="status"></small>
    </div>`).join('')
    run.disabled=busy||!jobs.some(j=>!j.error)
    run.innerHTML=icon('Download')+(jobs.length>1?'Convert · ZIP':'Convert')
    $('#convertDrop').hidden=!!jobs.length
  }
  async function add(items){
    if(busy)return
    busy=true
    run.disabled=true
    status.textContent='Reading files…'
    try{
      for(const item of items){
        if(ctrl.signal.aborted)return
        if(jobs.length>=64){status.textContent='Up to 64 sources per batch.';return}
        try{jobs.push(await item())}
        catch(error){jobs.push({name:item.label,error:error.message})}
      }
      status.textContent=''
    }finally{
      busy=false
      if(root.isConnected)draw()
    }
  }
  const files=async selection=>{
    const all=[...selection]
    const paired=new Set(all.filter(f=>ext(f.name)==='acb').map(f=>stem(f.name)))
    await add(all.filter(f=>ext(f.name)!=='awb'||!paired.has(stem(f.name))).map(file=>Object.assign(()=>fileJob(file,all),{label:file.name})))
  }
  $('#chooseFiles').onclick=()=>$('#convertFiles').click()
  $('#convertFiles').onchange=e=>{files(e.target.files);e.target.value=''}
  root.ondragover=e=>{e.preventDefault();root.classList.add('dragging')}
  root.ondragleave=()=>root.classList.remove('dragging')
  root.ondrop=e=>{e.preventDefault();root.classList.remove('dragging');files(e.dataTransfer.files)}
  root.querySelectorAll('a').forEach(a=>a.onclick=()=>$('#modal').close())
  if(library.length){
    const query=$('#convertQuery'),group=$('#convertGroup'),variant=$('#convertVariant')
    const update=()=>{
      const g=db.groups[group.value]
      variant.innerHTML=g?g.variants.map((v,i)=>option(i,outfitName(v.outfit,g)+' · '+v.mode)).join(''):''
      $('#addModel').disabled=!g
    }
    query.oninput=()=>{
      const term=norm(query.value.trim())
      const result=library.filter(g=>g.match.includes(term))
      group.innerHTML=result.map(g=>option(g.idx,g.name+' · '+g.code)).join('')
      update()
    }
    group.onchange=update
    $('#pickModel').onclick=()=>{
      $('#convertPicker').hidden=!$('#convertPicker').hidden
      if(!$('#convertPicker').hidden){query.oninput();query.focus()}
    }
    $('#addModel').onclick=()=>{
      const g=db.groups[group.value],v=g.variants[Number(variant.value)]
      if(!busy&&!jobs.some(j=>j.variant===v))add([()=>modelJob(g,v)])
    }
  }
  list.onclick=e=>{
    if(busy||!e.target.closest('[data-remove]'))return
    jobs.splice(Number(e.target.closest('[data-index]').dataset.index),1)
    draw()
  }
  list.onchange=e=>{
    const field=e.target.dataset.setting
    if(!field||busy)return
    const j=jobs[Number(e.target.closest('[data-index]').dataset.index)]
    j[field]=['track','clip'].includes(field)?Number(e.target.value)-(e.target.type==='number'?1:0):e.target.value
    if(field==='format')draw()
  }
  cancel.onclick=()=>task?.abort()
  run.onclick=async()=>{
    if(busy)return
    busy=true
    task=new AbortController()
    const {signal}=task
    const files=Object.create(null),report=[]
    let bytes=0,success=0
    const batch=jobs.length>1
    cancel.hidden=false
    const controls=root.querySelectorAll('button:not(#cancelConvert),select,input')
    controls.forEach(n=>n.disabled=true)
    try{
      for(const [i,job] of jobs.entries()){
        signal.throwIfAborted()
        const text=list.children[i].querySelector('[role=status]')
        const progress=message=>{text.textContent=message}
        status.textContent=(i+1)+' / '+jobs.length+' · '+job.name
        const entry={source:job.row?.path||job.variant?.path||job.name,format:job.format}
        if(job.kind==='glb'&&job.format==='mp4')entry.clip=job.info.clips[job.clip]||'360° orbit'
        if(job.kind==='audio'||job.kind==='video'&&job.format!=='mp4')entry.track=job.track
        report.push(entry)
        if(job.error){entry.error=job.error;continue}
        try{
          progress('Converting…')
          if(job.file&&job.kind==='video'&&job.format!=='mp4'&&(!Number.isInteger(job.track)||job.track<0||job.track>255))
            throw Error('Choose an audio stream from 1 to 256.')
          const blob=await convert(job,progress,signal)
          signal.throwIfAborted()
          if(batch&&bytes+blob.size>maxBytes)throw Error('ZIP limit reached. Convert this file separately.')
          const name=outputName(job)
          if(batch){
            const data=new Uint8Array(await blob.arrayBuffer())
            signal.throwIfAborted()
            entry.file=String(i+1).padStart(2,'0')+'-'+name
            files[entry.file]=data
            bytes+=blob.size
          }else download(blob,name)
          success++
          if(job.note)entry.note=job.note
          progress(sizeOf(blob.size)+(job.note?' · '+job.note:''))
        }catch(error){
          signal.throwIfAborted()
          entry.error=error.message
          progress(error.message)
        }
      }
      if(batch&&success){
        files['report.json']=strToU8(JSON.stringify(report,null,2))
        download(new Blob([zipSync(files,{level:0})],{type:'application/zip'}),'Hades-converted.zip')
      }
      status.textContent=success+' / '+jobs.length+' converted'+(success===jobs.length?'':' · Check the errors above.')
    }catch(error){status.textContent=signal.aborted?'Canceled.':error.message}
    finally{
      busy=false
      task=null
      cancel.hidden=true
      controls.forEach(n=>n.disabled=false)
      if(root.isConnected&&library.length)$('#addModel').disabled=!$('#convertGroup').value
    }
  }
  if(rows.length)add(rows.map(row=>Object.assign(async()=>{
    if(row.kind==='timeline')return {row,kind:'timeline',name:row.id,format:'json'}
    const video=row.kind==='video'&&initialTrack==null
    const job={row,name:row.id,kind:video?'video':'audio',published:db.archive.movies.has(row.key),
      format:video?'mp4':initialTrack==null?'wav':'flac'}
    if(video&&(hosted||!row.audioTracks))return job
    const info=await fetchData('/api/bank/'+row.key,ctrl.signal)
    const tracks=info.tracks||[]
    if(!tracks.length){
      if(video)return job
      throw Error(info.audioError||'No audio tracks.')
    }
    return {...job,tracks,track:initialTrack??tracks.find(t=>!t.error&&t.published!==false)?.id??tracks[0].id}
  },{label:row.id})))
  else draw()
}
