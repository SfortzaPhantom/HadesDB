import {$,$$,icon,esc,labels,option,outfits,outfitName,identity,partName,num,imageView,zip,norm,collate} from './ui.js'

import {assetURL,hosted} from './source.js'
import {Portraits} from './portraits.js'

const translate=s=>s
const person=g=>(g.original||g.name).split(' · ')[0]
const chibiGroup=g=>{
  if(g.owner)return g.name.split(' · ')[0]
  if(g.variants.some(v=>v.path.includes('/npc/')))return 'NPC'
  if(g.variants.some(v=>v.path.includes('/storyactor/')))return 'Story actors'
  return 'Other chibi'
}
const tint={Fire:'#ef976f',Thunder:'#bb95fb',Ice:'#7dbff9',Light:'#f7d475',Shadow:'#bd8ae0',Physical:'#b9c9de',Water:'#59b2fb',Wind:'#57dec1'}
const types={101:'Normal attack',201:'Skill 1',202:'Skill 2',203:'Skill 3',209:'Ultimate',305:'Dodge'}
const modelTitle=g=>g.name.split(' · ')[0]
const caption=g=>g.name.split(' · ')[1]||labels[g.kind]
const symbols={hero:'Users',weapon:'Swords',monster:'Skull',npc:'UserRound',chibi:'PersonStanding',extra:'Layers',prop:'Box',fx:'Orbit'}
export class Database {
  constructor(catalog,profiles,previews,open) {
    this.catalog=catalog
    this.groups=catalog.entries
    this.profiles=profiles
    this.portraits=new Portraits(this.groups,previews)
    this.open=open
    this.favs=new Set(JSON.parse(localStorage.agStars||'[]'))
    this.filters=new Map()
    this.groups.forEach((g,i)=>{
      g.idx=i
      const hero=g.kind==='hero'?g.code:g.owner||''
      g.profile=profiles[hero]||{}
      if(g.kind==='weapon'&&g.profile.weapon)g.name=g.profile.weapon+' · '+modelTitle(g)
      g.match=norm([g.name,g.original,g.code,...g.variants.map(v=>v.path),g.profile.weapon,g.profile.faction,g.profile.zone,g.profile.rank,g.profile.element,
        g.profile.originalWeapon,...Object.values(g.profile.originalSkins||{}),
        ...Object.values(g.profile.skins||{}),...g.profile.skills?.flatMap(s=>[s.name,s.original,s.id])||[]].join(' '))
    })
    $('#category').innerHTML=Object.entries(labels).map(([v,n])=>option(v,n)).join('')
    $('#category').onchange=()=>{this.sidebar();$('#list').scrollTop=0}
    $('#query').oninput=()=>this.sidebar()
    $('#favorites').onclick=()=>{$('#favorites').classList.toggle('on');this.sidebar()}
    document.addEventListener('click',e=>{
      const star=e.target.closest('[data-star]')
      if(star) {
        const id=star.dataset.star
        if(this.favs.has(id))this.favs.delete(id)
        else this.favs.add(id)
        localStorage.agStars=JSON.stringify([...this.favs])
        $$('[data-star]').filter(b=>b.dataset.star===id).forEach(b=>b.classList.toggle('starred',this.favs.has(id)))
        if($('#favorites').classList.contains('on'))this.sidebar()
        if($('#dbStars')?.classList.contains('on'))this.draw()
        return
      }
      const item=e.target.closest('[data-group]')
      if(item)this.open(this.groups[Number(item.dataset.group)],item.dataset.variant)
    })
  }
  portrait(g,avatar=false) {
    const key=g.variants[0].key
    const placeholder=icon(g.kind==='fx'?'Orbit':'Box',30)
    if(g.avatar&&(avatar||g.hasRig===false||!this.portraits.ready.has(key)))
      return `<img loading="lazy" src="${esc(assetURL('/api/picture/'+g.avatar+'?preview=1'))}" alt="">`
    if(g.hasRig===false)return placeholder
    return `<span class="modelPreview" data-preview="${esc(key)}" data-index="${g.idx}">${placeholder}<img loading="lazy" alt=""></span>`
  }
  star(g) {
    return `<button class="icon star ${this.favs.has(identity(g))?'starred':''}" data-star="${esc(identity(g))}" title="Favorite · ${esc(g.name)}">${icon('Heart',17)}</button>`
  }
  sidebar(active=this.current) {
    this.current=active
    const kind=$('#category').value, term=norm($('#query').value).trim()
    const result=this.groups.filter(g=>g.kind===kind&&g.match.includes(term)&&(!$('#favorites').classList.contains('on')||this.favs.has(identity(g))))
    $('#count').textContent=result.length
    $('#list').innerHTML=result.map(g=>`<div class="item ${g===active?'active':''}"><button data-group="${g.idx}" title="${esc(g.name)} · ${esc(g.code)}" aria-label="${esc(g.name)}" ${g===active?'aria-current="true"':''}>
      <span class="thumb">${this.portrait(g,true)}</span><span class="itemText"><b>${esc(modelTitle(g))}</b><small>${esc(caption(g))}</small></span><code>${esc(g.code)}</code></button>${this.star(g)}</div>`).join('')||
      '<p class="empty">No matches</p>'
    this.portraits.observe($('#list'))
  }
  catalogPage(kind) {
    this.kind=kind
    const data=this.groups.filter(g=>g.kind===kind)
    const filters=['element','resource','zone','range','rank'].map((k,i)=>{
      const options=[...new Set(data.map(g=>g.profile[k]).filter(Boolean))].sort()
      if(!options.length)return ''
      return `<select aria-label="${k}" data-filter="${k}">${option('', ['Element','Resource','Gen-zone','Range','Rank'][i])}${options.map(n=>option(n,translate(n))).join('')}</select>`
    }).join('')
    const groupOptions=kind==='hero'?{character:'Character',zone:'Gen-zone',element:'Element',faction:'Faction',rank:'Rank'}:
      kind==='chibi'?{owner:'Character',location:'Location'}:{}
    const banner=this.catalog.banner
    const lead=kind==='hero'&&banner
    $('#catalog').innerHTML=`<div class="catalogBody"><div class="catalogHead ${lead?'illustrated':''}">
      ${lead?`<a href="#profile/hero/1042" class="hadesArt" title="Hades · Puppet Master"><img src="${esc(assetURL('/api/picture/'+banner))}" alt="Hades"></a>`:''}
      <div class="crumb">AETHER GAZER ${icon('ChevronRight',13)} ${esc(this.catalog.source.toUpperCase())} · ${esc(this.catalog.version)}</div>
      <div class="row heading"><h1>${labels[kind]}</h1><span class="badge" id="dbCount"></span><div class="spacer"></div>
      <div class="sourceTools">
        ${!hosted?`<button id="refresh" class="soft" title="Read new files in the local cache">${icon('RotateCcw',16)}Refresh index</button>`:''}
        </div></div></div>
      <div class="db-nav">${Object.entries(labels).map(([k,v])=>`<a href="#catalog/${k}" class="${k===kind?'on':''}">${icon(symbols[k],21)}${v}</a>`).join('')}</div>
      <div class="filters"><label class="search">${icon('Search')}<input id="dbQuery" type="search" placeholder="Name, skill or ID"><kbd>/</kbd></label>${filters}
      ${Object.keys(groupOptions).length?`<select id="groupBy" aria-label="Group by">${option('','Ungrouped')}${Object.entries(groupOptions).map(([v,n])=>option(v,'Group by '+n,v===(kind==='hero'?'zone':'owner'))).join('')}</select>`:''}
      <select id="dbSort" aria-label="Sort"><option value="">Default order</option><option value="az">Name A–Z</option><option value="za">Name Z–A</option><option value="id">ID ↑</option><option value="desc">ID ↓</option><option value="variants">Most variants</option>${kind==='hero'?'<option value="skins">Most outfits</option>':''}</select>
      <button id="dbStars" class="soft" title="Favorites">${icon('Heart')}</button><button id="dbReset" title="Clear filters" class="icon">${icon('RotateCcw')}</button></div>
      <div id="cards"></div></div>`
    const saved=this.filters.get(kind)
    if(saved){
      $('#dbQuery').value=saved.q
      $('#dbSort').value=saved.sort
      if($('#groupBy'))$('#groupBy').value=saved.group
      $('#dbStars').classList.toggle('on',saved.fav)
      $$('[data-filter]').forEach(s=>s.value=saved.values[s.dataset.filter]||'')
    }
    if($('#groupBy'))$('#groupBy').onchange=()=>this.draw()
    $('#dbQuery').oninput=$('#dbSort').onchange=()=>this.draw()
    $$('[data-filter]').forEach(s=>s.onchange=()=>this.draw())
    $('#dbStars').onclick=()=>{$('#dbStars').classList.toggle('on');this.draw()}
    $('#dbReset').onclick=()=>{this.filters.delete(kind);this.catalogPage(kind)}
    const refresh=$('#refresh')
    const refreshIndex=async()=>{
      refresh.disabled=true
      refresh.textContent='Indexing…'
      try{
        const r=await fetch('/api/refresh',{
          method:'POST',headers:{'X-AG-Local':'1'}
        })
        if(!r.ok)throw Error((await r.json()).error)
        location.reload()
      }catch(error){
        refresh.textContent='Retry refresh'
        refresh.disabled=false
        window.alert(error.message)
      }
    }
    if(refresh)refresh.onclick=()=>refreshIndex()
    this.draw()
  }
  draw(){
    const term=norm($('#dbQuery').value).trim().split(/\s+/), filters=$$('[data-filter]')
    const sort=$('#dbSort').value
    const group=$('#groupBy')?.value
    this.filters.set(this.kind,{group,q:$('#dbQuery').value,sort,fav:$('#dbStars').classList.contains('on'),values:Object.fromEntries(filters.map(s=>[s.dataset.filter,s.value]))})
    const data=this.groups.filter(g=>g.kind===this.kind&&term.every(t=>g.match.includes(t))&&
      filters.every(s=>!s.value||s.value===g.profile[s.dataset.filter])&&
      (!$('#dbStars').classList.contains('on')||this.favs.has(identity(g))))
    const order={az:(a,b)=>collate(a.name,b.name),za:(a,b)=>collate(b.name,a.name),id:(a,b)=>collate(a.code,b.code),desc:(a,b)=>collate(b.code,a.code),
      variants:(a,b)=>b.variants.length-a.variants.length,skins:(a,b)=>outfits(b).length-outfits(a).length}
    if(order[sort])data.sort(order[sort])
    $('#dbCount').textContent=data.length
    const groups=new Map()
    for(const g of data){
      const label=group==='character'?modelTitle(g):group==='owner'?chibiGroup(g):
        group==='location'?g.variants[0].path.split('/')[1]:g.profile[group]||'Other'
      const key=group==='character'?person(g):label
      if(!groups.has(key))groups.set(key,{label,rows:[]})
      groups.get(key).rows.push(g)
    }
    if(group==='character'||group==='owner'){
      const singles=[]
      for(const [key,value] of groups){
        if(value.rows.length!==1)continue
        singles.push(value.rows[0])
        groups.delete(key)
      }
      if(singles.length)groups.set('singles',{label:group==='owner'?'Single chibi models':'Single forms',rows:singles})
    }
    const card=g=>`<article style="--tone:${tint[g.profile.element]||'#7bb7cb'}">
      <button data-group="${g.idx}" title="${esc(g.name)}">
        <span class="art">${this.portrait(g)}<code>${esc(g.code)}</code></span>
        <span class="info"><b>${esc(modelTitle(g))}</b><small>${esc(caption(g))}</small>
        <span class="row"><em>${esc([g.profile.rank,translate(g.profile.element)].filter(Boolean).join(' · ')||labels[g.kind])}</em>
        <span class="spacer"></span>${g.kind==='hero'?icon('Shirt',14)+' '+outfits(g).length:icon('Layers',14)+' '+g.variants.length}</span></span>
      </button>${this.star(g)}</article>`
    $('#cards').innerHTML=[...groups.values()].map(({label,rows})=>{
      const title=group?`<h2 class="groupHeading">${esc(label)} <small>${rows.length}</small></h2>`:''
      return title+rows.map(card).join('')
    }).join('')||'<p class="empty">No matches</p>'
    this.portraits.observe($('#cards'))
  }
  exportMaps(button,maps,name){
    return zip(button,[...maps].map(([ref,label])=>({id:'texture/'+ref,label})),name+'-materials')
  }
  showProfile(g,v,links,model,pickClip,openFile,seek) {
    const db=this
    const {clips,materials}=model?.data||{clips:[],materials:[]}
    const profile=g.profile,dir=$('#dossier')
    const others=this.groups.filter(o=>o.kind==='hero'&&o!==g&&person(o)===person(g))
    const tabs=[['Overview','UserRound'],['Skills','Swords'],['Gallery','Images'],['Related','Layers']]
    dir.innerHTML=`<a href="#catalog/hero" class="return">${icon('ArrowLeft',16)}All characters</a>
      <div class="bioHead"><div class="row"><small>MODIFIER &nbsp; / &nbsp; ${esc(g.code)}</small><div class="spacer"></div>${this.star(g)}</div>
      <h1>${esc(modelTitle(g))}</h1><p>${esc(caption(g))}</p>${g.original&&g.original!==g.name?`<small>${esc(g.original)}</small>`:''}</div>
      <div class="d-tabs">${tabs.map(([s,symbol],i)=>`<button data-section="${i}">${icon(symbol)}${s}</button>`).join('')}</div>
      <div id="d-content"></div><button id="toStudio" class="accent wide">${icon('Box')}Open in 3D viewer${icon('ArrowUpRight',15)}</button>`
    const shortcut=o=>`<button class="jump" data-group="${o.idx}"><span class="thumb">${this.portrait(o)}</span><span>${esc(o.name)}<small>${labels[o.kind]} · ${esc(o.code)}</small></span>${icon('ChevronRight',16)}</button>`
    const available=links.related||[]
    const linked=new Set(available.map(r=>r.key))
    const related=this.groups.filter(o=>o!==g&&o.variants.some(v=>linked.has(v.key)))
    const chibis=this.groups.filter(o=>o.kind==='chibi'&&o.owner===g.code)
    const rows=[['Element',profile.element],['Rank',profile.rank],['Range',profile.range],['Resource',profile.resource],
      ['Gen-zone',profile.zone],['Faction',profile.faction],['Access Key',[profile.weapon,profile.originalWeapon].filter(Boolean).join(' · ')],
      ['Voice · JP',profile.cv],['Birthday',profile.birthday],['Height',profile.height]].filter(([,v])=>v&&v!=='None')
    function section(i) {
      dir.dataset.section=i
      $$('.d-tabs button').forEach((b,j)=>b.classList.toggle('selected',i===j))
      const box=$('#d-content')
      const source=profile.source?`<a href="${esc(profile.source)}" target="_blank" rel="noopener noreferrer" class="source">Source EN ${icon('ExternalLink',13)}</a>`:''
      if(i===0){
        box.innerHTML=`<h3>Outfits</h3><div class="chips outfits">${outfits(g).map(k=>`<button class="soft ${k===v.outfit?'on':''}" data-group="${g.idx}" data-variant="${g.variants.find(x=>x.outfit===k).key}">${icon('Shirt',15)}${esc(outfitName(k,g))}</button>`).join('')}</div>
          <div class="bioGrid">${rows.map(([k,t])=>`<div><small>${k}</small><b>${esc(translate(t))}</b></div>`).join('')}</div>${source}
          <h3>Game files</h3><div class="summaryRow"><span>Prefabs<b>${g.variants.length}</b></span><span>Clips<b>${clips.length}</b></span><span>Icons<b>${links.icons.length}</b></span></div>
          ${chibis.length?'<h3>Chibi</h3>'+chibis.map(shortcut).join(''):''}
          ${others.length?'<h3>Other forms</h3>'+others.map(shortcut).join(''):''}
          ${related.some(o=>o.kind==='weapon')?'<h3>Weapons</h3>'+related.filter(o=>o.kind==='weapon').map(shortcut).join(''):''}`
      } else if(i===1){
        const skillRows=links.icons.filter(a=>a.group==='skills')
        const skillName=s=> {
          const id=s.name.slice(4),type=({101:'Normal Attack',201:'Skill 1',202:'Skill 2',203:'Skill 3',209:'Ultimate Skill',305:'Dodge'})[id]
          return (profile.skills||[]).find(k=>k.id?String(k.id)===s.name:type&&k.type.toLowerCase()===type.toLowerCase())
        }
        box.innerHTML=`<h3>Combat actions</h3>${skillRows.map((a,rowIndex)=>{
          const idx=clips.findIndex(o=>o.name.toLowerCase()===a.clip?.toLowerCase())
          const s=skillName(a),type=types[a.name.slice(4)]
          return `<div class="skill"><button data-icon="${a.id}" title="View icon"><img src="${esc(assetURL('/api/icon/'+a.id))}" alt="${esc(a.name)}"></button><span>
            <b>${esc(s?.name||type||a.clip||a.name)}</b><small>${esc([s?.original,s&&type,a.clip,a.duration!=null?a.duration.toFixed(2)+' s':''].filter(Boolean).join(' · ')||a.name)}</small></span>
            ${idx>=0?`<button class="icon" data-anim="${idx}" title="Play ${esc(a.clip)}">${icon('Play')}</button>`:''}</div>
            ${a.events?.length?`<details class="actionData"><summary>${a.frames} frames ${s?.cd?' · Cooldown '+esc(s.cd):''}</summary>
            ${a.events.map(e=>`<button class="event" data-time="${e.time}" data-event="${rowIndex}" title="${esc(e.name||'Hit effect marker')}" ${idx<0?'disabled':''}>
            <code>${e.time.toFixed(2)} s</code><span>${({hit:'Hit effect',animation:'Animation',camera:'Camera',fx:'Effect'})[e.kind]} ${esc(e.name)}</span></button>`).join('')}</details>`:''}`
        }).join('')||'<p>No skill atlas in the local cache.</p>'}
        ${(profile.skills||[]).filter(s=>!skillRows.some(a=>skillName(a)===s)).map(s=>`<div class="detail">${esc(s.name)}<small>${esc(s.type)}</small></div>`).join('')}
        ${source}<p>Durations refer to the full action. Play starts the first linked clip, if available for this model.</p>`
        $$('[data-anim]').forEach(b=>b.onclick=()=>pickClip(Number(b.dataset.anim)))
        $$('[data-event]').forEach(b=>b.onclick=async()=>{
          const a=skillRows[b.dataset.event]
          const idx=clips.findIndex(o=>o.name.toLowerCase()===a.clip?.toLowerCase())
          if(idx<0)return
          if($('#clip').value!==String(idx))await pickClip(idx)
          seek(Number(b.dataset.time))
        })
        $$('.skill [data-icon]').forEach(b=>b.onclick=()=>imageView('/api/icon/'+b.dataset.icon,b.querySelector('img').alt))
      } else if(i===2){
        const maps=new Map()
        materials.forEach(m=>m.maps.forEach(t=>{if(!maps.has(t.texture))maps.set(t.texture,m.name+' · '+t.slot)}))
        box.innerHTML=`<h3>Outfit textures</h3><div class="textures">${[...maps].map(([ref,n])=>`<button data-tex="${ref}" title="${esc(n)}"><img loading="lazy" src="${esc(assetURL('/api/texture/'+ref+'?preview=1'))}" alt=""><small>${esc(n)}</small></button>`).join('')}</div>
        <h3>Icons</h3><div class="chips">${links.icons.map(a=>`<button class="iconArt" title="${esc(a.name)}" data-image="${a.id}"><img src="${esc(assetURL('/api/icon/'+a.id))}" alt=""></button>`).join('')||'No icons'}</div>`
        if(maps.size){
          box.querySelector('.textures').insertAdjacentHTML('beforebegin',`<button id="mapsZip" class="soft wide">${icon('Download',16)}All maps · ZIP (${maps.size})</button>`)
          $('#mapsZip').onclick=e=>db.exportMaps(e.currentTarget,maps,g.code+v.outfit)
        }
        if(links.icons.length){
          box.insertAdjacentHTML('beforeend',`<button id="iconsZip" class="soft wide">${icon('Download',16)}All icons · ZIP</button>`)
          $('#iconsZip').onclick=e=>zip(e.currentTarget,links.icons.map(a=>({id:'sprite/'+a.id,label:a.name})),g.code+'-icons')
        }
        $$('[data-tex]').forEach(b=>b.onclick=()=>imageView('/api/texture/'+b.dataset.tex,b.title))
        $$('[data-image]').forEach(b=>b.onclick=()=>imageView('/api/icon/'+b.dataset.image,b.title))
      } else {
        const groupLabels={skills:'Icons',art:'Models and art',weapon:'Weapons',chibi:'Chibi',battle:'Combat data',fx:'Effects',other:'Other assets'}
        box.innerHTML=`<h3>Linked models</h3>${related.map(shortcut).join('')||'<p>No linked models.</p>'}
          <h3>Resources by ID</h3><p>Matched by ID in the manifest. Includes team actions and shared effects.</p>${Object.entries(groupLabels).map(([k,n])=>{
            const set=available.filter(a=>a.group===k)
            return set.length?`<details><summary>${n} · ${set.length}</summary>${set.map(a=>`<button class="linkRow" data-file="${a.key}" title="${esc(a.path)}">${esc(a.title)} ${icon('ChevronRight',14)}</button>`).join('')}</details>`:''
          }).join('')}`
        $$('[data-file]').forEach(b=>b.onclick=()=>openFile(b.dataset.file))
      }
      const archiveLinks=document.createElement('div')
      if(i===2||i===3)box.prepend(archiveLinks)
      else if(i===0)box.querySelector('.bioGrid').after(archiveLinks)
      else box.append(archiveLinks)
      db.archive.profile(g.code,archiveLinks,i)
      db.portraits.observe(box)
      box.scrollTop=0
    }
    $$('.d-tabs button').forEach((b,i)=>b.onclick=()=>section(i))
    section(Number(dir.dataset.section||0))
  }
}
