import {$,esc,icon,num,norm,option,modal} from './ui.js'
import {assetURL,linkURL} from './source.js'
import './gallery.css'

const sections = {
  hero: ['Modifier Dossier','Users','#catalog/hero'],
  opponents: ['Opponent Intel','Skull'],
  sigils: ['Sigil','Layers','#archive/sigils'],
  story: ['Story','BookOpen','#archive/chapters'],
  music: ['Music Dossier','Play'],
  functors: ['Functor','Star','#archive/functors'],
  world: ['Worldview','Library'],
  illustrations: ['Illustrations','Images']
}
const more = {
  opponents: ['Enemy models','#catalog/monster'],
  music: ['Sound banks','#archive/audio'],
  world: ['Story chapters','#archive/chapters'],
  illustrations: ['Artwork archive','#archive/cg']
}
const link = (kind,params) => '#archive/'+kind+'?'+new URLSearchParams(params)
const picture = (key,preview=false) => esc(assetURL('/api/picture/'+key+(preview?'?preview=1':'')))
const pageSize = 24
const entryID = r => (r.source==='Records'?'record-':'')+r.id
const title = (r,section) => r.title || r.stem || r.cue || (section==='opponents'?'Opponent ':'Entry ')+r.id
const panel = (name,href) => `<a class="soft" href="${esc(href)}">${esc(name)} ${icon('ArrowUpRight',15)}</a>`
const text = s => s?`<p>${esc(s)}</p>`:''
const arrows = (pos,len) => `<div class="gArrows">
  <button class="previous icon" aria-label="Previous entry" ${pos<=0?'disabled':''}>${icon('ArrowLeft')}</button>
  <code>${num(pos+1)} / ${num(len)}</code>
  <button class="next icon" aria-label="Next entry" ${pos+1>=len?'disabled':''}>${icon('ChevronRight')}</button></div>`

function landing(a,root){
  const covers=a.gallery.covers||{}
  const count={hero:a.heroes.size,story:a.books.size}
  const tiles=Object.entries(sections).map(([id,[label,symbol,url]])=>{
    const n=count[id]??a.gallery[id]?.length??a.lists[id]?.length
    return `<a class="gTile" data-section="${id}" href="${esc(url||link('gallery',{section:id}))}">
      ${covers[id]?`<img src="${picture(covers[id])}" alt="">`:icon(symbol,52)}
      ${n?`<small>${num(n)}</small>`:''}<span>${label}</span>
      </a>`
  }).join('')
  root.innerHTML=`<section class="gLanding">
    ${covers.background?`<img class="gBackdrop" src="${picture(covers.background)}" alt="">`:''}
    <div class="gHome"><div class="gTop"><h1>Gallery</h1>
      <a class="soft" href="#archive/all">${icon('Grid2x2',16)}All entries</a>
    </div><div class="gMosaic">${tiles}</div></div>
  </section>`
}

function details(a,section,r){
  const body=text(r.detail)
  if(section==='opponents'){
    const model=a.byKey.get('monster-'+r.id)
    return `<div class="gFeature enemy">
        ${r.cover?`<img src="${picture(r.cover)}" alt="">`:''}
        <div>${r.original&&r.original!==r.title?`<small>${esc(r.original)}</small>`:''}
        ${r.reference?'<small>Reference name</small>':''}
        ${r.hidden?'<small>Hidden in the game handbook</small>':''}
        ${body}${model?panel('View model','#view/monster/'+encodeURIComponent(r.id)):''}</div></div>
      ${r.info?.length?`<h3>Intel</h3>${r.info.map(text).join('')}`:''}
      ${r.skills?.length?`<h3>Skills</h3>${r.skills.map(s=>`<div class="gSkill"><b>${esc(s.title)}</b>${text(s.detail)}</div>`).join('')}`:''}`
  }
  if(section==='music'){
    const bank=r.bank&&a.byKey.get(r.bank)
    const listen=bank?.kind==='audio'?panel('Open audio',link('audio',{open:r.bank,cue:r.cue})):
      '<small>Audio bank unavailable in this collection.</small>'
    return `<div class="gFeature music">
      ${r.cover?`<img src="${picture(r.cover)}" alt="">`:''}
      <div>${r.author?`<b>${esc(r.author)}</b>`:''}<span>${esc(r.group)}</span>${listen}</div>
    </div>${body}${r.cue?`<code>${esc(r.cue)}</code>`:''}`
  }
  const chat=(r.chat||[]).map(line=>`<div class="gMessage ${line.side===2?'right':''}"><b>${esc(line.speaker)}</b>${text(line.text)}</div>`).join('')
  const story=r.story&&(a.byKey.has('scripts-'+r.story)?
    panel('Read story',link('scripts',{open:'scripts-'+r.story})):
    `<small>Story ${esc(r.story)} is unavailable in this collection.</small>`)
  const stage=r.stage&&(a.byKey.has('stories-'+r.stage)?
    panel('Stage '+r.stage,link('stories',{open:'stories-'+r.stage})):`<small>Stage ${esc(r.stage)}</small>`)
  const alternate=r.alternate?`<details><summary>${esc(r.alternate.title)} · Stage document</summary>${text(r.alternate.detail)}</details>`:''
  return [body,chat,story,stage,alternate].filter(Boolean).join('')||'<p>The text is missing from this collection.</p>'
}

function opponents(a,result,rows){
  const p=a.params
  result.innerHTML=`<div class="opponents">${rows.map((r,i)=>
    `<button data-index="${i}" title="${esc(title(r,'opponents'))}">
      ${r.cover?`<img loading="lazy" src="${picture(r.cover,true)}" alt="">`:icon('Skull',40)}
      <small>${esc(r.id)}</small><b>${esc(title(r,'opponents'))}</b>
    </button>`).join('')}</div>`
  function open(pos){
    const row=rows[pos]
    if(!row)return
    p.delete('entry')
    p.set('open',entryID(row))
    a.sync()
    modal(title(row,'opponents'),`<article id="assetDetails" class="gArticle">
      <div class="gArticleHead"><span class="crumb">${esc(row.group)} · ${esc(row.id)}</span>
      ${arrows(pos,rows.length)}</div>${details(a,'opponents',row)}</article>`)
    $('.gArticle .previous').onclick=()=>open(pos-1)
    $('.gArticle .next').onclick=()=>open(pos+1)
  }
  result.querySelectorAll('button[data-index]').forEach(button=>button.onclick=()=>open(Number(button.dataset.index)))
  if(p.has('open')||p.has('entry'))open(rows.findIndex(r=>entryID(r)===(p.get('open')||p.get('entry'))))
}

function directory(a,section,result,rows){
  const p=a.params
  result.innerHTML=`<div class="gSplit"><div class="gIndex">${rows.map((r,i)=>
    `<button data-index="${i}">${r.cover?`<img loading="lazy" decoding="async" src="${picture(r.cover,true)}" alt="">`:''}
    <span><small>${esc(r.group)} · ${esc(r.id)}</small><b>${esc(title(r,section))}</b></span>
    ${r.bank?icon('Play',14):''}</button>`).join('')}</div>
    <article class="gArticle" tabindex="0"></article></div>`
  const list=result.querySelector('.gIndex'), article=result.querySelector('.gArticle')
  function open(pos){
    const row=rows[pos]
    if(!row)return
    p.set('entry',entryID(row))
    a.sync()
    list.querySelector('[aria-current]')?.removeAttribute('aria-current')
    const selected=list.children[pos]
    selected.setAttribute('aria-current','true')
    if(selected.offsetTop<list.scrollTop||selected.offsetTop+selected.offsetHeight>list.scrollTop+list.clientHeight){
      list.scrollTop=selected.offsetTop-list.clientHeight/2+selected.offsetHeight/2
    }
    article.innerHTML=`<div class="gArticleHead"><span class="crumb">${esc(row.group)} · ${esc(row.id)}</span>
      ${arrows(pos,rows.length)}</div><h2>${esc(title(row,section))}</h2>${details(a,section,row)}`
    article.scrollTop=0
    article.querySelector('.previous').onclick=()=>open(pos-1)
    article.querySelector('.next').onclick=()=>open(pos+1)
  }
  list.onclick=e=>{
    const button=e.target.closest('button[data-index]')
    if(button)open(Number(button.dataset.index))
  }
  open(Math.max(0,rows.findIndex(r=>entryID(r)===p.get('entry'))))
}

function illustrations(a,result,rows){
  const p=a.params, pages=Math.ceil(rows.length/pageSize)
  const position=rows.findIndex(r=>r.id===p.get('open'))
  function draw(page){
    const start=page*pageSize
    if(page)p.set('page',String(page+1))
    else p.delete('page')
    a.sync()
    result.innerHTML=`<div class="gPictures">${rows.slice(start,start+pageSize).map((r,i)=>
      `<button data-index="${start+i}">
         <span>${r.cover?`<img src="${picture(r.cover,true)}" loading="lazy" alt="">`:icon('Images',32)}
         ${r.full?'<code>Full</code>':''}</span>
         <b>${esc(title(r))}</b><small>${esc(r.group)} · ${esc(r.stem)}</small>
      </button>`).join('')}</div>${pages>1?arrows(page,pages):''}`
    result.querySelectorAll('button[data-index]').forEach(button=>button.onclick=()=>open(Number(button.dataset.index)))
    if(pages>1){
      result.querySelector('.previous').onclick=()=>{draw(page-1);$('#catalog').scrollTop=0}
      result.querySelector('.next').onclick=()=>{draw(page+1);$('#catalog').scrollTop=0}
    }
  }
  function open(pos){
    const row=rows[pos]
    if(!row)return
    const key=row.full||row.cover, image=a.byKey.get(key)
    const download=key?`<a class="accent" href="${esc(linkURL('image/'+key))}" data-download="image/${esc(key)}" download="${esc(row.stem)}.png">${icon('Download',16)}${row.full?'Full image':'Thumbnail'} · PNG</a>`:''
    const links=(image?.books||[]).map(book=>panel(book,link('chapters',{book}))).join('')
    p.set('open',row.id)
    const page=Math.floor(pos/pageSize)
    if(page+1!==(Number(p.get('page'))||1))draw(page)
    a.sync()
    modal(title(row),`<div id="assetDetails" class="gArtModal">
      <div class="gArticleHead"><small>${esc(row.group)} · ${esc(row.stem)}</small>${arrows(pos,rows.length)}</div>
      ${key?`<div class="assetArt"><img id="originalArt" src="${picture(key)}" alt="${esc(title(row))}"></div><small role="status">${row.full?'Loading full image…':'Thumbnail only'}</small>`:'<p>Artwork unavailable in this collection.</p>'}
      ${text(row.detail)}
      <div class="chips">${links}<div class="spacer"></div>${download}</div></div>`)
    if(key){
      const img=$('.gArtModal img'),status=$('.gArtModal [role=status]')
      img.onload=()=>{status.textContent=(row.full?'Full image':'Thumbnail')+' · '+img.naturalWidth+' × '+img.naturalHeight+' px'}
      img.onclick=()=>img.parentElement.classList.toggle('zoom')
      img.onerror=()=>{
        img.onload=img.onerror=null
        status.textContent='Full image unavailable. Check your connection or refresh the index.'
        if(row.cover&&row.cover!==key){
          img.src=picture(row.cover)
          status.textContent+=' Showing thumbnail.'
        }
      }
    }
    $('.gArtModal .previous').onclick=()=>open(pos-1)
    $('.gArtModal .next').onclick=()=>open(pos+1)
  }
  const page=Math.min(pages-1,Math.max(0,Math.floor(Number(p.get('page'))||1)-1))
  draw(position<0?page:Math.floor(position/pageSize))
  if(position>=0)open(position)
}

export function showGallery(a,root){
  root.scrollTop=0
  const p=a.params, section=p.get('section')
  if(!Object.hasOwn(more,section))return landing(a,root)
  const label=sections[section][0]
  document.title=label+' · Gallery · Hades'
  const rows=a.gallery[section]||[]
  const all={world:'All topics',opponents:'All types',music:'All albums',illustrations:'All collections'}[section]
  const choices={world:['Worldview','Records'],music:['With audio bank'],illustrations:['Full images'],opponents:['Listed in game']}[section]
  const groups=[...new Set(rows.map(r=>r.group))]
  const searchable=rows.map(r=>norm([r.title,r.id,r.original,r.group,r.detail,r.stem,r.cue,r.author,r.stage,r.story,
    r.alternate?.title,r.alternate?.detail,...(r.info||[]),...(r.skills||[]).map(s=>s.title+' '+s.detail),
    ...(r.chat||[]).map(line=>line.speaker+' '+line.text)].filter(Boolean).join(' ')))
  root.innerHTML=`<section class="gBrowser ${section==='opponents'?'enemyBrowser':''}">
    <div class="gHeading">
      <a class="inline" href="#archive/gallery">${icon('ArrowLeft',16)} Gallery</a>
      <h1>${label}</h1><span class="badge" id="matches"></span><div class="spacer"></div>${panel(...more[section])}
    </div>
    ${section==='opponents'?`<div class="enemyTypes">${['',...groups].map((g,i)=>
      `<button data-type="${esc(g)}">${icon(i?'Skull':'Grid2x2',22)}${esc(g||all)}<small>${g?rows.filter(r=>r.group===g).length:rows.length}</small></button>`).join('')}</div>`:''}
    <div class="filters">
      <label class="search">${icon('Search')}<input id="mediaQuery" placeholder="Search ${label.toLowerCase()}" aria-label="Search ${label}" type="search" value="${esc(p.get('q')||'')}"><kbd>/</kbd></label>
      <select id="gGroup" aria-label="${all}">${option('',all)}${groups.map(g=>option(g,g,g===p.get('group'))).join('')}</select>
      <select id="gFilter" aria-label="Availability or source">${option('','All entries')}${choices.map(c=>option(c,c,c===p.get('filter'))).join('')}</select>
    </div><div id="gResults"></div>
  </section>`
  const result=$('#gResults')
  function render(event){
    const query=$('#mediaQuery').value.trim(), q=norm(query)
    const group=$('#gGroup').value, filter=$('#gFilter').value
    root.querySelectorAll('[data-type]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.type===group)))
    for(const [key,value] of [['group',group],['q',query],['filter',filter]]){
      if(value)p.set(key,value)
      else p.delete(key)
    }
    if(event)for(const key of ['page','entry','open'])p.delete(key)
    a.sync()
    const matches=rows.filter((r,i)=>{
      if(group&&group!==r.group||q&&!searchable[i].includes(q))return false
      if(!filter)return true
      if(section==='world')return r.source===filter
      if(section==='music')return !!r.bank
      if(section==='illustrations')return !!r.full
      return !r.hidden
    })
    $('#matches').textContent=num(matches.length)
    if(!matches.length){
      result.innerHTML=rows.length?'<p>No matching entries.</p>':`<p>This collection has no ${esc(label.toLowerCase())} index. ${panel(...more[section])}</p>`
    }else if(section==='opponents')opponents(a,result,matches)
    else if(section==='illustrations')illustrations(a,result,matches)
    else directory(a,section,result,matches)
  }
  $('#mediaQuery').oninput=$('#gGroup').onchange=$('#gFilter').onchange=render
  root.querySelectorAll('[data-type]').forEach(b=>b.onclick=e=>{
    $('#gGroup').value=b.dataset.type
    render(e)
  })
  render()
}
