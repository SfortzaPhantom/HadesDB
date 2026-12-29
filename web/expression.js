import {assetURL} from './source.js'

// The face and its matching portrait are separately cropped textures. Only
// overlay a patch if its opaque surroundings actually register on this body.
function registration(body,face){
  const w=body.naturalWidth,h=body.naturalHeight
  const fw=face.naturalWidth,fh=face.naturalHeight
  if(!fw||!fh||fw>w||fh>h||w*h>4500000||fw*fh>1200000)return
  function pixels(img){
    const c=document.createElement('canvas')
    c.width=img.naturalWidth
    c.height=img.naturalHeight
    const ctx=c.getContext('2d',{willReadFrequently:true})
    ctx.drawImage(img,0,0)
    return ctx.getImageData(0,0,c.width,c.height).data
  }
  const b=pixels(face),sample=[]
  const stride=Math.max(2,Math.floor(Math.sqrt(fw*fh/300)))
  for(let y=stride>>1;y<fh;y+=stride)for(let x=stride>>1;x<fw;x+=stride){
    const i=4*(y*fw+x)
    if(b[i+3]>245)sample.push([4*(y*w+x),b[i],b[i+1],b[i+2]])
  }
  if(sample.length<22)return
  const a=pixels(body)
  let bound=sample.length*4*16,match
  function tryAt(x,y){
    const p=(y*w+x)*4
    let loss=0
    for(let n=0;n<sample.length;n++){
      const s=sample[n],i=p+s[0]
      loss+=Math.abs(a[i]-s[1])+Math.abs(a[i+1]-s[2])+Math.abs(a[i+2]-s[3])+255-a[i+3]
      if(loss>=bound)return
    }
    bound=loss
    match=[x,y]
  }
  const maxY=Math.min(Math.floor(h*.38),h-fh)
  const step=Math.max(2,Math.ceil(Math.sqrt((w-fw)*maxY/40000)))
  for(let y=0;y<=maxY;y+=step)for(let x=0;x<=w-fw;x+=step)tryAt(x,y)
  if(match){
    const [x,y]=match
    for(let j=Math.max(y-step,0);j<=Math.min(y+step,maxY);j++)
      for(let i=Math.max(x-step,0);i<=Math.min(x+step,w-fw);i++)tryAt(i,j)
  }
  return match
}

export function expressionLayer(body,layer){
  let current=0
  const offsets=new Map()
  return async key=>{
    const token=++current
    layer.hidden=true
    if(!key)return
    const face=new Image()
    face.crossOrigin='anonymous'
    face.src=assetURL('/api/picture/'+key)
    try{
      await Promise.all([body.decode(),face.decode()])
      if(token!==current||!body.isConnected)return
      const slot=body.dataset.key+'/'+key
      if(!offsets.has(slot))offsets.set(slot,registration(body,face))
      const pos=offsets.get(slot)
      if(!pos)return
      layer.width=body.naturalWidth
      layer.height=body.naturalHeight
      layer.getContext('2d').drawImage(face,...pos)
      layer.hidden=false
    }catch{/* An absent, incompatible or cross-origin layer leaves the full portrait visible. */}
  }
}
