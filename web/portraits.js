import {Scene,PerspectiveCamera,Vector3,WebGLRenderer} from 'three'
import {loadModel, portraitView} from './model.js'
import {assetURL,hosted} from './source.js'

export function createPortraitRenderer(){
  const renderer=new WebGLRenderer({antialias:true,alpha:true,powerPreference:'low-power'})
  renderer.setSize(384,384)
  const camera=new PerspectiveCamera(25,1)
  const scene=new Scene()
  return async (key,kind)=>{
    const model=await loadModel(key,{preview:true})
    try {
      scene.add(model.root)
      camera.zoom=1
      portraitView(model,camera)
      if(kind==='weapon')fitWeapon(model,camera)
      renderer.render(scene,camera)
      const blob=await new Promise(resolve=>renderer.domElement.toBlob(resolve,'image/webp',.94))
      if(!blob)throw Error('Could not render thumbnail')
      return blob
    } finally {model.dispose()}
  }
}

// Some weapons span a diagonal or contain two figures. Fit the actual projected
// vertices so a long blade or a second figure cannot be cut off by the frame.
function fitWeapon(model,camera){
  camera.updateMatrixWorld()
  const point=new Vector3()
  let extent=0
  for(const mesh of model.meshes){
    if(!mesh.visible)continue
    for(let i=0;i<mesh.geometry.attributes.position.count;i++){
      mesh.getVertexPosition(i,point).applyMatrix4(mesh.matrixWorld).project(camera)
      extent=Math.max(extent,Math.abs(point.x),Math.abs(point.y))
    }
  }
  if(extent>.92){
    camera.zoom=.92/extent
    camera.updateProjectionMatrix()
  }
}

// One renderer and one model at a time. Visible cards take priority over the
// local background queue. Hosted clients only render missing visible cards.
export class Portraits {
  constructor(groups,previews){
    this.groups=groups
    this.ready=new Set(previews)
    document.addEventListener('visibilitychange',()=>this.next())
    this.pending=new Map()
    this.visible=new Set()
    this.generated=new Map()
    this.failed=new Set()
    this.observer=new IntersectionObserver(entries=>{
      for(const entry of entries){
        if(entry.isIntersecting)this.visible.add(entry.target)
        else this.visible.delete(entry.target)
      }
      this.next()
    })
    if(!hosted){
      const order=['weapon','hero','chibi','monster','npc','extra','prop','fx']
      for(const group of [...groups].sort((a,b)=>order.indexOf(a.kind)-order.indexOf(b.kind))){
        const key=group.variants[0].key
        if(group.hasRig!==false&&!this.ready.has(key))this.pending.set(key,group)
      }
      this.next()
    }
  }

  observe(root){
    for(const card of root.querySelectorAll('[data-preview]')){
      const key=card.dataset.preview
      const image=card.querySelector('img')
      if(this.failed.has(key)){
        card.title='Preview unavailable'
        continue
      }
      card.classList.add('loadingPreview')
      if(this.ready.has(key)){
        image.onerror=()=>{
          this.ready.delete(key)
          image.removeAttribute('src')
          this.observer.observe(card)
        }
        image.onload=()=>{
          if(!hosted&&image.naturalWidth<320)this.observer.observe(card)
        }
        image.src=assetURL('/portraits/'+key+'.webp'+(hosted?'':'?v=2'))
      }else if(this.generated.has(key))image.src=this.generated.get(key)
      else this.observer.observe(card)
    }
  }

  next(){
    if(this.busy||document.hidden)return
    let group
    for(const card of this.visible){
      if(!card.isConnected){
        this.visible.delete(card)
        this.observer.unobserve(card)
        continue
      }
      const key=card.dataset.preview
      if(this.failed.has(key))continue
      group=this.groups[Number(card.dataset.index)]
      break
    }
    const foreground=!!group
    group ||= this.pending.values().next().value
    if(!group)return
    const key=group.variants[0].key
    this.pending.delete(key)
    this.busy=true
    this.render(group).catch(()=>{
      this.failed.add(key)
      for(const card of this.visible){
        if(card.dataset.preview===key){
          card.classList.remove('loadingPreview')
          card.title='Preview unavailable'
        }
      }
    }).finally(()=>{
      this.busy=false
      setTimeout(()=>this.next(),foreground?0:250)
    })
  }

  async render(group){
    const key=group.variants[0].key
    this.draw ||= createPortraitRenderer()
    const blob=await this.draw(key,group.kind)
    let url
    if(!hosted&&blob.type==='image/webp'){
      const response=await fetch('/api/portraits/'+key,{method:'POST',headers:{'X-AG-Local':'1'},body:blob}).catch(()=>null)
      if(response?.ok){
        this.ready.add(key)
        url=assetURL('/portraits/'+key+'.webp?v=2')
      }
    }
    if(!url){
      url=URL.createObjectURL(blob)
      this.generated.set(key,url)
    }
    for(const card of document.querySelectorAll('[data-preview="'+key+'"]')){
      this.observer.unobserve(card)
      this.visible.delete(card)
      card.classList.remove('loadingPreview')
      const image=card.querySelector('img')
      image.onload=image.onerror=null
      image.src=url
    }
  }
}
