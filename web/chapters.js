import {$,esc,icon,num,collate,norm,option} from './ui.js'
import {assetURL} from './source.js'
import {currentScene,readPosition} from './reader.js'

const kinds={scripts:'Story scenes',video:'Cutscenes',stories:'Battle dialogue',timeline:'Scene timelines',cg:'CGs',bg:'Backgrounds',stage:'Chapter & stage art',loading:'Story items'}
const order=(a,b)=>(a.order??Infinity)-(b.order??Infinity)||collate(a.storyId||a.id,b.storyId||b.id)
const picture=key=>esc(assetURL('/api/picture/'+key+'?preview=1'))
export const chapterLink=label=>'#archive/chapters?'+new URLSearchParams({book:label})

export function collectChapters(archive,data){
  const books=new Map()
  const byStage=new Map()
  function getBook(label,hero){
    if(!books.has(label)){
      const meta=data.chapters[label]||{}
      const series=label.startsWith('Legacy chapter ')?'Legacy':
        label.startsWith('Chapter ')?'Main Story':label.startsWith('Character ')?'Character Story':
        /^(Event|Activity) /.test(label)?'Event Story':'Other stories'
      const title=meta.title||(series==='Character Story'&&archive.heroes.get(hero)?.name)||label
      books.set(label,{...meta,label,title,series,items:[],groups:new Map(),stages:(meta.stageList||[]).map(x=>({...x,title:data.stages[x.id]}))})
    }
    return books.get(label)
  }
  for(const [label,meta] of Object.entries(data.chapters)){
    if(meta.readings?.length||meta.stageList?.length)getBook(label,meta.hero)
    for(const stage of meta.stageList||[])byStage.set(stage.id,label)
  }
  for(const entry of archive.lists.stories||[])if(entry.chapter)byStage.set(entry.id,entry.chapter)
  for(const entry of archive.items){
    if(!kinds[entry.kind])continue
    for(const stage of entry.stages||[]){
      const label=byStage.get(stage)
      if(!label)continue
      entry.chapters ||= new Set()
      entry.chapters.add(label)
    }
    const labels=new Set(entry.chapters||[])
    if(entry.chapter)labels.add(entry.chapter)
    if(!labels.size){
      if(entry.series==='Character Story'&&entry.hero)labels.add('Character '+entry.hero)
      else if(entry.kind==='scripts')labels.add(entry.series)
      else if(entry.kind==='video'&&entry.path.startsWith('SofdecAsset/story/'))labels.add('Other cutscenes')
      else if(entry.kind==='stories')labels.add(entry.series)
    }
    for(const label of labels){
      const book=getBook(label,entry.hero)
      book.items.push(entry)
      if(!book.groups.has(entry.kind))book.groups.set(entry.kind,[])
      book.groups.get(entry.kind).push(entry)
      entry.books ||= []
      entry.books.push(label)
      entry.search+=' '+norm([book.title,label,entry.summary,entry.activity,entry.relation].join(' '))
    }
  }
  for(const book of books.values()){
    const images=book.groups.get('cg')||book.groups.get('bg')
    book.cover ||= images?.[0]?.preview||images?.[0]?.key
    book.items.sort(order)
    book.information=norm([book.label,book.title,book.id,book.subtitle,book.quote,book.forms?.join(' '),
      ...book.stages.map(x=>[x.title,x.id,x.summary].join(' ')),...(book.readings||[]).map(x=>x.title+' '+x.text)].join(' '))
    book.search=norm([book.information,...book.items.map(r=>[r.id,r.snippet,r.title,r.activity].join(' '))].join(' '))
  }
  const rank=['Main Story','Event Story','Character Story','Legacy','Other stories']
  return new Map([...books].sort(([,a],[,b])=>rank.indexOf(a.series)-rank.indexOf(b.series)||
    (a.series==='Character Story'?collate(a.title,b.title):collate(a.label,b.label))))
}

function tiles(books){
  return books.map(book=>{
    const counts=['scripts','video','stories','cg','bg'].flatMap(kind=>{
      const n=book.groups.get(kind)?.length
      if(!n)return []
      const title=kind==='cg'?'CGs':kinds[kind].toLowerCase()
      return [n+' '+(n===1?title.replace(/s$/,''):title)]
    })
    if(book.readings?.length)counts.push(book.readings.length+' records')
    if(book.stages.length)counts.push(book.stages.length+' stages')
    return `<a class="book ${book.hero?'characterBook':''}" href="${esc(chapterLink(book.label))}">
      <div class="bookCover">${book.cover?`<img loading="lazy" src="${picture(book.cover)}" alt="">`:icon('BookOpen',36)}</div>
      <span class="bookTitle"><small>${esc(book.label)}</small><b>${esc(book.title===book.label?book.series:book.title)}</b>
      <span>${esc(counts.join(' · ')||num(book.items.length)+' entries')}</span></span></a>`
  }).join('')
}

function sceneRow(r,i){
  const image=['cg','bg','stage','loading'].includes(r.kind)
  const art=image?r:r.linked?.find(x=>x.kind==='bg')||r.linked?.find(x=>x.kind==='cg')
  const title=r.kind==='scripts'?r.snippet:r.title
  const subtitle=[r.kind==='stories'?r.lines.length+' lines':r.count?r.count+' lines':'',r.scene?'Stage '+r.scene:'',r.relation].filter(Boolean).join(' · ')
  const symbol={video:'Clapperboard',timeline:'Layers',stories:'BookOpen'}[r.kind]||'BookOpen'
  return `<button class="sceneRow" data-row="${i}"><span class="sceneIcon">${art?`<img loading="lazy" src="${picture(art.preview||art.key)}" alt="">`:icon(symbol)}</span>
    <span><small>${kinds[r.kind]}${subtitle?' · '+esc(subtitle):''}</small><b>${esc(title)}</b></span>
    <code>${esc(r.storyId||r.id)}</code>${icon('ChevronRight',16)}</button>
    ${r.summary?`<details class="sceneSummary"><summary>Synopsis</summary><p>${esc(r.summary)}</p></details>`:''}`
}

function readingBanner(archive,book){
  const entry=currentScene(archive,book)||book.items.find(row=>row.kind==='scripts')||book.groups.get('stories')?.[0]
  if(!entry)return ''
  const position=readPosition(archive,entry)
  const art=entry.linked?.find(row=>row.kind==='bg')?.key||book.cover
  const title=entry.kind==='scripts'?entry.snippet:entry.title
  return `<button id="readingBanner">
    ${art?`<img alt="" src="${esc(assetURL('/api/picture/'+art))}">`:''}
    <span><small>${position?'CONTINUE READING':'START READING'}</small><b>${esc(title)}</b></span>
    ${icon('Play',25)}</button>`
}

function storyNotes(archive,book){
  const profile=code=>archive.heroes.get(code)?.name
  const links=(book.forms||[]).filter(profile).map(code=>
    `<a class="inline" href="#profile/hero/${esc(code)}">${esc(profile(code))} ${icon('ArrowUpRight',14)}</a>`)
  const records=(book.readings||[]).map(x=>`
    <details class="storyNote"><summary>${esc(x.title)} ${profile(x.hero)?`<small>${esc(profile(x.hero))}</small>`:''}</summary>
    <p>${esc(x.text)}</p></details>`).join('')
  const info=[book.subtitle!==book.label?book.subtitle:'',book.recommended?'Suggested reading order · '+book.recommended:'',
    book.activity?'Activity '+book.activity:''].filter(Boolean)
  return `${info.length?`<p class="archiveNote">${esc(info.join('  /  '))}</p>`:''}
    ${links.length?`<div class="chips">${links.join('')}</div>`:''}
    ${book.quote?`<p class="storyQuote">${esc(book.quote)}</p>`:''}
    ${records?`<h2 class="groupHeading">Character records <small>${book.readings.length}</small></h2>${records}`:''}
    ${book.stages.length?`<details class="storyNote stageNotes"><summary>Stages · ${book.stages.length}</summary>
      ${book.stages.map(x=>{
        const dialogue=archive.byKey.get('stories-'+x.id)
        const label=esc(x.title||'Stage '+x.id)
        return `<div><code>${esc(x.id)}</code> ${dialogue?`<a class="inline" href="#archive/stories?open=${esc(dialogue.uid)}">${label} ${icon('BookOpen',14)}</a>`:label}
          ${x.summary?`<p>${esc(x.summary)}</p>`:''}</div>`
      }).join('')}</details>`:''}`
}

export function showChapters(archive){
  const p=archive.params, books=archive.books
  const current=books.get(p.get('book'))
  const shelf=$('#shelf')
  const all=[...books.values()]
  const selector=$('#sectionPicker')
  const nav=current?`<a class="inline" href="#archive/chapters">${icon('ArrowLeft',16)}All chapters</a>`:''
  const title=current?[current.label,current.title!==current.label?current.title:''].filter(Boolean).join(' · '):'Story chapters'
  const series=new Set(all.map(book=>book.series))
  const choices=current?Object.keys(kinds).filter(k=>current.groups.has(k)):[...series]
  const filter=current?'kind':'series'
  document.title=title+' · Hades'
  shelf.innerHTML=`<div class="crumb row">${nav||'HADES / STORY'}<div class="spacer"></div><a class="inline" href="#archive/events">Events ${icon('ArrowUpRight',15)}</a></div><div class="row heading"><h1>${esc(title)}</h1><span class="badge" id="matches"></span></div>
    <div class="filters"><label class="search">${icon('Search')}<input id="mediaQuery" placeholder="${current?'Search this chapter':'Search chapter, title or scene ID'}" type="search" value="${esc(p.get('q')||'')}"><kbd>/</kbd></label>
    <select aria-label="${current?'Content':'Series'}" id="bookFilter">${option('',current?'All content':'All series')}${choices.map(k=>option(k,current?kinds[k]+' · '+current.groups.get(k).length:k,p.get(filter)===k)).join('')}</select>
    ${current?`<select id="bookJump" aria-label="Chapter">${all.map(b=>option(b.label,b.label+(b.title===b.label?'':' · '+b.title),current===b)).join('')}</select>`:''}</div>
    <div id="bookResults"></div>`
  shelf.querySelector('.filters').before(selector)
  const result=$('#bookResults')
  function draw(){
    const term=norm($('#mediaQuery').value.trim()),type=$('#bookFilter').value
    for(const [key,value] of [['q',term],[filter,type]])if(value)p.set(key,value);else p.delete(key)
    archive.sync()
    const matches=(current?current.items:all).filter(x=>(!type||x[filter]===type)&&x.search.includes(term))
    const showNotes=current&&!type&&(!term||current.information.includes(term))
    $('#matches').textContent=num(matches.length+(showNotes?(current.readings?.length||0)+current.stages.length:0))
    if(!matches.length&&!showNotes){
      result.innerHTML=books.size?'<p>No matching entries.</p>':'<p>This installation has no indexed chapters. <a class="inline" href="#archive/video">Browse cutscenes</a></p>'
      return
    }
    if(!current){
      result.innerHTML=[...series].map(s=>{
        const group=matches.filter(b=>b.series===s)
        return group.length?`<h2 class="groupHeading">${esc(s)} <small>${group.length}</small></h2><div class="bookGrid">${tiles(group)}</div>`:''
      }).join('')
      return
    }
    const groups=new Map()
    for(const row of matches){
      const label=['scripts','video'].includes(row.kind)?'Story sequence':kinds[row.kind]
      if(!groups.has(label))groups.set(label,[])
      groups.get(label).push(row)
    }
    archive.result=[]
    result.innerHTML=(!term&&!type?readingBanner(archive,current):'')+(showNotes?storyNotes(archive,current):'')+[...groups].map(([label,rows])=>{
      const line=rows.map(row=>sceneRow(row,archive.result.push(row)-1)).join('')
      return `<h2 class="groupHeading">${label} <small>${rows.length}</small></h2>${line}`
    }).join('')
    const launch=$('#readingBanner')
    if(launch)launch.onclick=()=>archive.inspect(currentScene(archive,current)||current.items.find(x=>x.kind==='scripts')||current.groups.get('stories')[0])
    result.querySelectorAll('[data-row]').forEach(button=>button.onclick=()=>archive.inspect(archive.result[button.dataset.row]))
  }
  $('#mediaQuery').oninput=$('#bookFilter').onchange=draw
  if(current)$('#bookJump').onchange=e=>location.hash=chapterLink(e.target.value)
  draw()
  if(current){
    const refresh=()=>{
      if(!result.isConnected)return $('#modal').removeEventListener('close',refresh)
      const banner=$('#readingBanner')
      if(banner)draw()
    }
    const events=new AbortController()
    window.addEventListener('hashchange',()=>events.abort(),{once:true})
    $('#modal').addEventListener('close',refresh,{signal:events.signal})
  }
  if(current&&p.has('open'))archive.inspect(current.items.find(r=>r.uid===p.get('open')))
}
