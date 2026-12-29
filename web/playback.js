import {$,esc,icon,option,download} from './ui.js'
import {assetURL,fetchData,hosted,readDownload} from './source.js'
import './playback.css'

let current
export function closePlayback(){
  if(!current)return
  current.abort()
  current=null
  for(const player of document.querySelectorAll('#assetDetails video,#assetDetails audio')){
    player.pause()
    player.removeAttribute('src')
    player.load()
  }
}

async function checked(response){
  if(response.ok)return response
  throw Error((await response.json().catch(()=>({}))).error||'Media unavailable · '+response.status)
}

function attach(root,key,track,signal,refresh){
  if(hosted)return
  const video=track==null
  const input=document.createElement('input')
  input.type='file'
  input.accept=video?'.mp4,.webm,.mkv,.ivf,.usm':'.wav,.mp3,.ogg,.flac,.m4a,.aac,.webm,.adx,.hca'
  const button=document.createElement('button')
  button.className='soft'
  button.innerHTML=icon('Upload',15)+(video?'Attach video':'Attach audio')
  button.title='Validate a readable copy for this '+(video?'cutscene':'track')+'. The original stays unchanged.'
  root.querySelector('.mediaActions').append(button)
  button.onclick=()=>input.click()
  input.onchange=async()=>{
    const file=input.files[0]
    if(!file||signal.aborted)return
    const status=root.querySelector('[role=status]')
    button.disabled=true
    const ext=file.name.split('.').pop().toLowerCase()
    try{
      if(!input.accept.split(',').includes('.'+ext))throw Error('Choose a supported file ('+input.accept+').')
      if(!file.size||file.size>(video?1024:128)*1024*1024)throw Error('Choose a non-empty file up to '+(video?'1 GiB.':'128 MiB.'))
      status.textContent='Checking '+file.name+' and preparing '+(video?'MP4':'WAV')+'…'
      const path='/api/import/'+key+'/'+(video?'movie':track)+'/'+ext
      await checked(await fetch(path,{method:'POST',headers:{'X-AG-Local':'1'},body:file,signal}))
      if(!signal.aborted)refresh()
    }catch(error){if(!signal.aborted)status.textContent=error.message}
    finally{button.disabled=false;input.value=''}
  }
}

function movie(root,archive,row,signal){
  const published=archive.movies.has(row.key)
  root.innerHTML=`<div class="mediaActions"><button class="accent" id="convertMovie">${icon('Play',16)}${hosted?'Download MP4':'Preview MP4'}</button></div>
    <p role="status" id="movieStatus"></p>`
  const button=$('#convertMovie'),status=$('#movieStatus')
  const url=assetURL('/api/movie/'+row.key)
  let result
  const render=source=>{
    const player=document.createElement('video')
    player.controls=true
    player.playsInline=true
    player.preload='metadata'
    player.src=source
    player.onerror=()=>{if(!signal.aborted)status.textContent='This browser cannot play the MP4. Try downloading it.'}
    root.prepend(player)
    button.innerHTML=icon('Download',16)+'Download MP4'
  }
  if(hosted){
    if(!published){
      button.remove()
      status.textContent='This edition has no verified MP4 for this cutscene.'
      return
    }
    render(url)
  }
  async function prepare(){
    button.disabled=true
    status.textContent='Decoding and checking the complete movie…'
    try{
      const response=await checked(await fetch(url,{method:'POST',headers:{'X-AG-Local':'1'},signal}))
      result=await response.blob()
      if(signal.aborted)return
      const object=URL.createObjectURL(result)
      signal.addEventListener('abort',()=>URL.revokeObjectURL(object),{once:true})
      render(object)
      status.textContent='MP4 ready.'
    }catch(error){if(!signal.aborted)status.textContent=error.message}
    finally{button.disabled=false}
  }
  button.onclick=async()=>{
    if(!hosted&&!result)return prepare()
    button.disabled=true
    try{download(result||await readDownload('movie/'+row.key,signal),row.id+'.mp4')}
    catch(error){if(!signal.aborted)status.textContent=error.message}
    finally{button.disabled=false}
  }
  attach(root,row.key,null,signal,()=>{
    row.sourceKind='MP4'
    movie(root,archive,row,signal)
    if($('#audioPanel'))bank($('#audioPanel'),archive,row,signal)
    const source=$('#assetDetails .videoCover small')
    if(source)source.textContent='CRI Sofdec · MP4 attached'
    $('#convertMovie').click()
  })
}

async function bank(root,archive,row,signal){
  root.innerHTML='<p role="status">Reading audio tracks…</p>'
  try{
    const info=await fetchData('/api/bank/'+row.key,signal)
    if(signal.aborted)return
    const tracks=info.tracks||[]
    if(!tracks.length)throw Error(info.audioError||'No audio tracks in this bank.')
    const params=archive.params
    const cue=params.get('cue')
    const match=cue&&tracks.find(t=>t.name===cue||t.cues?.includes(cue))
    const selected=match||tracks.find(t=>String(t.id)===params.get('track'))||tracks[0]
    root.innerHTML=`<div class="row soundHeading">${icon('AudioLines',21)}<h3>Audio tracks</h3><span class="badge">${tracks.length}</span></div>
      ${cue&&!match?'<p>The requested cue could not be matched. Browse the original track list below.</p>':''}
      <div class="trackFilters">${tracks.length>6?'<label class="search">'+icon('Search',15)+'<input type="search" aria-label="Find a track" placeholder="Find a track"></label>':''}
      <select aria-label="Audio track" id="audioTrack"></select></div><div class="soundDetail"></div>`
    const picker=root.querySelector('select'),detail=root.querySelector('.soundDetail')
    const search=root.querySelector('input')
    const filter=()=>{
      const q=search?.value.trim().toLowerCase()
      const list=tracks.filter(t=>!q||[t.id,t.name,...(t.cues||[])].join(' ').toLowerCase().includes(q))
      picker.innerHTML=list.map(t=>option(t.id,(Number(t.id)+1)+'   /   '+t.name,t===selected)).join('')||option('','No matches')
      picker.disabled=!list.length
      change()
    }
    const change=()=>{
      detail.querySelector('audio')?.pause()
      detail.replaceChildren()
      const t=tracks.find(t=>String(t.id)===picker.value)
      if(!t)return
      if(!cue||match){params.set('track',String(t.id));params.delete('cue');archive.sync()}
      const meta=[t.codec,t.duration&&Number(t.duration).toFixed(2)+' s',t.channels&&t.channels+' ch',t.sampleRate&&t.sampleRate+' Hz',t.sourceKind]
      detail.innerHTML=`<small>${esc(meta.filter(Boolean).join(' · '))}</small><div class="mediaActions"></div><p role="status"></p>`
      const status=detail.querySelector('[role=status]')
      if(t.error||t.published===false){
        status.textContent=t.error||'There is no verified WAV for this track on the CDN.'
      }else{
        const token='audio/'+row.key+'/'+t.id
        const sound=document.createElement('audio')
        sound.controls=true
        sound.preload='none'
        sound.src=assetURL('/api/'+token)
        sound.onerror=()=>{status.textContent='This track could not be decoded. The original is available below.'}
        detail.querySelector('.mediaActions').append(sound)
        const save=document.createElement('button')
        save.className='accent'
        save.innerHTML=icon('Download',16)+'WAV'
        save.onclick=async()=>{
          save.disabled=true
          try{download(await readDownload(token,signal),row.id+'-'+t.id+'.wav')}
          catch(error){if(!signal.aborted)status.textContent=error.message}
          finally{save.disabled=false}
        }
        detail.querySelector('.mediaActions').append(save)
      }
      attach(detail,row.key,t.id,signal,()=>bank(root,archive,row,signal))
    }
    picker.onchange=change
    if(search)search.oninput=filter
    filter()
  }catch(error){if(!signal.aborted)root.querySelector('[role=status]').textContent=error.message}
}

export function playback(archive,row){
  const {signal}=current=new AbortController()
  if($('#moviePanel'))movie($('#moviePanel'),archive,row,signal)
  if($('#audioPanel'))bank($('#audioPanel'),archive,row,signal)
}
