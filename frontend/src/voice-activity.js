const sampleRate = 16000
const preRoll = 4800
const silenceThreshold = 24_000

export class VoiceActivity {
  constructor({onSpeech,onSilence,onLevel,hasPriorSpeech = false}) {
    this.onSpeech = onSpeech
    this.onSilence = onSilence
    this.started = hasPriorSpeech
    this.onLevel = onLevel
    this.floor = .004
    this.voiced = 0
    this.quiet = 0
    this.buffer = []
    this.bufferSize = 0
    this.finished = false
  }

  push(samples) {
    if (this.finished || !samples.length) return []
    const level = Math.sqrt(samples.reduce((sum,sample) => sum + sample*sample,0)/samples.length)
    this.onLevel?.(level)
    const audible = level > Math.max(.017, this.floor*3)
    if (!this.started) {
      this.buffer.push(samples)
      this.bufferSize += samples.length
      while (this.bufferSize > preRoll) this.bufferSize -= this.buffer.shift().length
      this.voiced = audible ? this.voiced + samples.length : 0
      // Let steady background noise settle without treating brief clicks as speech.
      if (!audible || this.voiced <= 640) this.floor = .96*this.floor + .04*Math.min(level,.024)
      if (this.voiced < sampleRate*.18) return []
      this.started = true
      this.onSpeech()
      return this.buffer.splice(0)
    }
    this.quiet = audible ? 0 : this.quiet+samples.length
    if (this.quiet >= silenceThreshold) {
      this.finished = true
      this.onSilence()
    }
    return [samples]
  }
}
