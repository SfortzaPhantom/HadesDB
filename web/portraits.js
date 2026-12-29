import {Scene,PerspectiveCamera,WebGLRenderer} from 'three'
import {loadModel, portraitView} from './model.js'
const renderer=new WebGLRenderer({antialias:true,alpha:true})
renderer.setSize(144,144)
const camera=new PerspectiveCamera(25,1)
const scene=new Scene()
window.portrait=async key=>{
  const model=await loadModel(key,{preview:true})
  try {
    scene.add(model.root)
    portraitView(model,camera)
    renderer.render(scene,camera)
    return renderer.domElement.toDataURL('image/webp',0.91)
  } finally {model.dispose()}
}
