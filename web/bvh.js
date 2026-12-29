import {Euler, Matrix4, Quaternion, Vector3} from 'three'

// Keep the names and X reflection used by the viewer's GLB export. Use the
// original node transforms, independent of the current playback position.
function hierarchy(model, clip) {
  const tracks = new Map(clip.tracks.map(track => [track.name, track]))
  const joints = model.data.nodes.map((node, i) => {
    const name = model.nodes[i].name
    const sample = property => tracks.get(name + '.' + property)?.createInterpolant()
    return {
      name, children: [], parent: null,
      position: new Vector3().fromArray(node.position),
      rotation: new Quaternion().fromArray(node.rotation).normalize(),
      scale: new Vector3().fromArray(node.scale),
      move: sample('position'), turn: sample('quaternion'), resize: sample('scale'),
      matrix: new Matrix4(), orientation: new Quaternion(), offset: new Vector3(),
      previous: [0, 0, 0]
    }
  })
  const keep = new Set(model.data.parts.flatMap(part => part.bones || []))
  for (let i = joints.length - 1; i >= 0; i--) {
    const joint = joints[i]
    if (joint.move || joint.turn || joint.resize) keep.add(i)
    if (keep.has(i) && model.data.nodes[i].parent >= 0) keep.add(model.data.nodes[i].parent)
  }
  const roots = []
  joints.forEach((joint, i) => {
    if (!keep.has(i)) return
    const parent = joints[model.data.nodes[i].parent]
    if (parent) {
      joint.parent = parent
      parent.children.push(joint)
    } else roots.push(joint)
  })
  return roots
}

function update(joint, time, position) {
  if (time !== null) {
    if (joint.move) joint.position.fromArray(joint.move.evaluate(time))
    if (joint.turn) joint.rotation.fromArray(joint.turn.evaluate(time)).normalize()
    if (joint.resize) joint.scale.fromArray(joint.resize.evaluate(time))
  }
  joint.matrix.compose(joint.position, joint.rotation, joint.scale)
  joint.orientation.copy(joint.rotation)
  const parent = joint.parent
  if (parent) {
    joint.matrix.premultiply(parent.matrix)
    joint.orientation.premultiply(parent.orientation)
  }
  // BVH lacks scale channels. Fold inherited scale into each local offset
  // by expressing the world-space displacement in the parent's rigid axes.
  position.setFromMatrixPosition(joint.matrix)
  if (parent) {
    position.sub(new Vector3().setFromMatrixPosition(parent.matrix))
    position.applyQuaternion(parent.orientation.clone().invert())
  }
  position.x *= -1
}

function number(value) {
  if (!Number.isFinite(value)) throw Error('This animation contains an invalid transform.')
  return String(Math.round(value * 1e6) / 1e6)
}

export async function bvh(model, clip, fps, progress, signal) {
  const roots = hierarchy(model, clip)
  const frames = Math.max(1, Math.round(clip.duration * fps)) + 1
  const lines = ['HIERARCHY'], joints = []
  function write(joint, depth) {
    const indent = '  '.repeat(depth)
    const name = joint ? joint.name.replace(/[^\w-]/g, '_') : 'Hades'
    const children = joint ? joint.children : roots
    if (joint) {
      joints.push(joint)
      update(joint, null, joint.offset)
    }
    const offset = joint ? joint.offset.toArray().map(number).join(' ') : '0 0 0'
    lines.push(indent + (depth ? 'JOINT ' : 'ROOT ') + name, indent + '{',
      indent + '  OFFSET ' + offset,
      indent + '  CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation')
    for (const child of children) write(child, depth + 1)
    if (!children.length) {
      lines.push(indent + '  End Site', indent + '  {', indent + '    OFFSET 0 0.01 0', indent + '  }')
    }
    lines.push(indent + '}')
  }
  if (!roots.length) throw Error('This clip has no skeleton. Use JSON for facial animation.')
  write(roots.length === 1 ? roots[0] : null, 0)
  if (frames * joints.length > 2000000) throw Error('Choose a lower frame rate for this skeleton.')
  lines.push('MOTION', 'Frames: ' + frames, 'Frame Time: ' + (1 / fps).toFixed(10))
  const position = new Vector3(), rotation = new Quaternion(), euler = new Euler()
  for (let i = 0; i < frames; i++) {
    if (i % 30 === 0) {
      progress('Writing BVH · ' + i + ' / ' + frames + ' samples', i / frames)
      await new Promise(resolve => setTimeout(resolve, 0))
      signal.throwIfAborted()
    }
    const sample = roots.length > 1 ? ['0 0 0 0 0 0'] : []
    for (const joint of joints) {
      update(joint, Math.min(clip.duration, i / fps), position)
      position.sub(joint.offset)
      sample.push(number(position.x), number(position.y), number(position.z))
      const {x, y, z, w} = joint.rotation
      euler.setFromQuaternion(rotation.set(x, -y, -z, w), 'ZXY')
      const angles = [euler.z, euler.x, euler.y]
      for (let axis = 0; axis < 3; axis++) {
        const degrees = angles[axis] * 180 / Math.PI
        const turns = Math.round((joint.previous[axis] - degrees) / 360)
        const continuous = degrees + turns * 360
        joint.previous[axis] = continuous
        sample.push(number(continuous))
      }
    }
    lines.push(sample.join(' '))
  }
  return new Blob([lines.join('\n') + '\n'], {type: 'text/plain'})
}

export function motionJSON(model, clip) {
  // Three.js can parse this as an AnimationClip. Keep the corresponding
  // bind transforms and blend shape names for import into a separate rig.
  const data = clip.toJSON()
  data.rig = {
    source: model.key,
    rootScale: model.root.scale.toArray(),
    nodes: model.data.nodes.map((node, i) => ({...node, target: model.nodes[i].name})),
    morphs: model.meshes.flatMap((mesh, i) => mesh.morphTargetDictionary ?
      [{target: mesh.name, node: model.data.parts[i].node, shapes: mesh.morphTargetDictionary}] : [])
  }
  return new Blob([JSON.stringify(data)], {type: 'application/json'})
}
