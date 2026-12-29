import * as T from 'three'
import {assetURL,fetchData,hosted} from './source.js'
export {fetchData}

export async function readClip(model,clip,lock,signal){
  const data=await fetchData('/api/clip/'+model.key+'/'+clip.id+'?lock='+Number(lock),signal)
  if(hosted&&lock){
    for(const track of data.tracks){
      if(track.property!=='position'||model.data.nodes[track.node].name.toLowerCase()!=='root')continue
      for(let i=3;i<track.values.length;i+=3){
        track.values[i]=track.values[0]
        track.values[i+2]=track.values[2]
      }
    }
  }
  return data
}

function unpack(buffer) {
  const length = new DataView(buffer).getUint32(0, true)
  const data = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, length)))
  const read = ([offset,size], Type=Float32Array) => new Type(buffer, 4+length+offset, size)
  return {data,read}
}

function geometry(part, read) {
  const g = new T.BufferGeometry()
  const a = part.attrs
  for (const [name,n] of Object.entries({position:3,normal:3,uv:2,uv1:2,skinWeight:4})) {
    if (a[name]) g.setAttribute(name,new T.BufferAttribute(read(a[name]),n))
  }
  if (a.skinIndex) g.setAttribute('skinIndex',new T.Uint16BufferAttribute(read(a.skinIndex,Uint32Array),4))
  g.setIndex(new T.BufferAttribute(read(a.index,Uint32Array),1))
  let start=0
  part.groups.forEach((size,i)=>{
    g.addGroup(start,size,Math.max(0,Math.min(i,part.materials.length-1)))
    start+=size
  })
  if (!a.normal) g.computeVertexNormals()
  g.morphTargetsRelative=true
  if (part.shapes.length) g.morphAttributes.position=part.shapes.map((s,i)=>{
    const d = new Float32Array(part.vertices*3)
    const deltas = read(s.deltas)
    read(s.indices,Uint32Array).forEach((index,i)=>d.set(deltas.subarray(i*3,i*3+3),index*3))
    const attr = new T.BufferAttribute(d,3)
    attr.name=T.PropertyBinding.sanitizeNodeName(s.name)+'_'+i
    return attr
  })
  return g
}

// View-space cel lighting keeps authored diffuse maps readable from every camera angle.
function surface(desc, texture, uniforms) {
  const mat = new T.MeshStandardMaterial({
    name:desc.name, map:texture||null, color:desc.color, side:desc.doubleSided?T.DoubleSide:T.FrontSide,
    roughness:1, metalness:0, opacity:desc.opacity??1, alphaTest:desc.alphaTest||0,
    transparent:!!desc.transparent, depthWrite:!desc.transparent
  })
  const isHair=/^hair/i.test(desc.name)
  // Pupil highlights are RGB light maps, often with a completely white alpha channel.
  if (desc.pupilHighlight && texture) {
    // Keep an existing alpha mask. Where the source is opaque, derive the
    // highlight's alpha from its intensity, including in exported materials.
    const canvas=document.createElement('canvas'), p=canvas.getContext('2d')
    canvas.width=texture.image.width;canvas.height=texture.image.height
    p.drawImage(texture.image,0,0)
    const pixels=p.getImageData(0,0,canvas.width,canvas.height)
    let opaque=true
    for(let i=3;i<pixels.data.length;i+=4)if(pixels.data[i]<230){opaque=false;break}
    if(opaque){
      for(let i=3;i<pixels.data.length;i+=4)pixels.data[i]=pixels.data[i-1]
      p.putImageData(pixels,0,0)
      const map=new T.CanvasTexture(canvas)
      map.colorSpace=T.SRGBColorSpace
      map.wrapS=map.wrapT=T.RepeatWrapping
      map.repeat.copy(texture.repeat);map.offset.copy(texture.offset)
      mat.map=map
      mat.opacity=.65
    }
  }
  mat.onBeforeCompile = shader=>{
    Object.assign(shader.uniforms, uniforms)
    shader.uniforms.hairLight={value:isHair?1:0}
    shader.fragmentShader='uniform float exposure; uniform float angleLight; uniform float unlit; uniform float hairLight;\n'+
      shader.fragmentShader.replace('#include <opaque_fragment>', `
      vec3 sun = normalize(vec3(sin(angleLight),0.72,cos(angleLight)));
      float dotNLag = dot(normal,sun);
      float band = smoothstep(-0.02,0.12,dotNLag);
      vec3 lightAG = mix(vec3(0.59,0.6,0.71),vec3(1.02,1.01,1.01),band) + 0.1*max(dotNLag,0.);
      float softBand = smoothstep(0.32,0.47,dotNLag);
      vec3 hairAG = vec3(.34,.32,.4) + .28*softBand + .53*max(dotNLag,0.);
      lightAG = mix(lightAG, hairAG, hairLight);
      float rimAG = pow(1.-abs(dot(normal,normalize(vViewPosition))),4.);
      outgoingLight = mix(diffuseColor.rgb * lightAG + rimAG*vec3(0.08,0.1,0.12),diffuseColor.rgb,unlit) * exposure;
      #include <opaque_fragment>`)
  }
  return mat
}

export async function loadModel(key, {signal, preview=false, progress=()=>{}}={}) {
  const suffix = preview?'?preview=1':''
  const {data,read}=unpack(await fetchData('/api/model/'+key+suffix, signal, true))
  const root = new T.Group()
  root.name='Aether Gazer'
  root.scale.x=-1
  const uniforms={exposure:{value:1},angleLight:{value:-0.55},unlit:{value:0}}
  const nodes=data.nodes.map((n,i)=>{
    const b=new T.Bone()
    b.name=T.PropertyBinding.sanitizeNodeName(n.name)+'_'+i
    b.position.fromArray(n.position)
    b.quaternion.fromArray(n.rotation).normalize()
    b.scale.fromArray(n.scale)
    return b
  })
  data.nodes.forEach((n,i)=>(nodes[n.parent]||root).add(nodes[i]))
  const textures=new Map()
  const loader=new T.TextureLoader()
  const unique=[...new Set(data.materials.flatMap(m=>[m.texture,m.secondLayer?.texture]).filter(Boolean))]
  let done=0
  await Promise.all(unique.map(async id=>{
    try {
      const t=await loader.loadAsync(assetURL('/api/texture/'+id+suffix))
      t.colorSpace=T.SRGBColorSpace
      t.wrapS=t.wrapT=T.RepeatWrapping
      t.anisotropy=4
      textures.set(id,t)
    } catch { data.warnings.push('Texture unavailable · '+id.slice(-10)) }
    progress(++done,unique.length)
  }))
  if (signal?.aborted) {
    textures.forEach(t=>t.dispose())
    signal.throwIfAborted()
  }
  const materials=data.materials.map(m=>{
    let tex=textures.get(m.texture)
    if (tex && (m.scale[0]!=1||m.scale[1]!=1||m.offset[0]||m.offset[1])) {
      tex=tex.clone()
      tex.repeat.fromArray(m.scale)
      tex.offset.fromArray(m.offset)
    }
    return surface(m,tex,uniforms)
  })
  const fallback=surface({name:'Mesh', color:'#c7d1dc',doubleSided:true}, null, uniforms)
  // Reuse the same skinned triangles so the transparent expression follows
  // the head and any morphs, including in an exported glTF primitive.
  const layers=new Map()
  function expression(index){
    if(layers.has(index))return layers.get(index)
    const desc=data.materials[index], layer=desc?.secondLayer
    const texture=textures.get(layer?.texture)?.clone()
    if(!texture)return null
    texture.channel=1
    texture.repeat.fromArray(layer.scale)
    texture.offset.fromArray(layer.offset)
    texture.wrapS=texture.wrapT=T.ClampToEdgeWrapping
    const mat=surface({name:desc.name+'_expression',color:'#ffffff',transparent:true,
      doubleSided:desc.doubleSided},texture,uniforms)
    mat.polygonOffset=true
    mat.polygonOffsetUnits=-1
    layers.set(index,mat)
    return mat
  }
  const meshes=data.parts.map((p,i)=>{
    const g=geometry(p,read)
    const mats=p.materials.length?p.materials.map(idx=>materials[idx]):[fallback]
    if(g.attributes.uv1)for(const group of [...g.groups]){
      const layer=expression(p.materials[group.materialIndex])
      if(layer)g.addGroup(group.start,group.count,mats.push(layer)-1)
    }
    const mesh=p.bones?new T.SkinnedMesh(g,mats):new T.Mesh(g,mats)
    mesh.name=T.PropertyBinding.sanitizeNodeName(p.name)+'_mesh_'+i
    mesh.visible=p.visible
    mesh.frustumCulled=false
    nodes[p.node].add(mesh)
    if (p.bones) {
      const bind=read(p.bind)
      const inverses=p.bones.map((_,j)=>new T.Matrix4().fromArray(bind,j*16))
      mesh.bind(new T.Skeleton(p.bones.map(j=>nodes[j]),inverses),new T.Matrix4())
      mesh.normalizeSkinWeights()
    }
    p.shapes.forEach((s,j)=>{mesh.morphTargetInfluences[j]=s.weight})
    return mesh
  })
  root.updateMatrixWorld(true)
  const mixer=new T.AnimationMixer(root)
  function dispose() {
    mixer.stopAllAction()
    mixer.uncacheRoot(root)
    meshes.forEach(m=>{m.geometry.dispose();m.skeleton?.dispose()})
    for (const m of [...materials,...layers.values(),fallback]) {m.map?.dispose();m.dispose()}
    textures.forEach(t=>t.dispose())
    root.removeFromParent()
  }
  function bounds(selection=meshes) {
    root.updateMatrixWorld(true)
    const boxes=new Map()
    for (const m of selection) if (m.visible)boxes.set(m,new T.Box3().setFromObject(m,true))
    const box=frameBounds(boxes)
    if (box.isEmpty())box.setFromObject(root,true)
    return box
  }
  function clipFrom(raw,name) {
    const tracks=raw.tracks.map(t=>{
      const morph=t.property.startsWith('morph')
      const target=morph?meshes[data.parts.findIndex(p=>p.node===t.node)]:nodes[t.node]
      const Track=morph?T.NumberKeyframeTrack:t.property==='quaternion'?T.QuaternionKeyframeTrack:T.VectorKeyframeTrack
      const property=morph ? t.property.replace(/\[(\d+)\]/,(_,i)=>
        '['+target.geometry.morphAttributes.position[i].name+']') : t.property
      return new Track(target.name+'.'+property,t.times,t.values)
    })
    return new T.AnimationClip(name,Math.max(raw.duration,0.001),tracks)
  }
  return {root,key,data,nodes,meshes,materials,uniforms,mixer,dispose,bounds,clipFrom}
}

// Some clips park alternate equipment far outside the stage (e.g. 1045's
// second weapon at x=95). Keep those pieces in the rig, but not in camera fit.
export function frameBounds(boxes) {
  const result=new T.Box3()
  let main, max=0
  for(const [m,b] of boxes){
    if(!/^(body|boby|bdoy)\d*_/i.test(m.name))continue
    const n=m.geometry.attributes.position.count
    if(n>max){main=b;max=n}
  }
  const anchor=main?.getCenter(new T.Vector3())
  const reach=main?.getSize(new T.Vector3()).length()*4
  for(const box of boxes.values()){
    if(!anchor||!reach||box.distanceToPoint(anchor)<=reach)result.union(box)
  }
  return result
}

export function portraitView(model,camera) {
  const faces=model.meshes.filter(m=>m.visible && /^(face|head|eyes)(\d*)_/i.test(m.name))
  const box=model.bounds(faces.length?faces:model.meshes)
  const c=box.getCenter(new T.Vector3())
  const size=box.getSize(new T.Vector3())
  const scale=Math.max(size.y,size.x,size.z,0.01)
  if (faces.length) c.y+=scale*0.05
  const dist=scale*(faces.length?1.95:1.2)/(2*Math.tan(camera.fov*Math.PI/360))
  camera.position.copy(c).add(new T.Vector3(.13,.01,1).multiplyScalar(dist))
  camera.near=dist/100
  camera.far=dist*100
  camera.lookAt(c)
  camera.updateProjectionMatrix()
}
