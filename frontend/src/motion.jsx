import React, {useLayoutEffect, useRef, useSyncExternalStore} from 'react'

const preference = window.matchMedia('(prefers-reduced-motion: reduce)')
const subscribe = callback => {
  preference.addEventListener('change',callback)
  return () => preference.removeEventListener('change',callback)
}
export const useReducedMotion = () => useSyncExternalStore(subscribe,() => preference.matches)

export function LoadingState({children}) {
  return <div className="loading-state" role="status"><span>{children}</span>
    <div className="skeleton-line" aria-hidden="true"/><div className="skeleton-line" aria-hidden="true"/>
  </div>
}

export function MotionNumber({value}) {
  const text = useRef(null)
  const previous = useRef(0)
  const reduced = useReducedMotion()
  useLayoutEffect(() => {
    const node = text.current
    const target = Number(value)
    if (value == null || !Number.isFinite(target)) return
    const from = previous.current
    if (reduced || from === target) {
      node.textContent = String(value)
      previous.current = target
      return
    }
    const start = performance.now()
    let frame
    function tick(now) {
      const t = Math.min(1,(now-start)/420)
      previous.current = from + (target-from)*(1-(1-t)**3)
      node.textContent = t === 1 ? String(value) : String(Math.round(previous.current))
      if (t < 1) frame = requestAnimationFrame(tick)
    }
    tick(start)
    return () => cancelAnimationFrame(frame)
  },[value,reduced])
  return <><span className="sr-only">{value ?? '—'}</span><span ref={text} aria-hidden="true">{value ?? '—'}</span></>
}

export function ScoreTrack({value}) {
  if (value == null) return null
  return <div className="score-track" aria-hidden="true"><i style={{scale:Math.max(0,Math.min(1,value/100))+' 1'}}/></div>
}

export function SectionTabs({items,active,onChange,label}) {
  const bar = useRef(null)
  const origin = useRef(null)
  const reduced = useReducedMotion()
  useLayoutEffect(() => {
    if (!origin.current || reduced || !bar.current?.animate) return
    const from = origin.current
    const to = bar.current.getBoundingClientRect()
    origin.current = null
    const motion = bar.current.animate([
      {transform:`translate(${from.left-to.left}px,${from.top-to.top}px) scaleX(${from.width/to.width})`},
      {transform:'none'}
    ],{duration:270,easing:'cubic-bezier(.22,1,.36,1)'})
    return () => motion.cancel()
  },[active,reduced])
  return <nav className="tabs" aria-label={label}>{items.map(item =>
    <button key={item} type="button" aria-current={item === active ? 'page' : undefined} onClick={() => {
      if (item !== active) origin.current = bar.current.getBoundingClientRect()
      onChange(item)
    }}>{item}{item === active && <span className="tab-indicator" ref={bar} aria-hidden="true"/>}</button>
  )}</nav>
}

export function VoiceMeter({level}) {
  const meter = useRef(null)
  const reduced = useReducedMotion()
  useLayoutEffect(() => {
    if (reduced) return
    const node = meter.current
    level.current = 0
    const timer = setInterval(() => {
      node.style.setProperty('--mic-level',Math.min(1,level.current*9))
    },80)
    return () => clearInterval(timer)
  },[reduced,level])
  return <span ref={meter} className="listening-meter" aria-hidden="true"><i/><i/><i/><i/><i/></span>
}
