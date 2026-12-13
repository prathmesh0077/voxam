class VoxamPcm extends AudioWorkletProcessor {
  constructor(options) {
    super()
    this.samples = new Float32Array(options.processorOptions?.frameSize ?? 16000)
    this.size = 0
    this.port.onmessage = () => this.flush(true)
  }

  flush(flushed = false) {
    const samples = this.samples.slice(0,this.size)
    this.port.postMessage({samples,flushed},[samples.buffer])
    this.size = 0
  }

  process(inputs) {
    const channel = inputs[0]?.[0]
    if (channel) {
      for (const sample of channel) {
        this.samples[this.size++] = sample
        if (this.size === this.samples.length) this.flush()
      }
    }
    return true
  }
}
registerProcessor('voxam-pcm',VoxamPcm)
