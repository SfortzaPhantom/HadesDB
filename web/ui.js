import {assetURL,linkURL,hosted,staticZip,saveBlob as download} from './source.js'
export {download}
import {createElement,Users,Swords,Skull,Box,FolderOpen,CircleHelp,Camera,Download,Star,Heart,Menu,X,ChevronDown,Search,
  Scan,Rotate3d,Bone,Cuboid,Grid2x2,Maximize,Play,SkipBack,SkipForward,Clapperboard,MapPin,Repeat,RotateCcw,
  SlidersHorizontal,Library,Pause,Eye,EyeOff,ArrowLeft,ChevronRight,Layers,ExternalLink,ArrowUpRight,
  BookOpen,Shirt,Images,Triangle,Move3d,Minimize,Folder,FileBox,SlidersVertical,UserRound,GalleryVerticalEnd,
  Mouse,PersonStanding,Orbit,Image,Focus,SquareArrowOutUpRight,AudioLines,Settings,Upload,Music,CalendarDays} from 'lucide'

const icons = {Users,Swords,Skull,Box,FolderOpen,CircleHelp,Camera,Download,Star,Heart,Menu,X,ChevronDown,Search,
  Scan,Rotate3d,Bone,Cuboid,Grid2x2,Maximize,Play,SkipBack,SkipForward,Clapperboard,MapPin,Repeat,RotateCcw,
  SlidersHorizontal,Library,Pause,Eye,EyeOff,ArrowLeft,ChevronRight,Layers,ExternalLink,ArrowUpRight,
  BookOpen,Shirt,Images,Triangle,Move3d,Minimize,Folder,FileBox,SlidersVertical,UserRound,GalleryVerticalEnd,
  Mouse,PersonStanding,Orbit,Image,Focus,SquareArrowOutUpRight,AudioLines,Settings,Upload,Music,CalendarDays}
export const $=s=>document.querySelector(s)
export const $$=s=>[...document.querySelectorAll(s)]
export const esc=s=>String(s??'').replace(/[<>"'&]/g,c=>({'<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;','&':'&amp;'}[c]))
export const num=n=>n.toLocaleString('en-US')
export const icon=(name,size=18)=>createElement(icons[name],{width:size,height:size,'stroke-width':1.75,'aria-hidden':'true'}).outerHTML
export const option=(value,label,sel=false)=>`<option value="${esc(value)}" ${sel?'selected':''}>${esc(label)}</option>`
export const labels={hero:'Characters',weapon:'Weapons',monster:'Enemies',npc:'NPC',chibi:'Chibi',extra:'Special forms',prop:'Props',fx:'Effects'}
export const partNames={face:'Face',eye:'Eyes',eyes:'Eyes',mouth:'Mouth',eyebrow:'Eyebrows',pupil:'Pupils',body:'Body',boby:'Body',bdoy:'Body',hair:'Hair',clothes:'Clothing',weapon:'Weapon',head:'Head'}
export const partName=name=>name.replace(/^([a-z]+)([\d_]+)?$/i,(s,k,v)=>partNames[k.toLowerCase()]?
  partNames[k.toLowerCase()]+(v?' '+v.replaceAll('_',' / '):''):s)
export const outfits=g=>[...new Set(g.variants.map(v=>v.outfit))]
export function outfitName(v,g){
  const key=g.code+v
  const names=[g.profile.skins?.[key],g.profile.originalSkins?.[key]].filter(Boolean)
  return [...new Set(names)].join(' · ')||(v?'Outfit '+v:'Default')
}
export const identity=g=>g.kind+'/'+g.code
export function modal(title,html){
  $('#modalTitle').textContent=title
  $('#body').innerHTML=html
  $('#body').scrollTop=0
  if(!$('#modal').open)$('#modal').showModal()
}
export function imageView(url,name,back) {
  const file=url.replace('/api/texture/','texture/').replace('/api/icon/','sprite/')
  const jpeg=file.replace('texture/','texture-jpeg/').replace('sprite/','sprite-jpeg/')
  modal(name,`<div class="imageView"><img src="${esc(assetURL(url))}" alt="${esc(name)}"></div>
  <div class="row dlgFoot">${back?'<button id="backImage" class="soft">'+icon('ArrowLeft')+'Back</button>':''}
  <div class="spacer"></div><a class="soft" href="${esc(linkURL(jpeg))}" title="Light background" data-download="${esc(jpeg)}" download="${esc(name)}.jpg">JPEG</a><a class="accent" href="${esc(linkURL(file))}" data-download="${esc(file)}" download="${esc(name)}.png">${icon('Download')}Save PNG</a></div>`)
  if(back)$('#backImage').onclick=back
}
let timer
export function notify(msg,permanent=false) {
  clearTimeout(timer)
  $('#notice').textContent=msg
  $('#notice').hidden=!msg
  if (!permanent)timer=setTimeout(()=>$('#notice').hidden=true,5500)
}
export async function zip(button,entries,name){
  if(!entries.length||button.disabled)return
  const old=button.innerHTML
  button.disabled=true
  button.textContent='Packing…'
  try{
    if(hosted)return download(await staticZip(entries),name+'.zip')
    const r=await fetch('/api/zip',{method:'POST',headers:{'X-AG-Local':'1','Content-Type':'application/json'},body:JSON.stringify(entries)})
    if(!r.ok)throw Error((await r.json()).error||'Could not create ZIP')
    download(await r.blob(),name+'.zip')
  }catch(e){window.alert(e.message)}
  finally{button.innerHTML=old;button.disabled=false}
}
export const collate=new Intl.Collator('en',{numeric:true,sensitivity:'base'}).compare
export const norm=s=>String(s||'').normalize('NFD').replace(/\p{M}/gu,'').toLowerCase()
