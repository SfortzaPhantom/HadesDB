import * as T from 'three'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import {OBJExporter} from 'three/addons/exporters/OBJExporter.js'
import {strToU8,zipSync} from 'three/addons/libs/fflate.module.js'
import {gameGLB,movie} from './export.js'
import {loadModel} from './model.js'
import {Stage} from './stage.js'

export async function inspectGLB(file){
  if(file.size<20||file.size>384*1024*1024)throw Error('Choose a GLB up to 384 MiB.')
  const header=new DataView(await file.slice(0,20).arrayBuffer())
  const length=header.getUint32(12,true)
  if(header.getUint32(0,true)!==0x46546c67||header.getUint32(4,true)!==2||
     header.getUint32(8,true)!==file.size||header.getUint32(16,true)!==0x4e4f534a||
     length%4||length>file.size-20||length>32*1024*1024)throw Error('Invalid GLB 2.0 header.')
  const doc=JSON.parse(await file.slice(20,20+length).text())
  if(doc.asset?.version!=='2.0')throw Error('Expected glTF 2.0.')
  for(const item of [...doc.buffers||[],...doc.images||[]]){
    if(item.uri&&!/^data:(?:image\/(?:png|jpeg|webp)|application\/(?:octet-stream|gltf-buffer));base64,/i.test(item.uri))
      throw Error('This GLB references an external resource. Choose a self-contained file.')
  }
  const offset=20+length
  let binary=null
  if(offset<file.size){
    const chunk=new DataView(await file.slice(offset,offset+8).arrayBuffer())
    const size=chunk.getUint32(0,true)
    if(chunk.getUint32(4,true)!==0x004e4942||size%4||offset+8+size!==file.size||
       !doc.buffers?.[0]||doc.buffers[0].uri||size-doc.buffers[0].byteLength>3||
       size<doc.buffers[0].byteLength)throw Error('Invalid or incomplete GLB binary chunk.')
    binary=file.slice(offset+8,offset+8+doc.buffers[0].byteLength)
  }
  if(doc.buffers?.some((b,i)=>!b.uri&&(i||!binary)))throw Error('Missing GLB buffer.')
  return {doc,binary,clips:(doc.animations||[]).map((clip,i)=>clip.name||'Animation '+(i+1))}
}

async function unpackGLB({doc,binary}){
  const copy=structuredClone(doc)
  const files={}
  if(binary){
    copy.buffers[0].uri='model.bin'
    files['model.bin']=new Uint8Array(await binary.arrayBuffer())
  }
  files['model.gltf']=strToU8(JSON.stringify(copy,null,2))
  return new Blob([zipSync(files,{level:0})],{type:'application/zip'})
}

function importedModel(root){
  const meshes=[],materials=new Set(),textures=new Set()
  root.traverse(node=>{
    if(!node.isMesh)return
    meshes.push(node)
    for(const material of [node.material].flat()){
      materials.add(material)
      for(const field of Object.values(material))if(field?.isTexture)textures.add(field)
    }
  })
  const mixer=new T.AnimationMixer(root)
  function dispose(){
    mixer.stopAllAction()
    mixer.uncacheRoot(root)
    for(const mesh of meshes){mesh.geometry.dispose();mesh.skeleton?.dispose()}
    for(const material of materials)material.dispose()
    for(const texture of textures){texture.dispose();texture.image?.close?.()}
    root.removeFromParent()
  }
  return {root,meshes,mixer,dispose,bounds:()=>new T.Box3().setFromObject(root,true)}
}

export async function convertGLB(job,progress,signal){
  if(job.format==='gltf')return unpackGLB(job.info)
  const manager=new T.LoadingManager()
  manager.setURLModifier(url=>{
    if(!url.startsWith('blob:')&&!url.startsWith('data:'))throw Error('External GLB resources are unavailable.')
    return url
  })
  const loader=new GLTFLoader(manager)
  // Embedded textures are browser-local image URLs. Use the same image loader
  // as the viewer, including under the private server's restrictive CSP.
  loader.register(parser=>{
    parser.textureLoader=new T.TextureLoader(manager)
    return {name:'HadesEmbeddedImages'}
  })
  const gltf=await loader.parseAsync(await job.file.arrayBuffer(),'')
  const model=importedModel(gltf.scene)
  let stage
  try{
    signal.throwIfAborted()
    if(!model.meshes.length)throw Error('The GLB contains no visible mesh.')
    if(job.format==='obj'){
      const obj=new OBJExporter().parse(model.root)
      return new Blob([obj],{type:'text/plain'})
    }
    const clip=gltf.animations[job.clip]
    const canvas=document.createElement('canvas')
    const parent=document.createElement('div')
    parent.className='daylight'
    parent.append(canvas)
    stage=new Stage(canvas,()=>{})
    stage.setModel(model)
    stage.pad.visible=false
    const light=new T.DirectionalLight(0xffffff,1.8)
    light.position.set(1,2,3)
    stage.scene.add(light,new T.HemisphereLight(0xffffff,0xdfebff,1.6))
    const [width,height]=job.size.split('x').map(Number)
    stage.camera.aspect=width/height
    stage.camera.updateProjectionMatrix()
    if(clip&&job.format==='mp4'){
      stage.playClip(clip)
      stage.playing=false
    }
    stage.frame()
    const fps=30,frames=Math.max(1,Math.round((clip?.duration||6)*fps))
    if(frames>fps*600)throw Error('Choose a clip up to 10 minutes.')
    return await stage.capture(width,height,async render=>{
      if(job.format==='png')return render(null,0,'png',true)
      return movie({width,height},fps,frames,async i=>{
        const angle=clip?0:2*Math.PI*i/frames
        return {blob:await render(clip?i/fps:null,angle,'jpeg'),count:1}
      },progress,signal)
    })
  }finally{
    if(stage)stage.dispose()
    else model.dispose()
  }
}

export async function convertGameModel(job,progress,signal){
  const model=await loadModel(job.variant.key,{signal})
  try{
    job.note=model.data.warnings.join(' · ')
    return await gameGLB(model,false,job.scope,progress,signal)
  }finally{model.dispose()}
}
