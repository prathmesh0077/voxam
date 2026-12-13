import {useReducedMotion} from './motion'
import React, {useEffect, useId, useRef} from 'react'

export function ExaminerAvatar({state = 'idle', analyser}) {
  const id = 'examiner-'+useId().replace(/\W/g,'')
  const orb = useRef(null)

  const reduced = useReducedMotion()
  useEffect(() => {
    if (state !== 'speaking' || !analyser || reduced) return
    const avatar = orb.current
    const waveform = new Float32Array(analyser.fftSize)
    let frame
    let level = 0

    function animate() {
      analyser.getFloatTimeDomainData(waveform)
      const volume = Math.sqrt(waveform.reduce((sum,value) => sum + value * value,0) / waveform.length)
      level += (Math.min(1,volume * 8) - level) * .37
      avatar.style.setProperty('--voice-level',level)
      frame = requestAnimationFrame(animate)
    }

    frame = requestAnimationFrame(animate)
    return () => {
      cancelAnimationFrame(frame)
      avatar.style.removeProperty('--voice-level')
    }
  },[state,analyser,reduced])

  return <div ref={orb} className="voice-agent" data-state={state} data-analyser={!!analyser} aria-hidden="true">
    <OrbGrain id={id+'-noise'} frequency=".72" octaves="4"/>
    <OrbGrain id={id+'-grain'} frequency="3.2" octaves="1"/>
    <div className="agent-shine"/>
    <div className="agent-eyes"><span/><span/></div>
    <div className="agent-mouth"/>
  </div>
}

function OrbGrain({id,frequency,octaves}) {
  return <svg className="agent-grain" width="100%" height="100%" focusable="false">
    <defs><filter id={id} x="0%" y="0%" width="100%" height="100%">
      <feTurbulence type="fractalNoise" baseFrequency={frequency} numOctaves={octaves} stitchTiles="stitch"/>
      <feColorMatrix type="saturate" values="0"/>
    </filter></defs>
    <rect width="100%" height="100%" filter={'url(#'+id+')'}/>
  </svg>
}
