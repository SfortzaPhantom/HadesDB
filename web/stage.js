import * as T from 'three'
import {OrbitControls} from 'three/addons/controls/OrbitControls.js'
import {GLTFExporter} from 'three/addons/exporters/GLTFExporter.js'
import {clone} from 'three/addons/utils/SkeletonUtils.js'
import {portraitView,frameBounds} from './model.js'

function floor() {
  const canvas=document.createElement('canvas')
  canvas.width=canvas.height=1536
  const p=canvas.getContext('2d')
  p.translate(768,768)
  const shadow=p.createRadialGradient(0,0,20,0,0,365)
  shadow.addColorStop(0,'rgba(0,3,10,.56)')
  shadow.addColorStop(1,'rgba(0,3,10,0)')
  p.fillStyle=shadow
  p.fillRect(-400,-400,800,800)
  const ring=(r,alpha,w=2,from=0,to=2*Math.PI)=>{
    p.strokeStyle='rgba(158,220,237,'+alpha+')'
    p.lineWidth=w
    p.beginPath()
    p.arc(0,0,r,from,to)
    p.stroke()
  }
  ring(464,.26,2)
  ring(456,.1)
  ring(530,.16)
  ring(728,.065)
  for(let i=0;i<120;i++){
    const a=2*Math.PI*i/120
    ring(i%10?515:505,i%10?.24:.42,i%10?7:22,a-.002,a+.002)
    if(i%30===0)ring(530,.45,4,a-.1,a+.1)
  }
  const map=new T.CanvasTexture(canvas)
  map.colorSpace=T.SRGBColorSpace
  map.anisotropy=8
  const mesh=new T.Mesh(new T.PlaneGeometry(1,1),new T.MeshBasicMaterial({map,transparent:true,opacity:.8,depthWrite:false,side:T.DoubleSide}))
  mesh.rotation.x=-Math.PI/2
  mesh.renderOrder=-5
  return mesh
}

export class Stage {
  constructor(canvas,update) {
    this.canvas=canvas
    this.scene=new T.Scene()
    this.camera=new T.PerspectiveCamera(29,canvas.clientWidth/Math.max(1,canvas.clientHeight),.005,500)
    this.renderer=new T.WebGLRenderer({canvas,alpha:true,antialias:true,powerPreference:'high-performance'})
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio,2))
    this.pad=floor()
    this.scene.add(this.pad)
    const controls=this.controls=new OrbitControls(this.camera,canvas)
    controls.enableDamping=true
    controls.dampingFactor=.13
    controls.autoRotateSpeed=1.1
    controls.zoomSpeed=1.1
    controls.screenSpacePanning=true
    this.resize=new ResizeObserver(()=>{
      const w=canvas.clientWidth,h=canvas.clientHeight
      if(!w||!h||this.capturing)return
      this.renderer.setSize(w,h,false)
      const prev=this.camera.aspect
      this.camera.aspect=w/h
      this.camera.updateProjectionMatrix()
      if(this.model && (this.camera.aspect<prev*.75||this.camera.aspect>prev*1.35))this.frame(this.view)
      this.dirty=true
    })
    this.resize.observe(canvas)
    this.loop=true
    this.speed=1
    this.playing=false
    this.lock=true
    this.wire=false
    this.showBones=false
    this.shading='lit'
    this.intensity=1
    this.angle=-32
    this.dirty=true
    controls.addEventListener('change',()=>this.dirty=true)
    let last=0
    const draw=now=>{
      this.frameRequest=requestAnimationFrame(draw)
      const dt=Math.min(.09,(now-last)/1000)
      last=now
      if (document.hidden || !canvas.clientWidth || this.capturing) return
      if (this.playing&&this.action) {
        this.model.mixer.update(dt*this.speed)
        if (!this.loop&&this.action.paused) this.playing=false
        this.dirty=true
      }
      controls.update(dt)
      if (!this.dirty)return
      this.renderer.render(this.scene,this.camera)
      this.dirty=false
      update()
    }
    this.frameRequest=requestAnimationFrame(draw)
  }
  dispose(){
    cancelAnimationFrame(this.frameRequest)
    this.resize.disconnect()
    this.controls.dispose()
    this.clearClip()
    this.model?.dispose()
    this.helper?.dispose()
    this.pad.geometry.dispose()
    this.pad.material.map.dispose()
    this.pad.material.dispose()
    this.renderer.dispose()
    this.renderer.forceContextLoss()
  }
  setModel(model) {
    this.clearClip()
    if(this.helper) {
      this.helper.removeFromParent()
      this.helper.dispose()
    }
    this.model?.dispose()
    this.model=model
    this.scene.add(model.root)
    this.helper=new T.SkeletonHelper(model.root)
    this.helper.material.depthTest=false
    this.helper.material.opacity=.85
    this.helper.renderOrder=999
    this.scene.add(this.helper)
    this.applySettings()
  }
  applySettings() {
    this.dirty=true
    if(!this.model)return
    this.helper.visible=this.showBones
    const m=this.model
    if(!m.uniforms)return
    m.uniforms.unlit.value=Number(this.shading==='unlit')
    m.uniforms.exposure.value=this.intensity
    m.uniforms.angleLight.value=this.angle*Math.PI/180
    for(const mesh of m.meshes) for(const mat of mesh.material) {
      if(mat.wireframe!==this.wire) {mat.wireframe=this.wire;mat.needsUpdate=true}
    }
  }
  // Sample a subset of skinned vertices across the action, not just frame zero.
  // A fixed camera for the entire clip avoids following each arm movement.
  motionBounds() {
    if(!this.action || !this.duration || /stand|idle|wait|relax/i.test(this.clip.name))return null
    if(this.lastBounds)return this.lastBounds
    const box=new T.Box3(),pt=new T.Vector3(),saved=this.action.time,paused=this.action.paused
    const samples=Math.min(36,Math.max(12,Math.ceil(this.duration*7)))
    for(let i=0;i<=samples;i++){
      this.seek(this.duration*i/samples)
      this.model.root.updateMatrixWorld(true)
      const sample=new Map()
      for(const m of this.model.meshes){
        if(!m.visible)continue
        const part=new T.Box3()
        const n=m.geometry.attributes.position.count,step=Math.max(1,Math.floor(n/130))
        for(let j=0;j<n;j+=step){
          pt.fromBufferAttribute(m.geometry.attributes.position,j)
          if(m.isSkinnedMesh)m.applyBoneTransform(j,pt)
          part.expandByPoint(pt.applyMatrix4(m.matrixWorld))
        }
        sample.set(m,part)
      }
      box.union(frameBounds(sample))
    }
    this.seek(saved)
    this.action.paused=paused
    this.model.root.updateMatrixWorld(true)
    if(box.isEmpty())return null
    this.lastBounds=box
    return box
  }
  frame(view='front') {
    if(!this.model)return
    this.view=view
    const cam=this.camera, c=this.controls
    const bounds=this.motionBounds()
    const box=this.model.bounds()
    if(bounds)box.union(bounds)
    const size=box.getSize(new T.Vector3())
    const center=box.getCenter(new T.Vector3())
    let span=Math.max(size.y,.001)
    const extent=Math.max(size.x,size.y,size.z,.001)
    this.pad.scale.setScalar(Math.max(size.y,extent*.72)*1.46)
    this.pad.position.set(center.x,box.min.y-extent*.006,center.z)
    c.maxDistance=extent*20
    c.minDistance=extent*.04
    if(view==='face') {
      portraitView(this.model,cam)
      c.minDistance=Math.min(c.minDistance,cam.near*2)
      const face=this.model.meshes.filter(m=>/^(face|head|eyes)(\d*)_/i.test(m.name))
      c.target.copy(face.length?this.model.bounds(face).getCenter(new T.Vector3()):center)
    } else {
      const side=view==='left'||view==='right'
      const wall=side?size.z:view==='angle'?size.x*.91+size.z*.42:size.x
      const depth=side?size.x:view==='angle'?size.z*.91+size.x*.42:size.z
      span=Math.max(span,wall/Math.max(cam.aspect,.25))
      const distance=span/(2*Math.tan(cam.fov*Math.PI/360)) * 1.21+depth*(bounds ? .5 : .23)
      const dir=({front:[0,.095,1],back:[0,.095,-1],left:[-1,.095,0],right:[1,.095,0],angle:[.47,.12,1]})[view]
      c.target.copy(center)
      cam.position.copy(center).add(new T.Vector3(...dir).normalize().multiplyScalar(distance))
      cam.near=extent*.002
      cam.far=extent*70
      cam.updateProjectionMatrix()
    }
    c.update()
    this.dirty=true
  }
  clearClip() {
    this.playing=false
    if(this.model) {
      this.model.mixer.stopAllAction()
      if(this.clip)this.model.mixer.uncacheClip(this.clip)
    }
    this.action=this.clip=null
    this.lastBounds=null
    this.duration=0
    this.dirty=true
  }
  animate(raw, name) {
    this.playClip(this.model.clipFrom(raw,name))
  }
  playClip(clip) {
    this.clearClip()
    this.duration=clip.duration
    this.clip=clip
    this.action=this.model.mixer.clipAction(this.clip)
    this.setLoop(this.loop)
    this.action.play()
    this.model.mixer.update(0)
    this.playing=!!this.duration
    this.dirty=true
  }
  setLoop(flag) {
    this.loop=flag
    if(!this.action)return
    this.action.clampWhenFinished=true
    this.action.setLoop(flag?T.LoopRepeat:T.LoopOnce,flag?Infinity:1)
  }
  seek(time) {
    if(!this.action)return
    this.action.paused=false
    this.action.time=Math.min(Math.max(0,time),Math.max(0,this.duration-1e-6))
    this.model.mixer.update(0)
    this.dirty=true
  }
  async png(transparent,format='png',cam=this.camera) {
    const {renderer,camera,scene,pad,canvas}=this
    const was=pad.visible
    if(transparent)pad.visible=false
    renderer.render(scene,cam)
    const img=document.createElement('canvas')
    img.width=canvas.width;img.height=canvas.height
    const p=img.getContext('2d')
    if(!transparent){
      const bg=getComputedStyle(canvas.parentElement)
      const daylight=canvas.parentElement.classList.contains('daylight')
      const grad=daylight?p.createLinearGradient(0,0,0,img.height):
        p.createRadialGradient(img.width/2,img.height*.44,0,img.width/2,img.height*.44,Math.max(img.height,img.width)*.76)
      if(daylight){
        grad.addColorStop(0,'#acbed0')
        grad.addColorStop(.69,'#dfe6eb')
        grad.addColorStop(.76,'#f5f9fa')
        grad.addColorStop(.87,'#afc2d4')
        grad.addColorStop(1,'#b5cadf')
      }else{
        grad.addColorStop(0,bg.getPropertyValue('--center').trim())
        grad.addColorStop(1,bg.getPropertyValue('--edge').trim())
      }
      p.fillStyle=grad;p.fillRect(0,0,img.width,img.height)
    }
    p.drawImage(canvas,0,0)
    pad.visible=was
    this.dirty=true
    return new Promise((resolve,reject)=>img.toBlob(blob=>blob?resolve(blob):reject(Error('Could not render the image')),'image/'+format,.97))
  }
  async capture(width,height,run){
    const r=this.renderer,ratio=r.getPixelRatio(),size=r.getSize(new T.Vector2())
    const cam=this.camera.clone(),center=this.controls.target.clone()
    const offset=cam.position.clone().sub(center),axis=new T.Vector3(0,1,0)
    const action=this.action,paused=action?.paused,pos=action?.time
    const original=this.model,faces=original.meshes.map(m=>m.morphTargetInfluences?.slice())
    this.capturing=true
    try{
      r.setPixelRatio(1)
      r.setSize(width,height,false)
      const aspect=width/height
      if(aspect<cam.aspect)cam.zoom*=aspect/cam.aspect
      cam.aspect=aspect;cam.updateProjectionMatrix()
      return await run((time,angle,format,alpha=false)=>{
        if(original!==this.model)throw Error('The active model changed.')
        if(time!=null)this.seek(time)
        cam.position.copy(offset).applyAxisAngle(axis,angle).add(center)
        cam.lookAt(center)
        return this.png(alpha,format,cam)
      })
    }finally{
      if(action&&this.action===action){this.seek(pos);action.paused=paused}
      if(original===this.model)faces.forEach((v,i)=>{if(v)original.meshes[i].morphTargetInfluences.splice(0,v.length,...v)})
      r.setPixelRatio(ratio)
      const w=this.canvas.clientWidth||size.x,h=this.canvas.clientHeight||size.y
      r.setSize(w,h,false)
      this.camera.aspect=w/h;this.camera.updateProjectionMatrix()
      this.capturing=false;this.dirty=true
    }
  }
  async glb(clips=this.clip?[this.clip]:[]) {
    return exportGLB(this.model,clips)
  }
}

export async function exportGLB(model,clips) {
  const exporter=new GLTFExporter()
  // Unity lists the most influential bone first, which is not necessarily the
  // root. glTF can infer a common ancestor when the optional hint is absent.
  exporter.register(writer=>({afterParse(){
    for (const skin of writer.json.skins||[])delete skin.skeleton
  }}))
  const hidden=new Set(model.meshes.filter(m=>!m.visible).map(m=>m.name))
  if(hidden.size===model.meshes.length)throw Error('Select a visible part first')
  const animations=clips.map(c=>c.clone())
  for(const c of animations)c.tracks=c.tracks.filter(t=>!hidden.has(t.name.split('.')[0]))
  // Bake the viewer's X reflection into the clone and the animation curves.
  // Skinned nodes can then live at scene level with identity transforms.
  const root=clone(model.root), output=new T.Scene(), skinned=[], geometries=[]
  const flip=new T.Matrix4().makeScale(-1,1,1)
  root.scale.x=1
  output.add(root)
  root.traverse(n=>{
    n.position.x*=-1
    n.quaternion.y*=-1
    n.quaternion.z*=-1
    if(!n.isMesh||!n.visible)return
    const g=n.geometry=n.geometry.clone()
    geometries.push(g)
    for(const a of [g.attributes.position,g.attributes.normal,...(g.morphAttributes.position||[])]){
      for(let i=0;i<a.count;i++)a.setX(i,-a.getX(i))
    }
    const indices=g.index.array
    for(let i=0;i<indices.length;i+=3){
      const tmp=indices[i];indices[i]=indices[i+2];indices[i+2]=tmp
    }
    if(n.isSkinnedMesh){
      n.skeleton.boneInverses=n.skeleton.boneInverses.map(b=>b.clone().premultiply(flip).multiply(flip))
      skinned.push(n)
    }
  })
  for(const n of skinned)output.add(n)
  for(const c of animations)for(const track of c.tracks){
    const v=track.values
    if(track.name.endsWith('.position'))for(let i=0;i<v.length;i+=3)v[i]*=-1
    if(track.name.endsWith('.quaternion'))for(let i=0;i<v.length;i+=4){v[i+1]*=-1;v[i+2]*=-1}
  }
  try {
    const bin=await exporter.parseAsync(output,{binary:true,onlyVisible:true,trs:true,
      animations:animations.filter(c=>c.tracks.length)})
    return new Blob([bin],{type:'model/gltf-binary'})
  } finally {geometries.forEach(g=>g.dispose())}
}
