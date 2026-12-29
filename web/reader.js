import {$,esc,icon,option,download} from './ui.js'
import {assetURL,fetchData} from './source.js'
import {createElement,Volume2,VolumeX} from 'lucide'
import './reader.css'
import {expressionLayer} from './expression.js'

const imageURL=key=>assetURL('/api/picture/'+key)
const clearTags=value=>String(value||'').replace(/<\/?(?:color|size|b|i)(=[^>]*)?>/gi,'').replace(/\\n/g,'\n').trim()
const splitTip=text=>{
  const line=clearTags(text)
  const match=line.match(/^([^：:\n]{1,28})[:：]\s*([\s\S]+)$/)
  return match?{speaker:match[1],text:match[2]}:{speaker:'',text:line}
}
const titleFor=r=>r.kind==='scripts'?r.snippet:r.title
const storageKey=(archive,id)=>{
  const {region,build}=archive.db.catalog
  return ['hades','reading',region,build,id].join(':')
}
export function readPosition(archive,r){
  try{return localStorage.getItem(storageKey(archive,r.uid))}catch{return null}
}
export function currentScene(archive,book){
  try{
    const id=localStorage.getItem(storageKey(archive,book.label))
    return book.items.find(item=>item.uid===id)
  }catch{return null}
}

// Use exact paths from the active archive. No joins by display name or prefix.
function visuals(archive,r,lines){
  if(!archive.readingAssets){
    const paths=new Map()
    for(const kind of ['art','sprite','expression','bg','cg','audio']){
      for(const row of archive.lists[kind]||[])paths.set(row.path,row)
    }
    archive.readingAssets=paths
    archive.scoreTitles=new Map((archive.gallery.music||[]).filter(r=>r.bank&&r.cue).map(r=>[r.bank+'/'+r.cue,r.title]))
  }
  const paths=archive.readingAssets
  const sceneArt=(r.linked||[]).filter(x=>['bg','cg'].includes(x.kind))
  const stage=(archive.lists.stage||[]).find(x=>x.stages?.includes(r.scene||(r.kind==='stories'?r.id:'')))
  const chapter=archive.books.get(r.books?.[0])
  let backdrop=sceneArt.find(x=>x.kind==='bg')||sceneArt[0]||stage||chapter
  let music
  const castByName=new Map()
  return lines.map(line=>{
    if(line.background)castByName.clear()
    if(line.background)backdrop=paths.get('comsingle/textureconfig/background/'+line.background+'.ys')||backdrop
    if(line.music){
      music=paths.get(line.music+'.acb')
      const title=music&&archive.scoreTitles.get(music.key+'/'+line.music)
      if(title)music={...music,title}
    }
    const previous=line.speaker&&castByName.get(line.speaker)
    const sprite=line.sprite||(line.hero?'story_'+line.hero:'')||previous?.sprite||''
    const actor=paths.get('comsingle/textureconfig/story/character/'+sprite+'.ys')
    const id=sprite.match(/^story_(\d{4}(?:\d{2})?)$/)?.[1]
    const split=id&&paths.get('textureconfig/character/portrait/'+id+'_split_1.ys')
    const full=split||(id&&paths.get('textureconfig/character/portrait/'+id+'.ys'))
    const pose=line.expression||(sprite===previous?.sprite?previous.pose:'')
    const expression=split&&pose&&paths.get('textureconfig/story/storyexpression/'+id+'/'+id+'_'+pose+'.ys')
    if(line.speaker&&sprite)castByName.set(line.speaker,{sprite,pose})
    const bank=r.kind==='stories'?'story_v_in_'+r.id:line.voice
    const voice=bank&&paths.get('Voice/en/'+bank+'.acb')
    return {scene:backdrop?.key||backdrop?.cover,fallback:backdrop?.preview||stage?.key||chapter?.cover,cast:full?.key,split:!!split,expression:expression?.key,face:actor?.key,music,voice}
  })
}

function sequence(archive,r){
  const book=archive.books.get(archive.params.get('book'))||archive.books.get(r.books?.[0])
  const group=r.kind==='stories'?['stories']:['scripts','video']
  const rows=(archive.kind==='events'?archive.result:book?.items||archive.result).filter(row=>group.includes(row.kind))
  const pos=rows.indexOf(r)
  return pos<0?{}:{previous:rows[pos-1],next:rows[pos+1]}
}

function trackControl(host){
  const toggle=host.querySelector('#readerSound')
  const note=host.querySelector('#readerTrack')
  const audio=new Audio()
  audio.loop=true
  let current,request
  function stop(){
    request?.abort()
    audio.pause()
    audio.removeAttribute('src')
    audio.load()
    toggle.disabled=false
    toggle.setAttribute('aria-pressed','false')
  }
  function failed(){
    if(!current)return
    note.textContent='Audio unavailable'
    toggle.disabled=true
    toggle.setAttribute('aria-pressed','false')
  }
  audio.onerror=failed
  toggle.onclick=async()=>{
    if(!audio.paused){audio.pause();toggle.setAttribute('aria-pressed','false');toggle.querySelector('svg').outerHTML=icon('Play',20);return}
    const bank=current
    request=new AbortController()
    const {signal}=request
    toggle.disabled=true
    try{
      if(!audio.hasAttribute('src')){
        const {tracks}=await fetchData('/api/bank/'+bank.key,signal)
        if(signal.aborted)return
        const playable=tracks.filter(t=>!t.error&&t.published!==false)
        const track=playable.find(t=>t.name===bank.id||t.cues?.includes(bank.id))||(tracks.length===1&&playable[0])
        if(!track)throw Error('No matching track')
        audio.src=assetURL('/api/audio/'+bank.key+'/'+encodeURIComponent(track.id))
      }
      await audio.play()
      if(!signal.aborted){
        toggle.disabled=false
        toggle.setAttribute('aria-pressed','true')
        toggle.querySelector('svg').outerHTML=icon('Pause',20)
      }
    }catch{if(!signal.aborted)failed()}
  }
  return {
    change(bank){
      if(current===bank)return
      const playing=!audio.paused
      stop()
      current=bank
      toggle.hidden=!bank
      if(!bank)return
      note.textContent=bank.title
      toggle.querySelector('svg').outerHTML=icon('Play',20)
      toggle.title='Play or pause music · '+bank.title+' (M)'
      if(playing)toggle.click()
    },
    stop
  }
}

// Never identify a recording by track number or by a similar-looking speaker.
// The stage/scene selects the bank. Its cue label must also match the line ID.
function voiceControl(host){
  const toggle=host.querySelector('#readerVoice')
  const audio=new Audio(), metadata=new Map()
  let serial=0
  function stop(){
    serial++
    audio.pause()
    audio.removeAttribute('src')
    audio.load()
    toggle.hidden=true
  }
  function status(message,error=false){
    toggle.disabled=error
    toggle.title=message
    toggle.setAttribute('aria-label',message)
    toggle.innerHTML=createElement(error?VolumeX:Volume2,{width:23,height:23}).outerHTML+'<kbd>S</kbd>'
  }
  async function change(bank,id){
    stop()
    if(!bank)return
    const at=serial
    if(!metadata.has(bank.key))metadata.set(bank.key,fetchData('/api/bank/'+bank.key).catch(()=>null))
    const data=await metadata.get(bank.key)
    if(at!==serial)return
    const matches=data?.tracks?.filter(t=>t.name===id||t.cues?.includes(id))||[]
    const track=matches.length===1&&matches[0]
    if(!track)return
    toggle.hidden=false
    if(track.error||track.published===false){status(track.error||'Voice not published',true);return}
    status('Play English voice (S)')
    audio.onerror=()=>{if(at===serial)status('Voice unavailable',true)}
    toggle.onclick=async()=>{
      if(!audio.paused){audio.pause();return}
      audio.src=assetURL('/api/audio/'+bank.key+'/'+encodeURIComponent(track.id))
      try{await audio.play()}catch{if(at===serial)status('Voice unavailable',true)}
    }
  }
  return {change,stop}
}

export function mountReader(archive,r,lines){
  if(!lines.length||!$('#modal').open)return
  const dialog=$('#modal'), details=$('#assetDetails')
  const script=r.kind==='scripts'
  const {previous,next}=sequence(archive,r)
  const shots=visuals(archive,r,lines)
  const drawer=document.createElement('div')
  drawer.id='readingLog'
  drawer.hidden=true
  drawer.append(...details.childNodes)
  drawer.querySelector('.detailHead .row')?.remove()
  const banks=new Set(shots.flatMap(s=>[s.music,s.voice]).filter(Boolean))
  if(banks.size){
    const links=[...banks].map(bank=>`<a class="inline" href="#archive/audio?open=${esc(bank.key)}">${esc(bank.title)} ${icon('ArrowUpRight',14)}</a>`)
    drawer.querySelector('.detailHead').insertAdjacentHTML('beforeend',`<div class="chips">${links.join('')}</div>`)
  }
  drawer.insertAdjacentHTML('afterbegin','<button class="inline" id="resumeReading">'+icon('ArrowLeft',16)+'Return to scene</button>')
  const scene=document.createElement('div')
  scene.id='readingScene'
  scene.tabIndex=-1
  scene.innerHTML=`
    <img id="readerBg" hidden alt="">
    <img id="readerActor" crossorigin="anonymous" hidden alt="">
    <canvas id="readerExpression" hidden aria-hidden="true"></canvas>
    <div class="readerShading"></div>
    <div class="readerBar">
      <button id="readerHistory" aria-label="Dialogue log" title="Dialogue log (R)" aria-controls="readingLog">${icon('BookOpen',24)}<kbd>R</kbd></button>
      <button id="readerHide" aria-label="Hide controls" title="Hide controls (U)">${icon('EyeOff',24)}<kbd>U</kbd></button>
      <button id="readerVoice" hidden></button>
      <button id="readerSound" aria-label="Play or pause scene music" aria-pressed="false" hidden>${icon('Play',20)}<span id="readerTrack"></span></button>
      <span class="readerTitle">${esc(titleFor(r))}</span>
      <button id="readerAuto" title="Auto advance (I)" aria-pressed="false">Auto ${icon('Play',20)}</button>
      <button class="next" title="${esc(next?'Next · '+titleFor(next):'Finish scene')}">${next?.kind==='video'?'Cutscene':next?'Next':'Finish'}${icon(next?.kind==='video'?'Clapperboard':'SkipForward',20)}</button>
    </div>
    <div class="readerCopy" aria-live="polite">
      <img id="readerFace" alt="" hidden>
      <div id="readerName"></div>
      <div id="readerWords"></div>
    </div>
    <div class="readerSteps">
      <button class="previous" title="Previous scene" aria-label="Previous scene" ${previous?'':'disabled'}>${icon('SkipBack',17)}</button>
      <button id="readerBack" title="Previous line" aria-label="Previous line">${icon('ArrowLeft',20)}</button>
      <input id="readerSeek" aria-label="Line number" type="range" min="1" max="${lines.length}" value="1">
      <output id="readerCount"></output>
      <button id="readerForward" title="Advance dialogue (Space)" aria-label="Advance dialogue">${icon('ChevronRight',24)}</button>
    </div>`
  details.append(scene,drawer)
  const music=trackControl(scene)
  const voice=voiceControl(scene)
  const transcript=$('#transcript')
  const hit=archive.lineMatches?.get(r.id)?.line
  const target=archive.params.get('line')||hit||readPosition(archive,r)
  let index=Math.max(0,lines.findIndex(line=>line.id===String(target)))
  if(archive.params.has('line')){archive.params.delete('line');archive.sync()}
  let auto=false,timer
  const cast=$('#readerActor'),face=$('#readerFace')
  const expression=expressionLayer(cast,$('#readerExpression'))
  const language=script?document.createElement('select'):$('#langView')
  if(script){
    language.id='langView'
    language.setAttribute('aria-label','Display language')
    language.innerHTML=(lines.some(l=>l.en)?option('en','English')+option('both','English + Chinese'):'')+option('zh','Chinese')
    $('.readerTools').prepend(language)
    if(hit&&archive.params.get('q')&&lines[index].zh.includes(archive.params.get('q')))language.value='both'
  }
  function words(line){
    const languages=language.value==='both'?['en','zh']:[language.value]
    if(languages.length===1&&!line[languages[0]])languages[0]=line.en?'en':'zh'
    return languages.map(lang=>{
      const speaker=(lang==='zh'?line.speakerZh:'')||line.speaker||archive.heroes.get(line.hero)?.name?.split(' · ')[0]||''
      const msg=script?{speaker:clearTags(speaker),text:clearTags(line[lang])}:splitTip(line[lang])
      return {lang,...msg}
    }).filter(row=>row.text)
  }
  function refreshLog(){
    if(script){
      for(const [i,row] of [...transcript.children].entries()){
        const line=lines[i]
        row.lastElementChild.querySelectorAll('p').forEach(p=>p.remove())
        row.lastElementChild.insertAdjacentHTML('beforeend',words(line).map(({speaker,text,lang})=>
          `<p lang="${lang}">${speaker?`<strong>${esc(speaker)}</strong> `:''}${esc(text)}</p>`).join('')||'<p>Dialogue unavailable</p>')
      }
      $('#saveText').onclick=()=>{
        const text=lines.map(line=>[line.id,...words(line).map(x=>[x.speaker,x.text].filter(Boolean).join('  '))].join('\n')).join('\n\n')
        download(new Blob([text],{type:'text/plain;charset=utf-8'}),'Hades-story-'+r.id+'.txt')
      }
    }
    for(const [i,row] of [...transcript.children].entries()){
      row.dataset.line=i
      row.firstElementChild.innerHTML=`<button title="Read from this line">${esc(lines[i].id)}</button>`
    }
  }
  function photo(img,key){
    if(img.dataset.key===key)return
    img.hidden=true
    if(!key){delete img.dataset.key;img.removeAttribute('src');return}
    img.dataset.key=key
    img.onload=()=>{
      if(img===cast)img.classList.toggle('wideArt',img.naturalWidth/img.naturalHeight>.86)
      img.hidden=false
    }
    img.src=imageURL(key)
  }
  cast.onerror=()=>{cast.hidden=true;photo(face,shots[index].face)}
  $('#readerBg').onerror=()=>{
    const bg=$('#readerBg'),fallback=shots[index].fallback
    if(fallback&&bg.dataset.key!==fallback)photo(bg,fallback)
  }
  function show(n){
    clearTimeout(timer)
    index=n
    const line=lines[n]
    const shot=shots[n]
    const text=words(line)
    const speaker=text[0]?.speaker||''
    const name=$('#readerName')
    name.textContent=speaker
    name.hidden=!speaker
    const box=$('#readerWords')
    box.innerHTML=text.map(({text,lang})=>`<div lang="${lang}">${esc(text)}</div>`).join('')||'<div>Dialogue unavailable</div>'
    box.scrollTop=0
    photo($('#readerBg'),shot.scene)
    photo(cast,shot.cast)
    scene.classList.toggle('splitActor',shot.split)
    expression(shot.expression)
    photo(face,shot.cast?'':shot.face)
    music.change(shot.music)
    voice.change(shot.voice,line.id)
    $('#readerCount').textContent=(n+1)+' / '+lines.length
    $('#readerBack').disabled=n===0
    $('#readerSeek').value=n+1
    $('#readerSeek').style.setProperty('--reading',100*(n+1)/lines.length+'%')
    transcript.querySelector('.currentLine')?.classList.remove('currentLine')
    transcript.children[n]?.classList.add('currentLine')
    try{
      localStorage.setItem(storageKey(archive,r.uid),line.id)
      for(const label of r.books||[])localStorage.setItem(storageKey(archive,label),r.uid)
    }catch{}
    if(auto&&n+1===lines.length)setAuto(false)
    if(auto)timer=setTimeout(()=>show(n+1),Math.max(2600,Math.min(19000,1400+box.innerText.length*(text[0]?.lang==='zh'?185:67))))
  }
  const autoButton=$('#readerAuto')
  function setAuto(enabled){
    auto=enabled
    autoButton.setAttribute('aria-pressed',String(enabled))
    autoButton.innerHTML='Auto '+icon(enabled?'Pause':'Play',20)
    clearTimeout(timer)
    if(enabled)show(index)
  }
  function inspect(entry){
    setAuto(false)
    if(entry)archive.inspect(entry)
    else dialog.close()
  }
  function log(open){
    setAuto(false)
    drawer.hidden=!open
    scene.inert=open
    if(open){
      $('#resumeReading').focus({preventScroll:true})
      transcript.children[index]?.scrollIntoView({block:'center'})
    }else scene.focus({preventScroll:true})
  }
  function hide(){
    setAuto(false)
    scene.classList.toggle('cleanScene')
    scene.focus()
  }
  const forward=()=>index+1<lines.length?show(index+1):inspect(next)
  const back=()=>index>0&&show(index-1)
  $('#readerBack').onclick=back
  $('#readerForward').onclick=forward
  $('#readerSeek').oninput=e=>show(Number(e.target.value)-1)
  $('#readerHide').onclick=hide
  $('#readerHistory').onclick=()=>log(true)
  $('#resumeReading').onclick=()=>log(false)
  scene.querySelector('.next').onclick=()=>inspect(next)
  scene.querySelector('.previous').onclick=()=>inspect(previous)
  autoButton.onclick=()=>setAuto(!auto)
  scene.onclick=e=>{
    if(e.target.closest('button,input')||window.getSelection()?.toString())return
    if(scene.classList.contains('cleanScene'))hide()
    else forward()
  }
  transcript.onclick=e=>{
    const row=e.target.closest('[data-line]')
    if(!row||e.target.closest('a')||window.getSelection()?.toString())return
    show(Number(row.dataset.line))
    log(false)
  }
  language.addEventListener('change',()=>{refreshLog();show(index)})
  const controller=new AbortController()
  const observer=new MutationObserver(()=>{if(!scene.isConnected)dispose()})
  function dispose(){
    clearTimeout(timer)
    observer.disconnect()
    controller.abort()
    music.stop()
    voice.stop()
  }
  observer.observe($('#body'),{childList:true})
  dialog.addEventListener('close',()=>{
    if(!dialog.open||!scene.isConnected)dispose()
  },{signal:controller.signal})
  dialog.addEventListener('keydown',e=>{
    if(e.ctrlKey||e.altKey||e.metaKey||!dialog.open)return
    if(e.target.closest('input,select')){
      if(e.key.startsWith('Arrow'))e.stopPropagation()
      return
    }
    const key=e.key.toLowerCase()
    let action
    if(!drawer.hidden){
      if(key==='r'||key==='escape')action=()=>log(false)
      else if(key.startsWith('arrow'))e.stopPropagation()
    }else if(scene.classList.contains('cleanScene'))action=hide
    else if(key===' '&&e.target.closest('button'))return
    else action={r:()=>log(true),i:()=>autoButton.click(),u:hide,s:()=>$('#readerVoice:not([hidden])')?.click(),m:()=>$('#readerSound:not([hidden])')?.click(),arrowleft:back,arrowright:forward,' ':forward}[key]
    if(typeof action!=='function')return
    e.preventDefault()
    e.stopPropagation()
    action()
  },{capture:true,signal:controller.signal})
  refreshLog()
  show(index)
  scene.focus({preventScroll:true})
}
