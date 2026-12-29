import {fetchData} from './model.js'
import {linkURL} from './source.js'
import {$,$$,esc,modal,icon,imageView,num,option} from './ui.js'

let files, page=0, query='', filter=''
export async function browse(openKey,initialKey){
  modal('Cache files','<p>Loading index…</p>')
  files ||= await fetchData('/api/files')
  const refresh=()=>{
    modal('Cache files',`<div class="fileSearch"><label class="search">${icon('Search')}<input type="search" autofocus id="fileQuery" placeholder="Search by path or hash" value="${esc(query)}"></label>
    <select id="type">${Object.entries({'':'All bundles','43':'Meshes','28':'Textures','74':'Animations','137':'Characters and parts'}).map(([v,n])=>option(v,n,filter===v)).join('')}</select></div>
    <div class="row pager"></div><div class="files"></div>`)
    $('#fileQuery').oninput=e=>{query=e.target.value;page=0;list()}
    $('#type').onchange=e=>{filter=e.target.value;page=0;list()}
    list()
    $('#fileQuery').focus()
  }
  function list(){
    const term=query.trim().toLowerCase()
    const result=files.filter(f=>(!term||f.path.toLowerCase().includes(term)||f.key.includes(term))&&(!filter||f.counts[filter]))
    const size=60
    $('.pager').innerHTML=`<small>${num(result.length)} bundles</small><div class="spacer"></div>
      <button id="fp" class="soft" ${page?'':'disabled'}>Back</button>${page+1} / ${Math.max(1,Math.ceil(result.length/size))}
      <button id="fn" class="soft" ${(page+1)*size>=result.length?'disabled':''}>Next</button>`
    $('#fp').onclick=()=>{page--;list()}
    $('#fn').onclick=()=>{page++;list()}
    $('.files').innerHTML=result.slice(page*size,(page+1)*size).map(f=>`<button data-key="${f.key}">${icon('Folder')}<span>${esc(f.path)}</span><small>${num(Math.ceil(f.size/1024))} KB</small>${icon('ChevronRight')}</button>`).join('')
    $$('.files button').forEach(b=>b.onclick=()=>details(b.dataset.key))
    $('#body').scrollTop=0
  }
  async function details(key){
    const file=files.find(f=>f.key===key)
    if(!file)return
    modal('Bundle contents',`<div class="row"><button class="soft" id="back">${icon('ArrowLeft')}Back to files</button><a class="accent" href="${esc(linkURL('original/'+key))}" data-download="original/${key}" download="${esc(file.path.split('/').pop())}">${icon('Download')}Original .ys</a></div><p class="path">${esc(file.path)}<br>${key}.ys</p><div class="files">Loading…</div>`)
    $('#back').onclick=refresh
    const box=$('.files')
    try{
      const data=await fetchData('/api/contents/'+key)
      box.innerHTML=data.map((o,i)=>`<button data-idx="${i}" ${['Texture2D','Mesh'].includes(o.type)?'':'disabled'} title="${esc(o.path)}">
        ${icon(o.type==='Texture2D'?'Image':'FileBox')}<span>${esc(o.name)}</span><small>${esc(o.type)}</small>${icon('ChevronRight')}</button>`).join('')||'<p>No supported objects. Open a model profile to see its dependencies.</p>'
      box.querySelectorAll('button').forEach(b=>b.onclick=()=>{
        const o=data[b.dataset.idx],ref=key+'/'+o.id
        if(o.type==='Texture2D')imageView('/api/texture/'+ref,o.name,()=>details(key))
        else {$('#modal').close();openKey(ref,o.name,file.path)}
      })
    }catch(e){box.textContent=e.message}
  }
  if(initialKey)await details(initialKey)
  else refresh()
}
