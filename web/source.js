import {strToU8,zipSync} from 'three/addons/libs/fflate.module.js'

export const hosted = typeof window.HADES_CDN === 'string'
const base = hosted ? window.HADES_CDN.replace(/\/+$/, '') : ''

// Explicit extensions let object storage serve the same catalog without a Python API.
export function assetURL(path){
  if(!hosted)return path
  if(!base&&window.HADES_CDN!=='/')throw Error('Set HADES_CDN in config.js to the published content folder.')
  if(path.startsWith('/portraits/'))return base+path
  const [clean,query]=path.split('?')
  const [kind,...parts]=clean.slice('/api/'.length).split('/')
  const key=parts.join('/')
  if(kind==='picture'&&query)return base+'/api/preview/'+key+'.png'
  const extension={picture:'png',texture:'png',icon:'png',model:'bin',sticker:'webp',movie:'mp4',audio:'wav',original:'ys'}
  return base+clean+'.'+(extension[kind]||'json')
}

let dialogue
export async function fetchData(url, signal, binary = false) {
  if(hosted&&url.startsWith('/api/script-search?')){
    const needle=new URL(url,location.href).searchParams.get('q').toLowerCase()
    dialogue ||= fetchData('/api/script-search').catch(e=>{dialogue=null;throw e})
    const matches=[]
    const scripts=await dialogue
    signal?.throwIfAborted()
    for(const [id,lines] of Object.entries(scripts)){
      const line=lines.find(([n,text])=>String(n).includes(needle)||text.toLowerCase().includes(needle))
      if(line)matches.push({id,line:String(line[0]),snippet:line[1].slice(0,180)})
    }
    return matches
  }
  const r = await fetch(assetURL(url), {signal})
  if (!r.ok) throw new Error((await r.json().catch(()=>({}))).error || 'Resource unavailable · '+r.status)
  return binary ? r.arrayBuffer() : r.json()
}

function filePath(token){
  const [kind,...key]=token.split('/')
  const route=kind.split('-')[0]
  const type={image:'picture',jpeg:'picture',sprite:'icon'}[route]||route
  return assetURL('/api/'+type+'/'+key.join('/'))
}

export function linkURL(token){
  if(!hosted&&token.startsWith('bank/'))return '/api/bank-export/'+token.slice(5)
  if(!hosted&&/^(audio|movie|timeline)\//.test(token))return '/api/'+token
  return hosted?filePath(token):'/api/download/'+token
}

export async function readDownload(token,signal){
  const response=await fetch(linkURL(token),{signal})
  if(!response.ok)throw Error((await response.json().catch(()=>({}))).error||'Could not download '+token.split('/')[0]+' · '+response.status)
  const blob=await response.blob()
  if(!hosted||!token.split('/')[0].endsWith('jpeg'))return blob
  const picture=await createImageBitmap(blob)
  const canvas=document.createElement('canvas')
  canvas.width=picture.width
  canvas.height=picture.height
  const context=canvas.getContext('2d',{alpha:false})
  context.fillStyle='#f5f5f5'
  context.fillRect(0,0,canvas.width,canvas.height)
  context.drawImage(picture,0,0)
  picture.close()
  return new Promise((resolve,reject)=>canvas.toBlob(data=>data?resolve(data):reject(Error('JPEG encoding failed')),'image/jpeg',.95))
}

export function saveBlob(blob,name){
  const link=document.createElement('a')
  link.download=name
  link.href=URL.createObjectURL(blob)
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),30000)
}

// The download attribute alone is ignored for cross-origin CDN links.
document.addEventListener('click',async e=>{
  const link=e.target.closest('a[data-download]')
  if(!link)return
  if(!hosted&&!/^(movie|audio|timeline|bank)\//.test(link.dataset.download))return
  e.preventDefault()
  if(link.ariaBusy==='true')return
  link.ariaBusy='true'
  try{
    const blob=hosted&&link.dataset.download.startsWith('bank/')
      ?await staticZip([{id:link.dataset.download,label:link.download.replace(/\.zip$/i,'')}])
      :await readDownload(link.dataset.download)
    saveBlob(blob,link.download)
  }catch(error){window.alert(error.message)}
  finally{link.ariaBusy='false'}
})

export async function staticZip(entries){
  if(entries.length>64)throw Error('Select up to 64 assets.')
  const files=Object.create(null),names=new Set(),report=[]
  let size=0
  async function add(entry,token,suffix){
    const data=await readDownload(token)
    size+=data.size
    if(size>384*1024*1024)throw Error('This ZIP exceeds 384 MB. Select fewer items.')
    const [kind,key]=entry.id.split('/')
    const stem=(entry.label||key).replace(/[^\p{L}\d._ -]+/gu,'_').slice(0,112)
    suffix||=kind.endsWith('jpeg')?'jpg':kind==='sticker'?'webp':kind==='original'?entry.extension||'ys':'png'
    let name=stem+'.'+suffix
    for(let i=2;names.has(name.toLowerCase());i++)name=stem+'_'+i+'.'+suffix
    names.add(name.toLowerCase())
    files[name]=new Uint8Array(await data.arrayBuffer())
    return name
  }
  for(const entry of entries){
    const [kind,key]=entry.id.split('/')
    if(!['movie','bank','timeline'].includes(kind)){await add(entry,entry.id);continue}
    try{
      if(kind==='bank'){
        const info=await fetchData('/api/bank/'+key)
        if(!info.tracks?.length)throw Error(info.audioError||'No audio tracks.')
        for(const track of info.tracks){
          const item={id:entry.id+'/'+track.id}
          try{
            if(track.error||track.published===false)throw Error(track.error||'Track unavailable.')
            item.file=await add({...entry,label:(entry.label||key)+'-'+track.id+'-'+track.name},'audio/'+key+'/'+track.id,'wav')
          }catch(error){item.error=error.message}
          report.push(item)
        }
      }else report.push({id:entry.id,file:await add(entry,entry.id,kind==='movie'?'mp4':'json')})
    }catch(error){report.push({id:entry.id,error:error.message})}
  }
  if(report.length)files['media-report.json']=strToU8(JSON.stringify(report,null,2))
  return new Blob([zipSync(files,{level:0})],{type:'application/zip'})
}
