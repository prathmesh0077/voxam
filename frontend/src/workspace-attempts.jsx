import {LoadingState, MotionNumber} from './motion'
import React, {useState} from 'react'
import {api, date, readable} from './api'
import {Field, Notice, useResource} from './main'

const REVIEWABLE = ['CLOSING','EVALUATED','FINALIZED','INTERRUPTED']
const DEFAULT_FILTERS = {classId:'',score:''}

function savedFilters(key) {
  try {
    const saved = JSON.parse(localStorage.getItem(key))
    return {
      classId: typeof saved?.classId === 'string' ? saved.classId : '',
      score: ['pending','finalized'].includes(saved?.score) ? saved.score : '',
    }
  } catch {
    return DEFAULT_FILTERS
  }
}

export function WorkspaceAttempts({kind,user}) {
  const teacher = user.role === 'TEACHER'
  const results = kind === 'results'
  const title = results ? 'Results' : 'History'
  const {data,error} = useResource(() => api('/'+kind),[kind],5000)
  const {data:classes,error:classError} = useResource(() => api('/classes'),[user.id])
  const storageKey = 'voxam-workspace-filters-'+user.id+'-'+kind
  const [filters,setFilters] = useState(() => savedFilters(storageKey))
  const classId = classes?.some(item => String(item.id) === filters.classId) || (!classes && !classError)
    ? filters.classId : ''
  const score = results ? '' : filters.score
  const filtered = data?.filter(attempt => {
    const scoreStatus = attempt.state === 'FINALIZED' ? 'finalized' : 'pending'
    return (!classId || String(attempt.class_id) === classId) && (!score || scoreStatus === score)
  })
  function updateFilter(name,value) {
    const next = {...filters,[name]:value}
    setFilters(next)
    localStorage.setItem(storageKey,JSON.stringify(next))
  }
  return <section aria-labelledby="workspace-attempts-title">
    <div className="page-title"><h1 id="workspace-attempts-title">{title}</h1></div>
    <div className="workspace-filters" role="group" aria-label={title+' filters'}>
      <Field label="Class"><select value={classId} disabled={!classes} onChange={event => updateFilter('classId',event.target.value)}>
        <option value="">All classes</option>
        {classes?.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></Field>
      {!results && <Field label="Score"><select value={score} onChange={event => updateFilter('score',event.target.value)}>
        <option value="">All scores</option>
        <option value="pending">Pending</option>
        <option value="finalized">Finalized</option>
      </select></Field>}
    </div>
    <Notice error>{error || classError}</Notice>
    {!data && !error && <LoadingState>Loading {title.toLowerCase()}…</LoadingState>}
    {filtered?.length === 0 && <div className="panel empty">
      <p>{classId || score ? 'No entries match these filters.' :
        results ? 'No final marks have been released yet.' : 'No vivas have been started yet.'}</p>
    </div>}
    <div className="stack">{filtered?.map(attempt => {
      const timestamp = results ? attempt.finalized_at : attempt.started_at
      const finalized = attempt.state === 'FINALIZED'
      const context = attempt.class_name+(teacher ? ' · '+attempt.student_name : '')
      return <article className="panel workspace-attempt" key={attempt.id}>
        <div className="workspace-attempt-name">
          <h2 title={attempt.title}>{attempt.title}</h2>
          <p className="muted" title={context}>{context}</p>
        </div>
        <time className="muted workspace-attempt-time" dateTime={timestamp}>{date(timestamp)}</time>
        <div className="workspace-attempt-actions">
          {results ? <strong className="workspace-mark"><MotionNumber value={attempt.final_mark}/> / 100</strong> :
            <span className={'workspace-score-status '+(finalized ? 'score-finalized' : 'score-pending')}
              title={'Attempt status: '+readable(attempt.state)}>
              <span className="nerd-icon" aria-hidden="true">{finalized ? '\uf00c' : '\uf017'}</span>
              {finalized ? 'Finalized' : 'Pending'}
            </span>}
          {teacher ? REVIEWABLE.includes(attempt.state) &&
            <a className="workspace-attempt-link" href={'/reviews/'+attempt.id+'?from='+kind}>Open review</a> :
            <a className="workspace-attempt-link" href={'/attempts/'+attempt.id}>{results ? 'View result' : 'Open attempt'}</a>}
        </div>
      </article>
    })}</div>
  </section>
}
