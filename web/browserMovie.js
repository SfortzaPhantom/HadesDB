import {ArrayBufferTarget, Muxer} from 'mp4-muxer'

// WebCodecs and the MP4 container both hold data in the browser's memory.
const maxBytes = 256 * 1024 * 1024

async function encoderConfig(width, height, fps) {
  if (!globalThis.VideoEncoder?.isConfigSupported || !globalThis.VideoFrame || !globalThis.createImageBitmap) {
    throw Error('This browser needs WebCodecs to export MP4. Try Chrome or Edge over HTTPS.')
  }
  // Choose an AVC level by picture size and macroblocks per second. Asking
  // for a 4K encoder even on small exports rules out many mobile devices.
  const blocks = Math.ceil(width / 16) * Math.ceil(height / 16)
  const levels = [
    [3600, 108000, '1f'], [8192, 245760, '28'], [8704, 522240, '2a'],
    [36864, 983040, '33'], [36864, 2073600, '34']
  ]
  const level = levels.find(([size, rate]) => blocks <= size && blocks * fps <= rate)[2]
  const bitrate = Math.min(48000000, Math.max(1000000, Math.round(width * height * fps * .18)))
  for (const profile of ['4200', '4d00', '6400']) {
    const config = {
      codec: 'avc1.' + profile + level, width, height, framerate: fps, bitrate,
      avc: {format: 'avc'}
    }
    if ((await VideoEncoder.isConfigSupported(config)).supported) return config
  }
  throw Error('H.264 encoding is unavailable at this size and frame rate. Try HD at 30 fps in Chrome or Edge.')
}

export async function browserMovie({width, height}, fps, frames, source, progress, signal) {
  signal.throwIfAborted()
  if (![width, height, frames].every(Number.isInteger) || width % 2 || height % 2 ||
      width < 2 || height < 2 || width > 3840 || height > 3840 || width * height > 3840 * 2160 ||
      ![15, 24, 30, 60].includes(fps) || frames < 1 || frames > fps * 600) {
    throw Error('Choose an even resolution up to 4K and a duration of at most 10 minutes.')
  }
  const config = await encoderConfig(width, height, fps)
  const target = new ArrayBufferTarget()
  const muxer = new Muxer({
    target,
    video: {codec: 'avc', width, height, frameRate: fps},
    fastStart: {expectedVideoChunks: frames}
  })
  let bytes = 0, written = 0, failure
  const encoder = new VideoEncoder({
    output(chunk, metadata) {
      if (failure) return
      bytes += chunk.byteLength
      if (bytes > maxBytes) {
        failure = Error('This browser export exceeds 256 MB. Try a lower resolution or a shorter video.')
        return
      }
      try {
        muxer.addVideoChunk(chunk, metadata)
        written++
      } catch (error) {
        failure = error
      }
    },
    error(error) {
      failure = Error('H.264 encoding failed. Try a lower resolution or frame rate. ' + error.message)
    }
  })
  const timestamp = index => Math.round(index * 1000000 / fps)
  const close = () => {
    if (encoder.state !== 'closed') encoder.close()
  }
  signal.addEventListener('abort', close, {once: true})
  try {
    signal.throwIfAborted()
    encoder.configure(config)
    for (let i = 0; i < frames;) {
      signal.throwIfAborted()
      if (failure) throw failure
      const {blob, count} = await source(i)
      if (!Number.isInteger(count) || count < 1 || count > 300 || i + count > frames || !blob) {
        throw Error('Unexpected image sequence while rendering MP4.')
      }
      const image = await createImageBitmap(blob)
      try {
        if (image.width !== width || image.height !== height) throw Error('Unexpected video frame size.')
        const end = i + count
        while (i < end) {
          // A slideshow can submit hundreds of frames per bitmap. Bound
          // outstanding frames before allocating another full-size surface.
          if (encoder.encodeQueueSize >= 4) await encoder.flush()
          signal.throwIfAborted()
          if (failure) throw failure
          const frame = new VideoFrame(image, {timestamp: timestamp(i), duration: timestamp(i + 1) - timestamp(i)})
          try {
            encoder.encode(frame, {keyFrame: i % (2 * fps) === 0})
          } finally {
            frame.close()
          }
          i++
        }
      } finally {
        image.close()
      }
      progress('Rendering MP4 · ' + i + ' / ' + frames + ' frames', i / frames)
    }
    await encoder.flush()
    if (failure) throw failure
    if (written !== frames) throw Error('The H.264 encoder dropped frames. Try a lower frame rate.')
    muxer.finalize()
    return new Blob([target.buffer], {type: 'video/mp4'})
  } catch (error) {
    signal.throwIfAborted()
    throw failure || error
  } finally {
    signal.removeEventListener('abort', close)
    close()
  }
}
