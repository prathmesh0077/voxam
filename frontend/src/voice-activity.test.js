import {expect,it,vi} from 'vitest'
import {VoiceActivity} from './voice-activity'

function frames(gate,count,level) {
  return Array.from({length:count},() => gate.push(new Float32Array(320).fill(level))).flat()
}

it('ignores silence and short noise spikes, then preserves speech onset and waits through a natural pause', () => {
  const onSpeech = vi.fn()
  const onSilence = vi.fn()
  const gate = new VoiceActivity({onSpeech,onSilence})
  expect(frames(gate,100,.005)).toHaveLength(0)
  frames(gate,3,.08)
  frames(gate,5,.002)
  expect(onSpeech).not.toHaveBeenCalled()
  const speech = frames(gate,10,.05)
  expect(onSpeech).toHaveBeenCalledOnce()
  expect(speech.length).toBeGreaterThan(10)
  frames(gate,35,0)
  expect(onSilence).not.toHaveBeenCalled()
  frames(gate,12,.04)
  frames(gate,75,0)
  expect(onSilence).toHaveBeenCalledOnce()
  expect(frames(gate,5,.07)).toHaveLength(0)
})

it('automatically closes an already saved answer after reconnecting into silence', () => {
  const onSilence = vi.fn()
  const gate = new VoiceActivity({onSpeech:vi.fn(),onSilence,hasPriorSpeech:true})
  frames(gate,75,0)
  expect(onSilence).toHaveBeenCalledOnce()
})
