import {describe,expect,it} from 'vitest'
import {wav} from './pcm'

describe('answer audio', () => {
  it('sends 16 kHz mono PCM in an independently decodable WAV part', () => {
    const bytes = new DataView(wav([-1,0,1]))
    expect(bytes.getUint32(0)).toBe(0x52494646)
    expect(bytes.getUint16(22,true)).toBe(1)
    expect(bytes.getUint32(24,true)).toBe(16000)
    expect(bytes.getUint32(40,true)).toBe(6)
    expect(bytes.getInt16(44,true)).toBe(-32768)
    expect(bytes.getInt16(48,true)).toBe(32767)
  })
})
