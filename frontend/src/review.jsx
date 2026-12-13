import {LoadingState, MotionNumber, ScoreTrack} from './motion'
import React, {useState} from 'react'
import {api,date,readable} from './api'
import {Field, Form, Notice, useResource} from './main'
import {Avatar} from './profile'

export function Roster({id,user,notify}) {
  const [revision,setRevision] = useState(0)
  const [error,setError] = useState('')
  const path = '/classes/'+id
  const {data} = useResource(() => api(path+'/members'),[id,revision])
  async function action(run) {
    try {await run(); setRevision(revision+1);setError('')}
    catch (failure) {setError(failure.message)}
  }
  return <section className="panel">
    <div className="section-title"><h2>Class roster</h2>
      {user.role === 'TEACHER' && <button className="secondary" onClick={() => action(async () => {
        const {code} = await api(path+'/join-code/rotate','POST')
        notify('New join code: '+code)
      })}>Rotate join code</button>}</div>
    <Notice error>{error}</Notice>
    <ul className="plain-list divided-list">{data?.map(item => <li key={item.id}><span className="profile-identity"><Avatar profile={item} size="small"/>{item.name} · {item.email}</span>
      {user.role === 'ADMIN' && <button className="text-button" onClick={() => action(() =>
        api(path+'/members/'+item.id,'DELETE'))}>Remove</button>}</li>)}</ul>
    {user.role === 'ADMIN' && <div className="form-grid">
      <Form button="Assign student" run={async fields => {await api(path+'/members','POST',Object.fromEntries(fields));setRevision(revision+1)}}>
        <Field label="Student email" name="email" type="email" required/></Form>
      <Form button="Reassign teacher" run={async fields => {await api(path+'/owner','PATCH',Object.fromEntries(fields));notify('Teacher reassigned.')}}>
        <Field label="Teacher email" name="email" type="email" required/></Form>
    </div>}
  </section>
}

export function Admin() {
  const [revision,setRevision] = useState(0)
  const [message,setMessage] = useState('')
  const [error,setError] = useState('')
  const accounts = useResource(() => api('/admin/accounts'),[revision])
  const interrupted = useResource(() => api('/admin/interrupted'),[revision],5000)
  async function action(run) {
    setError('');setMessage('')
    try {await run();setRevision(value => value+1)}
    catch (failure) {setError(failure.message)}
  }
  return <>
    <h1>College administration</h1>
    <Notice error>{error || accounts.error || interrupted.error}</Notice><Notice>{message}</Notice>
    <section className="panel">
      <h2>Approve a college account</h2>
      <Form button="Issue activation code" run={async fields => {
        const {code} = await api('/admin/accounts','POST',Object.fromEntries(fields))
        setMessage('Share this code with the user in person: '+code)
        setRevision(revision+1)
      }}>
        <div className="form-grid"><Field label="Full name" name="name" required/>
          <Field label="College email" name="email" type="email" required/>
          <Field label="Role"><select name="role"><option value="STUDENT">Student</option><option value="TEACHER">Teacher</option></select></Field></div>
      </Form>
    </section>
    <section className="panel"><h2>Accounts</h2><ul className="plain-list">{accounts.data?.map(item => <li key={item.id}>
      <div className="profile-identity"><Avatar profile={item} size="small"/><div>{item.name}<small className="muted account-detail">{item.email} · {readable(item.role)} ·
        {item.active ? item.activated ? ' Active' : ' Awaiting activation' : ' Disabled'}</small></div></div>
      {item.role !== 'ADMIN' && <div className="actions">
        {item.active && <button className="secondary" onClick={() => action(async () => {
          const {code} = await api('/admin/accounts/'+item.id+'/reset','POST')
          setMessage('Share this reset code with '+item.name+': '+code)
        })}>Reset password</button>}
        <button className="text-button" onClick={() => action(() => api('/admin/accounts/'+item.id,'PATCH',{active:!item.active}))}>
          {item.active ? 'Disable' : 'Enable'}</button>
      </div>}
    </li>)}</ul></section>
    <section className="panel"><h2>Interrupted attempts</h2>
      {interrupted.data?.length === 0 && <p className="muted">No attempts need recovery.</p>}
      <ul className="plain-list">{interrupted.data?.map(item => <li key={item.id}><span className="profile-identity"><Avatar profile={item} size="small"/>{item.name} · {item.title}</span>
        <button className="secondary" onClick={() => action(() => api('/attempts/'+item.id+'/restore','POST'))}>Restore attempt</button>
      </li>)}</ul>
    </section>
  </>
}

export function Review({id,back,backLabel = 'Back to classroom'}) {
  const [revision,setRevision] = useState(0)
  const path = '/attempts/'+id
  const {data,error} = useResource(() => api(path+'/review'),[id,revision],5000)
  return <>
    <button className="text-button back review-back" onClick={back}>{backLabel}</button>
    <Notice error>{error}</Notice>
    {!data && !error && <LoadingState>Loading review…</LoadingState>}
    {data && <>
      <div className="page-title"><div><p className="review-title">{data.title}</p><h1 className="profile-identity review-student-name"><Avatar profile={data} size="navbar"/>{data.name}</h1></div>
        <span className="chip">{readable(data.state)}</span></div>
      <section className="panel review-summary">
        <div><p className="muted">AI mark</p><strong className="score"><MotionNumber value={data.ai_mark}/> / 100</strong><ScoreTrack value={data.ai_mark}/></div>
        <div><p className="muted">Teacher’s final mark</p><strong className="score"><MotionNumber value={data.final_mark}/></strong><ScoreTrack value={data.final_mark}/></div>
      </section>
      {data.reason === 'focus_limit' && <Notice>The exam ended after the third focus incident.</Notice>}
      {data.reason === 'submitted_early' && <Notice>The student submitted the viva early.</Notice>}
      {data.reason === 'gave_up' && <Notice>The student ended the viva early and kept answers already submitted.</Notice>}
      {data.reason === 'evaluation_stopped' && <Notice>The teacher stopped the evaluation. Saved answers are included in this review.</Notice>}
      <section><h2>Answer evidence</h2><div className="stack">{data.turns.map(turn => <article className="panel" key={turn.id}>
        <div className="section-title"><p className="eyebrow">Question {turn.position} · {turn.label}</p>
          <span className="chip">{turn.points ?? '—'} / {turn.max_points}</span></div><h3>{turn.question}</h3>
        <p className="muted">{turn.description} · Difficulty {turn.difficulty}</p>
        <h4>Answer {turn.position}</h4>
        {(turn.audio_count > 0 || turn.answer_submitted_at) && <div className="answer-playback">
          <p className="muted">{[
            turn.answer_duration_ms != null && formatDuration(turn.answer_duration_ms),
            turn.answer_submitted_at && 'Submitted '+date(turn.answer_submitted_at),
          ].filter(Boolean).join(' · ')}</p>
          {turn.audio_count > 0 && <audio controls preload="metadata" aria-label={'Play answer '+turn.position}
            src={'/api/turns/'+turn.id+'/answer-audio'}/>}
        </div>}
        <h4>Submitted answer</h4><blockquote dir="auto">{(turn.answer_text ?? turn.transcript) || 'No text submitted.'}</blockquote>
        {(turn.audio_count > 0 || turn.stt_incomplete || turn.answer_text !== null) && <>
          <h4>Speech transcript</h4><blockquote dir="auto">{turn.transcript || 'No transcript available.'}</blockquote>
          {turn.stt_incomplete && <Notice>Speech recognition could not transcribe the entire recording.</Notice>}
        </>}
        <h4>AI assessment</h4><p>{turn.justification || 'Assessment unavailable.'}</p>
        {turn.uncertainty && <Notice>Check this answer against the rubric before assigning marks.</Notice>}
      </article>)}</div></section>
      <section className="panel"><h2>Focus and recovery events</h2>
        {data.events.length === 0 ? <p className="muted">No events recorded.</p> :
          <ul className="plain-list">{data.events.map((event,index) => <li key={index}>{readable(event.kind)} <span>{date(event.occurred_at)}</span></li>)}</ul>}
      </section>
      <section className="panel"><h2>Finalize marks</h2>
        {data.project_label && <ProjectEvidence key={id} path={path} label={data.project_label} revision={data.project_revision}/>}
        {['EVALUATED','FINALIZED'].includes(data.state) && <Form key={data.version} button="Save and release mark" run={async fields => {
          await api(path+'/finalize','POST',{version:data.version,mark:Number(fields.get('mark')),reason:fields.get('reason')})
          setRevision(revision+1)
        }}>
          <Field label="Mark out of 100" type="number" name="mark" min={0} max={100} defaultValue={data.final_mark ?? data.ai_mark} required/>
          <Field label="Reason for this mark"><textarea name="reason" rows={2} maxLength={1000} required/></Field>
        </Form>}
        {data.revisions.length > 0 && <><h3 className="mark-history">Mark history</h3><ul className="plain-list">{data.revisions.map((item,index) =>
          <li key={index}><span>{item.before_mark} → {item.after_mark} · {item.reason}</span>
            <small className="muted profile-identity mark-history-meta"><Avatar profile={item} size="small"/>{item.name} · {date(item.created_at)}</small></li>)}</ul></>}
      </section>
    </>}
  </>
}

function ProjectEvidence({path,label,revision}) {
  const [open,setOpen] = useState(false)
  return <details className="project-evidence" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Project text · {label}{revision && ' · '+revision.slice(0,7)}</summary>
    {open && <ProjectText path={path}/>}
  </details>
}

function ProjectText({path}) {
  const {data,error} = useResource(() => api(path+'/review/project'),[path])
  if (error) return <Notice error>{error}</Notice>
  if (!data) return <LoadingState>Loading project text…</LoadingState>
  return <pre tabIndex={0} aria-label="Extracted project text">{data.text}</pre>
}

function formatDuration(milliseconds) {
  const seconds = Math.round(milliseconds/1000)
  return Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0')
}
