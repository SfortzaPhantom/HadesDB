import {$,esc,num,icon,norm,option,modal,download} from './ui.js'
import {chapterLink} from './chapters.js'
import {assetURL,fetchData,linkURL} from './source.js'
import './events.css'

const image=(key,thumb=true)=>esc(assetURL('/api/picture/'+key+(thumb?'?preview=1':'')))
const badge=(n,name)=>n?`<span>${num(n)} ${name}${n===1?'':'s'}</span>`:''
const counts=r=>[badge(r.scenes.length,'scene'),badge(r.stages.length,'stage'),badge(r.rewards.length,'reward'),
  badge(r.images.length,'image')].filter(Boolean).join('')||'<span>Activity details</span>'
const plot=r=>r.scenes.length||r.chapters.length
const link=(id,p)=>{
  const params=new URLSearchParams(p)
  for(const name of ['id','open','track','cue','line'])params.delete(name)
  if(id)params.set('id',id)
  return '#archive/events'+(params.size?'?'+params:'')
}
const art=(key,title='')=>key?`<img loading="lazy" decoding="async" src="${image(key)}" alt="${esc(title)}">`:icon('CalendarDays',40)
const byID=(a,b)=>Number(b.id)-Number(a.id)
const choice=(id,label,p,field)=>option(id,label,p.get(field)===id)

function collect(a,data){
  const catalog=new Map()
  for(const event of data){
    const row={images:[],scenes:[],chapters:[],stages:[],children:[],parents:[],rewards:[],missions:[],...event}
    const books=row.chapters.map(label=>a.books.get(label)).filter(Boolean)
    const cover=books.find(book=>book.cover)?.cover
    row.cover||=cover||row.images[0]||row.stages.find(s=>s.cover)?.cover
    row.search=norm([row.id,row.title,row.original,row.group,row.version,row.detail,...row.chapters,
      ...books.map(b=>b.title),...[...row.scenes,...row.stages,...row.children,...row.rewards,...row.missions].map(s=>s.id+' '+s.title)
    ].join(' '))
    catalog.set(row.id,row)
  }
  return catalog
}

function directory(a,root,catalog){
  const p=a.params,rows=[...catalog.values()]
  const kinds=[...new Set(rows.map(r=>r.kind))]
  const themes=new Map(rows.filter(r=>r.theme&&r.theme!=='0').map(r=>[r.theme,r.group]))
  const filters={story:['With story',plot],art:['With artwork',r=>r.images.length],stage:['With stages',r=>r.stages.length],reward:['With rewards',r=>r.rewards.length],missions:['With missions',r=>r.missions.length]}
  root.innerHTML=`<section class="eventLibrary">
    <div class="gHeading"><h1>Events</h1><span class="badge" id="matches"></span><div class="spacer"></div>
      <a class="soft" href="#archive/event">${icon('Images',16)}Event artwork</a>
      <a class="soft" href="#archive/chapters?series=Event+Story">${icon('Library',16)}Event chapters</a></div>
    <div class="filters">
      <label class="search">${icon('Search',18)}<input id="mediaQuery" type="search" value="${esc(p.get('q'))}" aria-label="Search events" placeholder="Search events, stories, rewards or ID"><kbd>/</kbd></label>
      <select aria-label="Event type" id="eventKind">${option('','All types')}${kinds.map(k=>choice(k,k,p,'kind')).join('')}</select>
      <select aria-label="Theme" id="eventTheme">${option('','All themes')}${[...themes].map(([id,name])=>choice(id,name,p,'theme')).join('')}</select>
      <select aria-label="Content" id="eventContent">${option('','All content')}${Object.entries(filters).map(([id,[label]])=>choice(id,label,p,'content')).join('')}</select>
      <select aria-label="Sort events" id="eventSort">${option('','Default order')}${choice('name','Name A–Z',p,'sort')}${choice('id','ID ↓',p,'sort')}</select>
      <button class="icon" title="Reset" id="resetEvents">${icon('RotateCcw',17)}</button>
    </div><div class="eventGrid"></div></section>`
  const grid=root.querySelector('.eventGrid')
  function draw(){
    const filtersByField={q:$('#mediaQuery'),kind:$('#eventKind'),theme:$('#eventTheme'),content:$('#eventContent'),sort:$('#eventSort')}
    for(const [key,input] of Object.entries(filtersByField)){
      const value=input.value.trim()
      if(value)p.set(key,value)
      else p.delete(key)
    }
    const query=norm(p.get('q')).split(/\s+/).filter(Boolean)
    const f=filters[p.get('content')]?.[1]
    const results=rows.filter(row=>query.every(q=>row.search.includes(q))&&(!f||f(row))&&
      ['kind','theme'].every(k=>!p.has(k)||p.get(k)===row[k]))
    if(p.get('sort')==='name')results.sort((x,y)=>x.title.localeCompare(y.title))
    if(p.get('sort')==='id')results.sort(byID)
    $('#matches').textContent=num(results.length)
    a.sync()
    grid.innerHTML=results.map(r=>`<a class="eventTile" href="${esc(link(r.id,p))}">
        <div class="eventCover">${art(r.cover)}<small>${esc(r.kind)}</small></div>
        <div class="eventInfo"><div class="eventMeta">${esc(r.version||r.group)} <code>${esc(r.id)}</code></div>
          <b>${esc(r.title)}</b><div class="eventCounts">${counts(r)}</div></div>
      </a>`).join('')||`<p>${rows.length?'No matches. Try another name or clear the filters.':'No event records in this collection. Check the game files or open Event artwork.'}</p>`
    grid.querySelectorAll('a').forEach(el=>el.onclick=()=>{a.eventScroll=root.scrollTop})
  }
  $('#mediaQuery').oninput=$('#eventKind').onchange=$('#eventTheme').onchange=$('#eventContent').onchange=$('#eventSort').onchange=draw
  $('#resetEvents').onclick=()=>{a.eventScroll=0;history.replaceState(null,'','#archive/events');a.show('events')}
  draw()
  root.scrollTop=a.eventScroll||0
}

function eventDetails(a,root,catalog,r){
  const p=a.params
  const children=new Map(r.children.map(row=>[row.id,row.title]))
  for(const item of catalog.values())if(item.parents.includes(r.id))children.set(item.id,item.title)
  const parents=r.parents.map(id=>catalog.get(id)).filter(Boolean)
  const items=[]
  const group=(title,body,n)=>body?`<section class="eventBlock"><h2 class="groupHeading">${esc(title)}<small>${num(n)}</small></h2>${body}</section>`:''
  const scenes=r.scenes.map(s=>{
    const ref=a.byKey.get('scripts-'+s.id)||a.byKey.get(s.video)
    const picture=ref?.linked?.find(x=>['bg','cg'].includes(x.kind))
    const id=ref?items.push(ref)-1:-1
    return `<button class="sceneRow" data-event-row="${id}" ${ref?'':'disabled'}>
      <span class="sceneIcon">${picture?art(picture.preview||picture.key):icon(s.video?'Clapperboard':'BookOpen')}</span>
      <span><b>${esc(s.title||ref?.snippet||s.id)}</b>${s.detail?'<small>'+esc(s.detail)+'</small>':''}
      <small>${ref?.count?ref.count+' lines':ref?'Cutscene':'Scene unavailable'}</small></span><code>${esc(s.id)}</code>${icon('ChevronRight',16)}</button>`
  }).join('')
  const stages=r.stages.map(s=>{
    const battle=a.byKey.get('stories-'+s.id)
    return `<div class="eventStage">${s.cover?art(s.cover):''}
      <div><small>${esc(s.id)}</small><b>${esc(s.title)}</b>${s.detail?'<p>'+esc(s.detail)+'</p>':''}
      ${battle?`<button class="inline" data-event-row="${items.push(battle)-1}">Read battle dialogue ${icon('ChevronRight',14)}</button>`:''}</div></div>`
  }).join('')
  const entries=r.rewards.map(x=>`<div class="eventReward">
    ${x.cover?art(x.cover):icon('Star',24)}<div><b>${esc(x.title||x.id)}</b><small>${esc(x.id)}${x.permanent?' · Permanent':''}</small></div></div>`).join('')
  const tasks=r.missions.map(m=>`<div><b>${esc(m.title||m.id)}</b>
    ${m.detail&&m.detail!==m.title?'<p>'+esc(m.detail)+'</p>':''}
    <small>${esc(m.rewards.map(x=>[x.title||x.id,x.amount].join(' × ')).join(' · '))}</small></div>`).join('')
  const browse=(id,title)=>catalog.has(id)?`<a class="soft" href="${esc(link(id,p))}">${esc(title)} ${icon('ChevronRight',14)}</a>`:`<span>${esc(title)}</span>`
  const images=r.images.map((key,i)=>`<button data-event-image="${i}" aria-label="Artwork ${i+1}">${art(key)}</button>`).join('')
  document.title=r.title+' · Events · Hades'
  root.innerHTML=`<section class="eventLibrary"><div class="row eventTop">
    <a class="inline" href="${esc(link('',p))}">${icon('ArrowLeft',16)}All events</a>
    <div class="spacer"></div><button class="soft" id="eventData">${icon('Download',16)}Event JSON</button></div>
    <div class="eventHero">${r.cover?`<img src="${image(r.cover,false)}" alt="">`:''}
      <div class="eventLead"><div class="crumb">${esc([r.group,r.version,r.kind,r.id].filter(Boolean).join(' · '))}</div>
        <h1>${esc(r.title)}</h1>${r.original&&r.original!==r.title?'<small>'+esc(r.original)+'</small>':''}
        <div class="eventCounts">${counts(r)}</div>
        <div class="chips">${items.length?`<button class="accent" data-event-row="0">${icon('Play',16)}Read story</button>`:''}
        ${r.chapters.filter(label=>a.books.has(label)).map(label=>`<a class="soft" href="${esc(chapterLink(label))}">${icon('Library',16)}${esc(a.books.get(label).title||label)}</a>`).join('')}</div>
      </div></div>
    ${r.detail&&!r.scenes.some(s=>s.detail===r.detail)?'<p class="eventDescription">'+esc(r.detail)+'</p>':''}
    ${group('Story',scenes,r.scenes.length)}
    ${group('Stages',stages&&'<div class="eventStages">'+stages+'</div>',r.stages.length)}
    ${group('Artwork',images&&'<div class="eventImages">'+images+'</div>',r.images.length)}
    ${group('Rewards',entries&&'<div class="eventRewards">'+entries+'</div>',r.rewards.length)}
    ${tasks?`<details class="eventTasks"><summary class="groupHeading">Missions <small>${r.missions.length}</small></summary>${tasks}</details>`:''}
    ${group('Activities',children.size?'<div class="chips">'+[...children].map(pair=>browse(...pair)).join('')+'</div>':'',children.size)}
    ${group('Part of',parents.length?'<div class="chips">'+parents.map(row=>browse(row.id,row.title)).join('')+'</div>':'',parents.length)}
    </section>`
  root.scrollTop=0
  a.result=items
  root.querySelectorAll('[data-event-row]').forEach(b=>b.onclick=()=>a.inspect(items[b.dataset.eventRow]))
  $('#eventData').onclick=()=>{
    const {search,...record}=r
    download(new Blob([JSON.stringify(record,null,2)],{type:'application/json'}),'Hades-event-'+r.id+'.json')
  }
  function preview(i){
    const key=r.images[i]
    if(!key)return
    modal(r.title,`<div id="assetDetails"><div class="assetArt"><img src="${image(key,false)}" alt="Artwork ${i+1}"></div>
      <div class="chips"><button class="icon previous" ${i===0?'disabled':''}>${icon('ArrowLeft')}</button>
      <code>${i+1} / ${r.images.length}</code><button class="icon next" ${i===r.images.length-1?'disabled':''}>${icon('ChevronRight')}</button>
      <div class="spacer"></div><a class="accent" data-download="image/${esc(key)}" href="${esc(linkURL('image/'+key))}" download="${esc(key)}.png">${icon('Download',16)}PNG</a></div></div>`)
    $('#assetDetails .previous').onclick=()=>preview(i-1)
    $('#assetDetails .next').onclick=()=>preview(i+1)
  }
  root.querySelectorAll('[data-event-image]').forEach(b=>b.onclick=()=>preview(Number(b.dataset.eventImage)))
  if(p.has('open'))a.inspect(items.find(x=>x.uid===p.get('open')))
}

export async function showEvents(a,root){
  const route=location.hash
  try{
    if(!a.events)a.events=collect(a,await fetchData('/api/events'))
    if(route!==location.hash)return
    const row=a.events.get(a.params.get('id'))
    if(row)return eventDetails(a,root,a.events,row)
    directory(a,root,a.events)
  }catch(error){
    if(route===location.hash)root.innerHTML=`<div class="eventLibrary"><h1>Events</h1><p>${esc(error.message)}</p>
      <a class="soft" href="#archive/chapters?series=Event+Story">Event chapters</a> <a class="soft" href="#archive/event">Event artwork</a></div>`
  }
}
