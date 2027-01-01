import {$,esc,icon,modal} from './ui.js'
import './settings.css'

async function settings(action,folder){
  const res=await fetch('/api/settings',{method:'POST',
    headers:{'X-AG-Local':'1','Content-Type':'application/json'},body:JSON.stringify({action,folder})})
  const data=await res.json()
  if(!res.ok)throw Error(data.error||'Could not update the folder.')
  return data
}

function configure(state){
  const active=state.connected
  modal(active?'Settings · Cache folder':'Connect Aether Gazer',`<form id="gameSetup">
    <div class="setupIntro"><img src="/logo.svg" alt=""><div><span class="crumb">HADES &nbsp; / &nbsp; GLOBAL</span>
      <h2>${active?'Global cache folder':'Choose your cache folder'}</h2></div></div>
    <p>Browse or paste a local path to the Global cache containing AssetHash.bytes or assethash_en_*.bytes and .ys files. You can also select the launcher or game folder.</p>
    <label for="gameFolder">Global cache or installation folder</label>
    <div class="row"><input type="text" id="gameFolder" autocomplete="off" spellcheck="false" placeholder="D:\\Games\\AetherGazer" value="${esc(state.folder)}">
      <button class="soft" type="button" id="pickFolder">${icon('FolderOpen',16)}Browse</button></div>
    <button class="inline" type="button" id="detectFolder">${icon('Search',15)}Find installation</button>
    <p>Hades reads the matching English voice pack. Missing full-size illustrations and backgrounds can load from Global into a separate Hades cache. Game files stay unchanged.</p>
    <p role="status" id="setupFeedback">${esc(state.error||'')}</p>
    <div class="setupBottom">
      ${active?'<button type="button" class="inline" id="disconnectFolder">Disconnect</button>':''}
      <div class="spacer"></div><button type="button" class="soft" id="skipSetup">${active?'Cancel':'Skip for now'}</button>
      <button type="submit" class="accent" id="connectFolder">${active?'Save folder':'Connect'} ${icon('ChevronRight',16)}</button>
    </div></form>`)
  const form=$('#gameSetup'),input=$('#gameFolder'),message=$('#setupFeedback')
  const go=async(action,working)=>{
    const value=input.value.trim()
    if(action==='connect'&&!value){input.focus();message.textContent='Choose a folder first.';return}
    const controls=[...form.elements,$('#close')]
    controls.forEach(x=>x.disabled=true)
    form.ariaBusy='true'
    message.textContent=working
    try{
      const data=await settings(action,value)
      if(action==='connect'||action==='disconnect'){
        if(action==='disconnect')history.replaceState(null,'','#catalog/hero')
        location.reload()
        return
      }
      if(data.folder)input.value=data.folder
      message.textContent=data.folder?'Folder selected. Connect to verify its manifest and installed files.':
        action==='detect'?'No Global installation found. Browse or paste a folder path.':''
    }catch(error){message.textContent=error.message}
    finally{controls.forEach(x=>x.disabled=false);form.ariaBusy='false'}
  }
  $('#detectFolder').onclick=()=>go('detect','Searching installed locations…')
  $('#pickFolder').onclick=()=>go('pick','Choose a folder in the system dialog…')
  form.onsubmit=e=>{e.preventDefault();go('connect','Verifying files and indexing the selected build. The first scan can take a few minutes…')}
  $('#skipSetup').onclick=()=>active?$('#modal').close():go('disconnect','Saving…')
  if(active)$('#disconnectFolder').onclick=()=>go('disconnect','Disconnecting…')
}

export async function connect(){
  const state=await settings('read')
  $('#settings').hidden=false
  $('#settings').onclick=()=>configure(state)
  if(state.connected)return true
  document.body.classList.add('offline')
  $('main').hidden=true
  $('#catalog').hidden=false
  $('#catalog').innerHTML=`<div id="emptyLibrary"><img src="/logo.svg" alt="">
    <span class="crumb">HADES &nbsp; / &nbsp; GLOBAL</span>
    <h1>No game files connected</h1>
    <p>Connect an installation in Settings to explore characters, stories and the gallery.</p>
    <div class="row"><button class="accent" id="emptySettings">${icon('Settings',17)}Open settings</button>
    <button class="soft" id="emptyConverter">${icon('Repeat',17)}Converter</button></div></div>`
  $('#emptySettings').onclick=$('#settings').onclick
  $('#emptyConverter').onclick=()=>$('#openConverter').click()
  if(state.first||state.error)configure(state)
  return false
}
