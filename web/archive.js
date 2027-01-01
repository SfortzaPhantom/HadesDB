import {$,$$,icon,esc,labels,option,modal,download,zip,collate,num,norm} from './ui.js'
import {fetchData} from './model.js'
import {slideshow} from './export.js'
import {converter} from './converter.js'
import './archive.css'
import {showGallery} from './gallery.js'
import {showEvents} from './events.js'
import {mountReader} from './reader.js'
import {playback, closePlayback} from './playback.js'
import {assetURL,linkURL,hosted} from './source.js'
import {collectChapters,showChapters,chapterLink} from './chapters.js'

const sections=[
  ['Browse',{gallery:'Gallery',events:'Events',all:'All entries',functors:'Functors',sigils:'Sigils'}],
  ['Story',{chapters:'Story chapters',scripts:'Story reader',stories:'Battle dialogue',video:'Cutscenes',timeline:'Scene timelines',text:'Voices & guides'}],
  ['Gallery',{cg:'CGs',bg:'Backgrounds',art:'Character art',sprite:'Story sprites',expression:'Expressions',loading:'Loading screens',stage:'Chapters & stages',event:'Event artwork',preview:'CG thumbnails'}],
  ['Collections',{sticker:'Stickers',avatar:'Avatars',functorArt:'Functor art',sigilArt:'Sigil art',item:'Items',audio:'Sound banks',uiBG:'UI backgrounds',ui:'UI & icons'}]
]
const titles=Object.assign({},...sections.map(g=>g[1]))
const byName=(a,b)=>collate(a.title,b.title)
const byID=(a,b)=>collate(a.id,b.id)
const byChapter=(a,b)=>Number(b.series==='Main Story')-Number(a.series==='Main Story')||collate(a.chapter||'zz',b.chapter||'zz')||byID(a,b)
const sorts={natural:['Default',null],name:['Name A–Z',byName],reverse:['Name Z–A',(a,b)=>byName(b,a)],id:['ID ↑',byID],desc:['ID ↓',(a,b)=>byID(b,a)],chapter:['Chapter',byChapter],newest:['Recently cached',(a,b)=>b.date-a.date],size:['Largest files',(a,b)=>b.size-a.size],duration:['Longest first',(a,b)=>b.duration-a.duration],rare:['Rarity ↓',(a,b)=>b.rarity-a.rarity||byName(a,b)]}
const textKinds=['text','stories','scripts']
const refs=['functors','sigils']
const isReference=k=>refs.includes(k)
const isText=k=>textKinds.includes(k)
const isImage=k=>!!titles[k]&&!isReference(k)&&!isText(k)&&!['timeline','video','all','audio','chapters','gallery'].includes(k)
const preview=key=>esc(assetURL(`/api/picture/${key}?preview=1`))
function dl(id,title='',filename=''){
  const [kind,key]=id.split('/')
  const ext={image:'png',jpeg:'jpg',sticker:'webp',original:'ys',movie:'mp4',audio:'wav',timeline:'json'}[kind]
  return `<a class="${title?'accent':'icon'}" download="${esc(filename||key+'.'+ext)}" data-download="${esc(id)}" title="Download ${esc(title||'file')}" href="${esc(linkURL(id))}">${icon('Download',16)}${esc(title)}</a>`
}
const bytes=n=>n>=1048576?(n/1048576).toFixed(1)+' MB':Math.ceil(n/1024)+' KB'
const time=n=>Math.floor(n/60)+':'+String(Math.floor(n%60)).padStart(2,'0')
const cap=r=>r.animated?'WebP':r.kind==='video'?'USM':r.kind==='audio'?(r.path.toLowerCase().endsWith('.awb')?'AWB':'ACB'):r.kind==='timeline'?'YS':'PNG'
const token=r=>r.animated?'sticker/'+r.key:({video:'movie',audio:'bank',timeline:'timeline'}[r.kind]||(isImage(r.kind)?'image':'original'))+'/'+r.key
const filename=r=>r.path?.split('/').pop().replace(/\.[^.]+$/,'.'+cap(r).toLowerCase())
const exportName=r=>r.kind==='video'?r.id+'.mp4':r.kind==='audio'?r.id+'.zip':r.kind==='timeline'?r.id+'.json':filename(r)
const idFor=r=>r.key||r.kind+'-'+r.id
const activeLink=(kind,params={})=>'#archive/'+kind+(Object.keys(params).length?'?'+new URLSearchParams(params):'')
const readLink=(kind,params,title,css='soft')=>`<a class="${css}" href="${esc(activeLink(kind,params))}">${esc(title)} ${icon('ArrowUpRight',14)}</a>`
const heroLink=hero=>`<a class="inline" href="#profile/hero/${esc(hero.code)}">${esc(hero.name)} ${icon('ArrowUpRight',15)}</a>`
const clean=s=>(s||'').replace(/<\/?(?:color|size|b|i)(=[^>]*)?>/gi,'').replace(/\\n/g,'\n')
const unique=list=>[...new Set(list.filter(Boolean))].sort(collate)
const topic=r=>[r.chapter||r.series,r.chapter?r.series:''].filter(Boolean).join(' · ')
const highlight=s=>esc(clean(s)).replace(/^([^：:\n]{1,28})[:：]\s*/, '<strong>$1</strong> ')
const limit=30

// Prepare visible players automatically, with a small limit on concurrent conversions.
function observeInlineMedia(grid){
  const players=[...grid.querySelectorAll('.inlineMedia audio,.inlineMedia video')]
  if(!players.length)return ()=>{}
  const controller=new AbortController(),pending=new Set(),started=new Set()
  const active={audio:0,video:0}
  let live=true
  function pump(){
    if(!live)return
    for(const player of pending){
      const kind=player.localName
      if(active[kind]<(kind==='video'?1:2))start(player)
    }
  }
  async function start(player){
    if(!live||started.has(player))return
    const kind=player.localName, status=player.closest('.inlineMedia').querySelector('small')
    pending.delete(player);started.add(player);active[kind]++
    let finished=false
    const finish=()=>{
      if(finished)return
      finished=true
      player.removeEventListener('loadedmetadata',finish)
      player.removeEventListener('error',finish)
      active[kind]--
      pump()
    }
    try{
      let url=player.dataset.source
      if(kind==='audio'){
        const info=await fetchData('/api/bank/'+player.dataset.bank,controller.signal)
        const track=info.tracks?.find(t=>!t.error&&t.published!==false)
        if(!track)throw Error(info.audioError||'No playable audio track.')
        url=assetURL('/api/audio/'+player.dataset.bank+'/'+track.id)
      }
      if(!live)return
      player.addEventListener('loadedmetadata',finish,{once:true})
      player.addEventListener('error',finish,{once:true})
      player.preload='metadata'
      player.src=url
      player.load()
    }catch(error){
      if(live)status.textContent=error.message
      finish()
    }
  }
  const observer=typeof IntersectionObserver==='function'?new IntersectionObserver(entries=>{
    for(const {target,isIntersecting} of entries){
      if(isIntersecting&&!started.has(target))pending.add(target)
      else pending.delete(target)
    }
    pump()
  }):null
  const prioritize=event=>{
    const player=event.target.closest('audio,video')
    if(player&&players.includes(player))start(player)
  }
  grid.addEventListener('pointerdown',prioritize,true)
  grid.addEventListener('focusin',prioritize,true)
  for(const player of players){
    if(observer)observer.observe(player)
    else pending.add(player)
  }
  if(!observer)pump()
  return ()=>{
    if(!live)return
    live=false;controller.abort();observer?.disconnect()
    grid.removeEventListener('pointerdown',prioritize,true)
    grid.removeEventListener('focusin',prioritize,true)
    for(const player of started){player.removeAttribute('src');player.load()}
  }
}

document.addEventListener('play',event=>{
  if(!(event.target instanceof HTMLMediaElement))return
  for(const player of document.querySelectorAll('audio,video'))if(player!==event.target)player.pause()
},true)
document.addEventListener('error',event=>{
  const box=event.target.closest?.('.inlineMedia')
  if(box)box.querySelector('small').textContent='Preview unavailable. Open the entry for details.'
},true)
document.addEventListener('loadstart',event=>{
  const box=event.target.closest?.('.inlineMedia')
  if(box)box.querySelector('small').textContent='Preparing preview…'
},true)
document.addEventListener('canplay',event=>{
  const box=event.target.closest?.('.inlineMedia')
  if(box)box.querySelector('small').textContent=''
},true)
document.addEventListener('loadedmetadata',event=>{
  const box=event.target.closest?.('.inlineMedia')
  if(box)box.querySelector('small').textContent=''
},true)
export class Archive {
  constructor(db){
    this.db=db
    this.heroes=new Map(db.groups.filter(g=>g.kind==='hero').map(g=>[g.code,g]))
    this.chosen=new Map()
    this.stars=new Set(JSON.parse(localStorage.agMediaStars||'[]'))
    this.onClose=()=>{
      if(!$('#modal').open)closePlayback()
      if(!$('#modal').open&&location.hash==='#archive/'+this.kind+'?'+this.params?.toString()&&this.params?.has('open')){
        this.params.delete('open')
        this.params.delete('track');this.params.delete('cue');this.params.delete('line')
        this.sync()
      }
    }
    $('#modal').addEventListener('close',this.onClose)
    $('#modal').addEventListener('keydown',e=>{
      if(!$('#assetDetails')||e.target.closest('audio,video,input,select,textarea')||!['ArrowLeft','ArrowRight'].includes(e.key))return
      e.preventDefault()
      $('#assetDetails '+(e.key==='ArrowLeft'?'.previous':'.next'))?.click()
    })
  }
  load(){
    return this.pending ||= Promise.all([fetchData('/api/archive'),hosted?fetchData('/api/movies'):[]])
      .then(([data,movies])=>{this.movies=new Set(movies);this.prepare(data)})
      .catch(e=>{this.pending=null;throw e})
  }
  prepare(data){
    this.gallery=data.gallery||{}
    const scenes=new Map(), types=new Map()
    for(const entry of data.tips){
      const k=entry.scene?'stories':'text'
      const id=entry.scene||entry.id
      const key=k+'-'+id
      const list=entry.scene?scenes:types
      if(!list.has(key))list.set(key,{kind:k,id,hero:entry.hero,series:entry.series,chapter:entry.chapter,lines:[]})
      list.get(key).lines.push(entry)
    }
    const text=[...scenes.values(),...types.values()]
    for(const r of text){
      r.english=r.lines.filter(l=>l.en).length
      r.lang=r.english?'English available':'Chinese only'
      const h=this.heroes.get(r.hero)
      r.title=r.kind==='stories'?`${r.chapter||r.series} · ${r.id}`:h?.name.split(' · ')[0]||r.series
      if(r.kind==='stories'&&data.stages[r.id])r.title+=' · '+data.stages[r.id]
      r.snippet=clean((r.lines.find(l=>l.en)?.en||r.lines[0].zh)).slice(0,180)
      r.body=norm(r.lines.map(l=>[l.id,l.en,l.zh].join(' ')).join(' '))
    }
    const scripts=data.scripts.map(r=>({...r,kind:'scripts',snippet:r.title,title:(r.chapter||r.series)+' · '+r.id,body:r.title,linked:[]}))
    const reference=refs.flatMap(kind=>(data[kind]||[]).map(r=>({...r,kind,id:String(r.id),title:r.name,series:r.type||''})))
    const models=this.db.groups.map(g=>({kind:g.kind,id:g.code,model:g,title:g.name,series:labels[g.kind],body:norm(g.match),hero:g.kind==='hero'?g.code:g.owner}))
    for(const r of data.media){
      r.id=r.path.split('/').pop().replace(/\.[^.]+$/,'')
      if(r.chapters)r.chapters=new Set(r.chapters)
    }
    this.items=[...models,...reference,...data.media,...text,...scripts]
    this.byKey=new Map()
    this.lists={all:this.items,gallery:Array(8)}
    this.byHero=new Map()
    this.scenes=new Map()
    for(const r of this.items){
      r.uid=idFor(r)
      this.byKey.set(r.uid,r)
      ;(this.lists[r.kind]||=[]).push(r)
      const h=this.heroes.get(r.hero)
      for(const code of r.people||[r.hero]){
        if(!this.heroes.has(code))continue
        if(!this.byHero.has(code))this.byHero.set(code,[])
        this.byHero.get(code).push(r)
      }
      if(r.scene){
        if(!this.scenes.has(r.scene))this.scenes.set(r.scene,[])
        this.scenes.get(r.scene).push(r)
      }
      r.search=norm([r.title,r.original,r.id,r.kind,titles[r.kind]||labels[r.kind],r.series,r.path,r.chapter,r.hero,r.scene,h?.name,r.zone,r.effect,r.slots?.flat().join(' '),r.body,r.pictureId,r.storyId,r.stories?.join(' ')].filter(Boolean).join(' '))
    }
    for(const r of data.media){
      for(const id of r.stories||[r.storyId]){
        if(!id)continue
        const script=this.byKey.get('scripts-'+id)
        if(!script)continue
        script.linked.push(r)
        script.search+=' '+norm(r.id)
        if(script.chapter){
          r.chapters ||= new Set([r.chapter].filter(Boolean))
          r.chapters.add(script.chapter)
          r.search+=' '+norm(script.chapter)
        }
      }
    }
    this.books=collectChapters(this,data)
    this.lists.chapters=[...this.books.values()]
    this.lists.sticker?.sort((a,b)=>Number(!!b.animated)-Number(!!a.animated)||byName(a,b))
    this.lists.scripts?.sort(byChapter)
    if(this.lists.stories)this.lists.stories.sort(byChapter)
    if(this.lists.video)this.lists.video.sort((a,b)=>Number(!a.path.startsWith('SofdecAsset/story/'))-Number(!b.path.startsWith('SofdecAsset/story/'))||byChapter(a,b))
    this.lists.functors?.sort(sorts.rare[1])
  }
  profile(code,container,section){
    this.load().then(()=>{
      if(!container.isConnected)return
      const related=this.byHero.get(code)||[]
      const f=related.find(r=>r.kind==='functors')
      if(section===0){
        if(!f)return
        container.innerHTML=`<h3>Signature functor</h3><a class="jump" href="${activeLink('functors',{open:f.uid})}"><span class="thumb">${f.images.length?`<img src="${preview(f.images.at(-1))}" alt="">`:icon('BookOpen')}</span><span>${esc(f.title)}<small>${esc(f.zone)} · ${f.rarity}★</small></span>${icon('ChevronRight',16)}</a>`
      }else{
        const matches=section===2?['art','sprite','expression','avatar','video','cg']:section===1?['Skill Guide']:['Character Voice','Skill Guide','scripts','sticker','video','timeline','functorArt','audio']
        const buttons=matches.map(filter=>{
          const rows=related.filter(r=>r.kind===filter||r.series===filter)
          if(!rows.length)return ''
          const kind=rows[0].kind
          const extra=filter===kind?{}:{series:filter,lang:''}
          return readLink(kind,{hero:code,...extra},(titles[filter]||filter)+' · '+rows.length)
        }).join('')
        container.innerHTML=buttons?`<h3>In the archive</h3><div class="chips">${buttons}</div>`:''
        if(section===1){
          const guide=related.filter(r=>r.series==='Skill Guide'&&r.english)
          if(guide.length)container.insertAdjacentHTML('beforeend',`<details class="guide"><summary>In-game skill guide · EN (${guide.length})</summary>${guide.map(r=>`<p>${highlight(r.lines[0].en)}</p>`).join('')}</details>`)
        }
      }
    }).catch(()=>{if(container.isConnected)container.textContent='Archive unavailable'})
  }
  sync(){
    if(!location.hash.startsWith('#archive/'))return
    const str=this.params.toString()
    history.replaceState(null,'','#archive/'+this.kind+(str?'?'+str:''))
  }
  async show(path){
    this.stopInline?.()
    const [key,search]=path.split('?')
    const kind=Object.hasOwn(titles,key)?key:'gallery'
    const route=location.hash
    const root=$('#catalog')
    const railScroll=$('.rail')?.scrollTop||0
    clearTimeout(this.timer)
    this.findRequest?.abort()
    this.lineMatches=null
    root.innerHTML='<div class="indexWait"><div class="spinner"></div> Opening the archive…</div>'
    try{await this.load()}catch(e){if(location.hash===route)root.innerHTML=`<p>${esc(e.message)}</p>`;return}
    if(location.hash!==route)return
    this.kind=kind
    document.title=titles[kind]+' · Hades'
    const p=this.params=new URLSearchParams(search)
    if(kind==='gallery')return showGallery(this,root)
    if(kind==='events')return showEvents(this,root)
    const list=kind==='chapters'?[]:this.lists[kind]||[]
    const filters=[]
    const field=(k,name,values,display=v=>v,force=false)=>{
      if(!values.length||(!force&&values.length<2))return
      filters.push(`<select aria-label="${name}" data-facet="${k}">${option('',name)}${values.map(v=>option(v,display(v),v===p.get(k))).join('')}</select>`)
    }
    const values=prop=>unique(list.map(x=>x[prop]))
    if(kind==='all')field('kind','All types',values('kind'),k=>titles[k]||labels[k])
    else{
      if(kind==='functors'){
        field('zone','Gen-zone',values('zone'))
        field('rarity','Rarity',values('rarity').reverse(),v=>v+'★')
      }
      if(kind!=='sigils')field('series',kind==='video'?'Video type':'Collection',values('series'))
      field('collection','Art series',values('collection'))
      field('chapter','Chapter',unique(list.flatMap(r=>r.chapters?[...r.chapters]:[r.chapter])))
    }
    const heroes=unique(list.flatMap(r=>r.people||[r.hero])).sort((a,b)=>collate(this.heroes.get(a)?.name||a,this.heroes.get(b)?.name||b))
    field('hero','Character',heroes,v=>this.heroes.get(v)?.name||v,true)
    if(isText(kind)&&kind!=='scripts'){
      if(!p.has('lang')&&!p.has('open')&&list.some(r=>r.english))p.set('lang','English available')
      field('lang','All languages',values('lang'))
    }
    const choices=['natural','name','reverse','id','desc']
    if(list.some(x=>x.chapter))choices.push('chapter')
    if(kind!=='all'&&list.some(x=>x.size))choices.push('size','newest')
    if(kind==='video')choices.push('duration')
    if(kind==='functors')choices.push('rare')
    const total=k=>k==='events'?'':num(this.lists[k]?.length||0)
    const nav=sections.map(([heading,links])=>`<h3>${heading}</h3>${Object.entries(links).map(([k,name])=>`<a href="#archive/${k}" class="${k===kind?'active':''}">${name}<small>${total(k)}</small></a>`).join('')}`).join('')
    root.innerHTML=`<div id="archive"><div class="rail">${nav}</div>
      <section id="shelf"><div class="crumb">HADES ${icon('ChevronRight',13)} ${esc(this.db.catalog.source.toUpperCase())} · ARCHIVE</div>
      <div class="row heading"><h1>${titles[kind]}</h1><span class="badge" id="matches"></span><div class="spacer"></div>
        <button id="mediaStars" class="icon ${p.has('fav')?'on':''}" title="Favorites">${icon('Heart')}</button>
        <button class="soft" id="mediaReset">${icon('RotateCcw',15)}Reset</button></div>
      <select aria-label="Section" id="sectionPicker">${sections.map(([group,items])=>`<optgroup label="${group}">${Object.entries(items).map(([k,t])=>option(k,k==='events'?t:t+' · '+total(k),kind===k)).join('')}</optgroup>`).join('')}</select>
      <div class="filters"><label class="search">${icon('Search')}<input id="mediaQuery" placeholder="${isText(kind)?'Search dialogue, scene or ID':kind==='all'?'Search characters, skills, dialogue and assets':'Search name, character or ID'}" type="search" value="${esc(p.get('q')||'')}"><kbd>/</kbd></label>${filters.join('')}
      <select id="sortMedia" aria-label="Sort by">${choices.map(k=>option(k,sorts[k][0],p.get('sort')===k)).join('')}</select></div>
      <div class="shelfBar"><span id="selectTools"></span><div class="spacer"></div><div class="row controls"></div></div>
      <div id="mediaGrid" class="${isText(kind)?'reader':kind==='functors'?'functors':(['sticker','avatar','item','ui','sigilArt','sigils','expression'].includes(kind)?'dense':'')}"></div>
      <div class="row controls bottom"></div></section></div>`
    $('.rail').scrollTop=railScroll
    $('.rail .active')?.scrollIntoView({block:'nearest'})
    $('#sectionPicker').onchange=e=>location.hash='#archive/'+e.target.value
    if(kind==='chapters')return showChapters(this)
    if(kind==='scripts'){
      $('#mediaQuery').placeholder='Search dialogue, scene title or ID'
      $('.shelfBar').insertAdjacentHTML('beforebegin','<p class="archiveNote">Select a scene to read. Search by phrase or line ID to jump to a passage. <span id="searchStatus"></span></p>')
    }
    if(kind==='stories')$('.shelfBar').insertAdjacentHTML('beforebegin','<p class="archiveNote">In-game dialogue excerpts grouped by stage. Choose All languages to include stages with Chinese text only. <a class="inline" href="#archive/scripts">Open story reader</a></p>')
    const change=(k,v)=>{
      if(v||k==='lang')p.set(k,v)
      else p.delete(k)
      p.delete('page')
      this.render()
    }
    $('#mediaQuery').oninput=e=>{
      this.lineMatches=null
      change('q',e.target.value)
      if(kind==='scripts')this.findLines()
    }
    $$('[data-facet]').forEach(x=>x.onchange=()=>change(x.dataset.facet,x.value))
    $('#sortMedia').onchange=e=>change('sort',e.target.value)
    $('#mediaStars').onclick=e=>change('fav',e.currentTarget.classList.toggle('on')?'1':'')
    $('#mediaReset').onclick=()=>{history.replaceState(null,'','#archive/'+kind);this.show(kind)}
    this.render()
    if(kind==='scripts'&&p.get('q'))this.findLines()
    if(p.has('open'))this.inspect(this.byKey.get(p.get('open')))
    if(kind==='all')$('#mediaQuery').focus()
  }
  findLines(){
    this.findRequest?.abort()
    clearTimeout(this.timer)
    const q=this.params.get('q')?.trim(),status=$('#searchStatus')
    if(!q||q.length>180){status.textContent='';return}
    status.textContent='Searching lines…'
    this.findRequest=new AbortController()
    const {signal}=this.findRequest
    this.timer=setTimeout(async()=>{
      try{
        const matches=await fetchData('/api/script-search?q='+encodeURIComponent(q),signal)
        if(signal.aborted)return
        this.lineMatches=new Map(matches.map(r=>[r.id,r]))
        status.textContent=matches.length+' scripts with matching lines.'
        this.render()
      }catch(e){if(!signal.aborted)status.textContent=e.message}
    },300)
  }
  render(){
    this.stopInline?.()
    const p=this.params, kind=this.kind
    const words=norm(p.get('q')).trim().split(/\s+/).filter(Boolean)
    const facets=['series','kind','hero','chapter','zone','rarity','lang','collection'].filter(k=>p.get(k))
    const result=this.result=(this.lists[kind]||[]).filter(r=>(words.every(w=>r.search.includes(w))||this.lineMatches?.has(r.id))&&
      facets.every(k=>r[k]===p.get(k)||(k==='hero'&&r.people?.includes(p.get(k)))||(k==='chapter'&&r.chapters?.has(p.get(k))))&&
      (!p.has('fav')||this.stars.has(r.uid)))
    const sort=sorts[p.get('sort')]?.[1]
    if(sort)result.sort(sort)
    else if(words.length===1){
      const priority=r=>norm(r.id)===words[0]?0:r.scene===words[0]||norm(r.title)===words[0]?1:norm(r.title).startsWith(words[0])?2:3
      result.sort((a,b)=>priority(a)-priority(b))
    }
    const pages=Math.max(1,Math.ceil(result.length/limit))
    const page=Math.min(pages,Math.max(1,parseInt(p.get('page'),10)||1))
    this.visible=result.slice((page-1)*limit,page*limit)
    this.sync()
    $('#matches').textContent=num(result.length)
    $$('.controls').forEach(box=>{
      box.innerHTML=`<button class="icon" title="Previous page" ${page===1?'disabled':''}>${icon('ArrowLeft',16)}</button><input type="number" aria-label="Page" min="1" max="${pages}" value="${page}"><small> / ${pages}</small><button class="icon" title="Next page" ${page===pages?'disabled':''}>${icon('ChevronRight',17)}</button>`
      const turn=n=>{p.set('page',String(n));this.render();$('#shelf').scrollTop=0}
      box.firstElementChild.onclick=()=>turn(page-1)
      box.lastElementChild.onclick=()=>turn(page+1)
      box.querySelector('input').onchange=e=>turn(e.target.value)
    })
    $('#mediaGrid').innerHTML=this.visible.map((r,i)=>this.card(r,i)).join('')||'<p class="empty">No results. Try fewer filters or another keyword.</p>'
    this.stopInline=observeInlineMedia($('#mediaGrid'))
    this.db.portraits.observe($('#mediaGrid'))
    $$('[data-inspect]').forEach(b=>b.onclick=()=>this.inspect(this.visible[b.dataset.inspect]))
    $$('[data-pick]').forEach(b=>b.onchange=()=>{
      const r=this.visible[b.dataset.pick]
      if(b.checked&&this.chosen.size>=64){b.checked=false;return}
      if(b.checked)this.chosen.set(r.uid,r)
      else this.chosen.delete(r.uid)
      this.toolbar()
    })
    $$('[data-fav]').forEach(b=>b.onclick=()=>{
      const uid=b.dataset.fav
      if(this.stars.has(uid))this.stars.delete(uid)
      else this.stars.add(uid)
      localStorage.agMediaStars=JSON.stringify([...this.stars])
      b.classList.toggle('starred',this.stars.has(uid))
      if(p.has('fav'))this.render()
    })
    this.toolbar()
  }
  toolbar(){
    const n=this.chosen.size
    const batch=this.visible.filter(r=>r.key)
    const pictures=[...this.chosen.values()].filter(r=>isImage(r.kind)&&!r.animated)
    const media=[...this.chosen.values()].filter(r=>['audio','video'].includes(r.kind)||r.kind==='timeline'&&r.clips)
    $('#selectTools').innerHTML=`${batch.length?`<button class="inline" id="selectPage">${batch.every(r=>this.chosen.has(r.uid))?'Deselect page':'Select page'}</button>`:''}
      ${pictures.length?`<select id="zipType" aria-label="Image format in ZIP">${option('image','PNG')}${option('jpeg','JPEG',this.zipFormat==='jpeg')}${option('original','Original .ys',this.zipFormat==='original')}</select>`:''}
      ${pictures.length===n&&n>1?`<button class="soft" id="slideshow">${icon('Clapperboard',15)}MP4</button>`:''}
      ${media.length===n&&n?`<button class="soft" id="convertSelection">${icon('Repeat',15)}Convert · ${n}</button>`:''}
      ${n?`<button class="accent" id="zipMedia">${icon('Download',16)}ZIP · ${n}</button><button class="icon" id="clearMedia" title="Clear selection">${icon('X',15)}</button>`:''}`
    if($('#selectPage'))$('#selectPage').onclick=()=>{
      const clear=batch.every(r=>this.chosen.has(r.uid))
      for(const r of batch)if(clear)this.chosen.delete(r.uid);else if(this.chosen.size<64)this.chosen.set(r.uid,r)
      this.render()
    }
    if(n){
      if($('#zipType'))$('#zipType').onchange=e=>this.zipFormat=e.target.value
      if($('#slideshow'))$('#slideshow').onclick=()=>slideshow(pictures)
      if($('#convertSelection'))$('#convertSelection').onclick=()=>converter(this.db,media)
      $('#zipMedia').onclick=e=>zip(e.currentTarget,[...this.chosen.values()].map(r=>({
        id:isImage(r.kind)&&!r.animated?(this.zipFormat||'image')+'/'+r.key:token(r),label:r.id,extension:r.path.split('.').pop()
      })),'Hades-Archive')
      $('#clearMedia').onclick=()=>{this.chosen.clear();this.render()}
    }
  }
  card(r,i){
    const hero=this.heroes.get(r.hero)
    const cover=r.images?.[0]||(isImage(r.kind)?r.preview||r.key:r.cover)
    const media=r.model?this.db.portrait(r.model):r.animated?`<img src="${esc(assetURL('/api/sticker/'+r.key))}" alt="" loading="lazy">`:cover?`<img src="${preview(cover)}" alt="" loading="lazy" decoding="async">`:''
    const flag=r.kind==='video'?'Clapperboard':r.kind==='audio'?'AudioLines':r.kind==='timeline'?'Layers':'BookOpen'
    const detail=r.kind==='functors'?r.zone+' · '+r.rarity+'★':r.kind==='sigils'?'Set '+r.id:topic(r)
    const tag=r.animated?r.frames+' frames · WebP':r.duration?time(r.duration)+' · USM':r.kind==='timeline'?r.clips+' clips':r.model?'3D':r.rarity?r.type:r.kind==='sigils'?'Sigil':r.key?cap(r):''
    const text=isText(r.kind)
    const title=r.kind==='video'&&r.chapter&&!r.storyId?r.chapter+' · '+r.id.replace('story_',''):r.title
    const inline=r.key&&(['audio','video'].includes(r.kind))&&(!hosted||r.kind!=='video'||this.movies.has(r.key))
    const player=inline?`<div class="inlineMedia">${r.kind==='video'
      ?`<video controls playsinline preload="none" aria-label="${esc(title)}" ${cover?`poster="${esc(preview(cover))}"`:''} data-source="${esc(assetURL('/api/movie/'+r.key))}"></video>`
      :`<audio controls preload="none" aria-label="${esc(title)}" data-bank="${esc(r.key)}"></audio>`}<small role="status"></small></div>`:''
    return `<article class="entry ${r.kind} ${text?'lineCard':''}">
      <button class="openEntry" data-inspect="${i}" title="${esc(r.path||title)}">
        ${text?`<span class="lineTitle"><b>${esc(title)}</b><small>${esc(r.series)} · ${r.english||r.lang==='en'?'EN':'CN'} · ${r.kind==='scripts'?r.count+' lines':r.kind==='stories'?r.lines.length+' lines':r.id}</small></span><span class="snippet">${highlight(this.lineMatches?.get(r.id)?.snippet||r.snippet)}</span>`:
        `<span class="artBox ${media?'':'noArt'}">${media||icon(flag,42)}${tag?`<code>${esc(tag)}</code>`:''}</span>
        <span class="caption"><b>${esc(title)}</b><small>${esc(this.kind==='all'?(titles[r.kind]||labels[r.kind]):detail)}${hero&&r.kind==='functors'?' · '+esc(hero.name.split(' · ')[0]):''}</small></span>`}
      </button>
      <button class="star icon ${this.stars.has(r.uid)?'starred':''}" data-fav="${esc(r.uid)}" title="Favorite">${icon('Heart',17)}</button>
      ${player}
      ${r.key?`<input type="checkbox" aria-label="Select ${esc(r.title)}" data-pick="${i}" ${this.chosen.has(r.uid)?'checked':''}>${dl(token(r),'',exportName(r))}`:''}
      </article>`
  }
  async inspect(r){
    if(!r)return
    if(r.model){location.hash='#'+(r.kind==='hero'?'profile':'view')+'/'+r.kind+'/'+r.id;return}
    const pos=this.result.indexOf(r)
    const hero=this.heroes.get(r.hero)
    const art=(r.kind==='preview'&&this.byKey.get(r.full))||r
    const heading=titles[art.kind]+'  /  '+r.title
    closePlayback()
    if(this.params.get('open')!==r.uid){
      for(const field of ['cue','track','line'])this.params.delete(field)
    }
    this.params.set('open',r.uid)
    this.sync()
    const pair=r.kind==='stories'?this.scenes.get(r.id)||[]:[this.byKey.get('stories-'+r.scene)].filter(Boolean)
    const scene=r.kind==='stories'?r.id:r.scene
    const siblings=scene?this.scenes.get(scene)||[]:[]
    const more=[...new Set([r.full&&this.byKey.get(r.full),...pair,...siblings,...(r.stories||[r.storyId]).map(k=>this.byKey.get('scripts-'+k))])].filter(x=>x&&x!==r)
    const chapters=(r.books||[]).map(label=>`<a class="inline" href="${esc(chapterLink(label))}">${icon('Library',14)} ${esc(label)}</a>`).join('')
    const linked=r.linked?.length?`<details class="linkedArt" open><summary>Scene artwork · ${r.linked.length}</summary><div class="chips">${r.linked.map(x=>`<a href="${activeLink(x.kind,{open:x.uid})}" title="${esc(x.title)}">${isImage(x.kind)?`<img loading="lazy" src="${preview(x.preview||x.key)}" alt="${esc(x.title)}">`:icon('Clapperboard')}<small>${esc(x.title)}</small></a>`).join('')}</div></details>`:''
    const detail=`<div class="detailHead"><div class="row"><small>${esc(topic(r))}</small><div class="spacer"></div>
        <button class="previous icon" title="Previous entry" ${pos<=0?'disabled':''}>${icon('ArrowLeft')}</button>
        <button class="next icon" title="Next entry" ${pos<0||pos+1>=this.result.length?'disabled':''}>${icon('ChevronRight')}</button></div>
        ${chapters?`<div class="chips">${chapters}</div>`:''}
        ${r.people?`<div class="chips">${r.people.map(code=>this.heroes.get(code)).filter(Boolean).map(heroLink).join('')}</div>`:hero?heroLink(hero):''}</div>`
    let content=''
    if(r.kind==='scripts'){
      content=`<h2 lang="${r.lang==='en'?'en':'zh'}">${esc(r.snippet)}</h2>${linked}<div class="readerTools row"><small>${r.lang==='en'?'English available':'Chinese original'} · ${r.count} lines</small><div class="spacer"></div><button id="saveText" class="soft" disabled>${icon('Download',16)}TXT</button></div><div id="transcript">Loading local script…</div>`
    }else if(isText(r.kind)){
      content=`<div class="readerTools row"><select id="langView" aria-label="Display language">
        ${r.english?option('en','English')+option('both','English + Chinese'):''}${option('zh','Chinese')}</select>
        <small>${r.english} of ${r.lines.length} in English</small><div class="spacer"></div>
        <button id="saveText" class="soft">${icon('Download',16)}TXT</button></div><div id="transcript"></div>
        <small>Local game text · BattleTips · ${esc(r.id)} · Only lines present in this cache are listed.</small>`
    }else if(isReference(r.kind)){
      const stats=[['In-game name',r.original],['Gen-zone',r.zone],['Rarity',r.rarity?r.rarity+'★':''],['ATK',r.atk],['Access Key ATK',r.keyAtk!=null?r.keyAtk+'%':null],['ID',r.id],['Type',r.type]]
      content=`<div class="refCard"><div><div class="assetArt"><img id="refImage" alt="${esc(r.name)}"></div>
        <div class="chips artwork">${r.images.map((key,i)=>`<button data-image-id="${i}" title="Artwork ${i+1}"><img src="${preview(key)}" alt=""></button>`).join('')}</div>
        <div class="chips" id="refDownloads"></div></div>
        <div><div class="bioGrid">${stats.filter(([,v])=>v!==null&&v!==undefined&&v!=='').map(([k,v])=>`<div><small>${k}</small><b>${esc(v)}</b></div>`).join('')}</div>
        <h3>${r.kind==='functors'?'Effect highlights · Tier 1':'Set effect'}</h3><p>${esc(r.effect)}</p>
        ${r.slots?`<h3>Sigil positions</h3>${r.slots.map((pair,i)=>`<div class="slot"><code>0${i+1}</code><span>${esc(pair.join(' · '))}</span></div>`).join('')}`:''}
        ${r.source?`<a class="source" href="${esc(r.source)}" rel="noopener noreferrer" target="_blank">Reference ${icon('ExternalLink',14)}</a>`:''}</div></div>`
    }else if(r.animated){
      content=`<div class="assetArt stickerArt"><img id="originalArt" src="${esc(assetURL('/api/sticker/'+r.key))}" alt="${esc(r.title)}"></div>
        <div class="chips"><span>${r.frames} frames · ${r.duration} s</span><div class="spacer"></div>
        <button id="stillSticker" class="soft">Still frame</button>
        ${dl('original/'+r.key,'Bundle .ys').replace('class="accent"','class="soft"')}${dl(token(r),'Animated WebP',filename(r))}</div>
        <details><summary>Animation frames</summary><div class="chips artwork">${r.frameKeys.map((key,i)=>`<a href="${esc(linkURL('image/'+key))}" data-download="image/${key}" download="${esc(r.id)}-${i+1}.png" title="${r.delays[i]} ms · PNG"><img src="${preview(key)}" alt="Frame ${i+1}"></a>`).join('')}</div></details>`
    }else{
      const meta=r.kind==='video'?[r.codec,r.width&&r.width+' × '+r.height,r.fps&&r.fps+' fps',r.duration&&time(r.duration),r.audioTracks!=null?r.audioTracks+' audio tracks':'']:r.kind==='timeline'?[r.clips+' animation clips']:[]
      content=`${isImage(r.kind)?`<div class="assetArt"><img id="originalArt" src="${esc(assetURL('/api/picture/'+art.key))}" alt="${esc(r.title)}"></div>`:
        r.kind==='audio'?`<div id="audioPanel"></div>`:
        r.kind==='video'?`<div class="videoCover">${r.cover?`<img src="${preview(r.cover)}" alt="Related character art">`:icon('Clapperboard',46)}<div><h2>${esc(r.id)}</h2><p>${esc(meta.filter(Boolean).join(' · '))}</p><small>CRI Sofdec · ${esc(r.sourceKind)}${r.cover?' · Related character art':''}</small></div></div>
        <div id="moviePanel"></div>${r.audioTracks?'<div id="audioPanel"></div>':''} `:`<p>Unity timeline · ${meta[0]} · Scene data for the game engine</p>`}
        <p class="path">${esc(art.path)}</p><div class="chips"><small id="assetSize">${art.onDemand?'Loading full art':'Source'} · ${bytes(art.size)}</small><div class="spacer"></div>${isImage(r.kind)?(dl('original/'+art.key,'Bundle .ys')+dl('jpeg/'+art.key,'JPEG')+(art!==r?dl('image/'+r.key,'Thumbnail',r.id+'-thumb.png'):'')).replaceAll('class="accent"','class="soft"'):''}${r.kind==='video'?`${dl('original/'+r.key,'Original USM',filename(r)).replace('class="accent"','class="soft"')}${dl('movie/'+r.key,'Download MP4',r.id+'.mp4')}`:r.kind==='audio'?`<a id="primaryMediaDownload" class="accent" hidden>${icon('Download',16)}Download WAV</a>${dl('original/'+r.key,'Original '+cap(r),filename(r)).replace('class="accent"','class="soft"')}`:r.kind==='timeline'?`${dl('original/'+r.key,'Original .ys',filename(r)).replace('class="accent"','class="soft"')}${dl('timeline/'+r.key,'Download JSON',r.id+'.json')}`:dl(token(art),'Download '+cap(art),filename(art))}
        ${r.awbKey?dl('original/'+r.awbKey,'Download AWB',r.id+'.awb'):''}</div>`
    }
    modal(heading,`<div id="assetDetails">${detail}${content}${more.length?`<h3>Related entries</h3><div class="chips">${more.map(x=>readLink(x.kind,{open:x.uid},titles[x.kind]+' · '+x.title)).join('')}</div>`:''}</div>`)
    $('.previous').onclick=()=>this.inspect(this.result[pos-1])
    $('.next').onclick=()=>this.inspect(this.result[pos+1])
    if(['audio','video'].includes(r.kind))playback(this,r)
    if(r.kind==='timeline'&&r.clips){
      const button=document.createElement('button')
      button.className='soft'
      button.innerHTML=icon('Repeat',16)+'Convert clips'
      $('#assetSize').after(button)
      button.onclick=()=>converter(this.db,[r])
    }
    const image=$('#originalArt')
    if(image){
      if(r.animated){
        $('#stillSticker').onclick=e=>{
          const paused=e.target.textContent==='Still frame'
          image.src=assetURL(paused?'/api/picture/'+r.cover:'/api/sticker/'+r.key)
          e.target.textContent=paused?'Play':'Still frame'
        }
      }else{
        image.onload=()=>{if(image.isConnected)$('#assetSize').textContent=image.naturalWidth+' × '+image.naturalHeight+' px · Source '+bytes(art.size)}
        image.onerror=()=>{
          if(!image.isConnected)return
          image.onload=image.onerror=null
          const thumb=art.preview||(art!==r?r.key:null)
          $('#assetSize').textContent='Full image unavailable.'+(thumb?' Showing thumbnail.':'')
          if(thumb)image.src=assetURL('/api/picture/'+thumb)
          else image.hidden=true
        }
      }
      image.onclick=()=>image.parentElement.classList.toggle('zoom')
    }
    if(isReference(r.kind)){
      const change=i=>{
        $('#refImage').src=assetURL('/api/picture/'+r.images[i])
        $$('[data-image-id]').forEach((b,j)=>b.classList.toggle('on',j===i))
        $('#refDownloads').innerHTML=dl('image/'+r.images[i],'PNG')+dl('jpeg/'+r.images[i],'JPEG').replace('class="accent"','class="soft"')+(r.images.length>1?`<button class="soft" id="allArt">${icon('Download',15)}All art · ZIP</button>`:'')
        if($('#allArt'))$('#allArt').onclick=e=>zip(e.currentTarget,r.images.map(key=>({id:'image/'+key})),r.name)
      }
      $$('[data-image-id]').forEach((b,i)=>b.onclick=()=>change(i))
      if(r.images.length)change(0)
      else $('#refImage').parentElement.hidden=true
    }
    if(r.kind==='scripts'){
      const box=$('#transcript')
      try{
        const lines=await fetchData('/api/script/'+r.id)
        if(!box.isConnected)return
        const at=this.lineMatches?.get(r.id)?.line
        box.innerHTML=lines.map(l=>{
          const voice=this.heroes.get(l.hero)
          return `<div class="speech ${l.id===at?'hit':''}"><code>${esc(l.id)}</code><div>${voice?heroLink(voice):''}<p lang="${l.en?'en':'zh'}">${l.speaker?`<strong>${esc(l.speaker)}</strong> `:''}${esc(clean(l.en||l.zh))}</p></div></div>`
        }).join('')
        $('#saveText').disabled=false
        $('#saveText').onclick=()=>download(new Blob([lines.map(l=>[l.id,l.speaker,clean(l.en||l.zh)].filter(Boolean).join('  ')).join('\n\n')],{type:'text/plain;charset=utf-8'}),'Hades-story-'+r.id+'.txt')
        box.querySelector('.hit')?.scrollIntoView({block:'center'})
        mountReader(this,r,lines)
      }catch(e){box.textContent=e.message}
    }else if(isText(r.kind)){
      const refresh=()=>{
        const language=$('#langView').value
        const lines=r.lines.map(l=>[l.id,...(language==='zh'?[]:[l.en||'']),...(language==='en'?[]:[l.zh])])
        $('#transcript').innerHTML=lines.map(([id,...text])=>`<div class="speech"><code>${esc(id)}</code><div>${text.map(line=>line?`<p>${highlight(line)}</p>`:'<small>English unavailable</small>').join('')}</div></div>`).join('')
        $('#saveText').onclick=()=>download(new Blob([lines.map(line=>line.map(clean).join('\n')).join('\n\n')],{type:'text/plain;charset=utf-8'}),'Hades-'+r.id+'.txt')
      }
      $('#langView').onchange=refresh
      refresh()
      if(r.kind==='stories')mountReader(this,r,r.lines)
    }
  }
}
