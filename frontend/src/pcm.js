import workletUrl from './recorder-worklet.js?url&no-inline'

export function wav(samples) {
  const bytes = new ArrayBuffer(44 + samples.length * 2)
  const view = new DataView(bytes)
  const ascii = (offset, text) => [...text].forEach((char,i) => view.setUint8(offset+i,char.charCodeAt(0)))
  ascii(0,'RIFF'); view.setUint32(4,bytes.byteLength-8,true); ascii(8,'WAVE')
  ascii(12,'fmt '); view.setUint32(16,16,true); view.setUint16(20,1,true); view.setUint16(22,1,true)
  view.setUint32(24,16000,true); view.setUint32(28,32000,true); view.setUint16(32,2,true)
  view.setUint16(34,16,true); ascii(36,'data'); view.setUint32(40,bytes.byteLength-44,true)
  for (let i=0;i<samples.length;i++) {
    const sample = Math.max(-1,Math.min(1,samples[i]))
    view.setInt16(44+i*2,sample < 0 ? sample*32768 : sample*32767,true)
  }
  return bytes
}

export class Recorder {
  static async open(upload,onInterrupted,{stream:provided,activity} = {}) {
    const stream = provided ?? await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,
      noiseSuppression:true,autoGainControl:true},video:false})
    const context = new AudioContext({sampleRate:16000})
    try {
      await context.audioWorklet.addModule(workletUrl)
      const node = new AudioWorkletNode(context,'voxam-pcm',{processorOptions:{frameSize:activity ? 320 : 16000}})
      const source = context.createMediaStreamSource(stream)
      const silent = context.createGain()
      silent.gain.value = 0
      node.connect(silent).connect(context.destination)
      const recorder = new Recorder(stream,context,source,node,upload,activity,!provided)
      if (!provided) for (const track of stream.getAudioTracks()) track.addEventListener('ended', () => onInterrupted?.())
      await context.resume()
      return recorder
    } catch (error) {
      if (!provided) stream.getTracks().forEach(track => track.stop())
      await context.close()
      throw error
    }
  }

  constructor(stream,context,source,node,upload,activity,ownsStream) {
    this.stream = stream
    this.context = context
    this.source = source
    this.node = node
    this.upload = upload
    this.queue = []
    this.ownsStream = ownsStream
    this.frame = new Float32Array(16000)
    this.frameSize = 0
    node.port.onmessage = ({data}) => {
      if (data.samples?.length) {
        for (const samples of activity ? activity.push(data.samples) : [data.samples]) this.append(samples)
      }
      if (data.flushed) {
        this.flushFrame()
        this.resolveFlush?.()
      }
    }
  }

  append(samples) {
    for (let offset=0;offset<samples.length;) {
      const count = Math.min(samples.length-offset,this.frame.length-this.frameSize)
      this.frame.set(samples.subarray(offset,offset+count),this.frameSize)
      this.frameSize += count
      offset += count
      if (this.frameSize === this.frame.length) this.flushFrame()
    }
  }

  flushFrame() {
    if (!this.frameSize) return
    this.queue.push(wav(this.frame.subarray(0,this.frameSize)))
    this.frameSize = 0
    this.drain().catch(() => {})
  }

  start() {this.source.connect(this.node)}

  async drain() {
    if (this.sending) return this.sending
    this.sending = (async () => {
      while (this.queue.length) {
        await this.upload(this.queue[0])
        this.queue.shift()
      }
    })()
    try {await this.sending}
    finally {this.sending = null}
  }

  async stop() {
    this.stopping ??= this.closeMicrophone()
    await this.stopping
    await this.drain()
  }

  async closeMicrophone() {
    if (this.context.state !== 'closed') {
      try {
        this.source.disconnect()
        await new Promise(resolve => {
          const timeout = setTimeout(resolve,400)
          this.resolveFlush = () => {clearTimeout(timeout); resolve()}
          this.node.port.postMessage('flush')
        })
      } finally {
        if (this.ownsStream) this.stream.getTracks().forEach(track => track.stop())
        await this.context.close()
      }
    }
  }

  cancel() {
    if (this.ownsStream) this.stream.getTracks().forEach(track => track.stop())
    this.node.port.onmessage = null
    this.queue = []
    if (this.context.state !== 'closed') this.context.close().catch(() => {})
  }
}
