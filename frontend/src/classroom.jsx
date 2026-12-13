import {LoadingState, MotionNumber, SectionTabs} from './motion'
import React, {useEffect, useRef, useState} from 'react'
import {api, date, readable} from './api'
import {Field, Form, Notice, useResource} from './main'
import {Review, Roster} from './review'
import {Avatar} from './profile'
import {ClassColorPicker, classColorStyle} from './class-colors'

export function Classroom({id,user}) {
  const teacher = user.role === 'TEACHER'
  const [tab, setTab] = useState('Evaluations')
  const [revision, setRevision] = useState(0)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [review, setReview] = useState(null)
  const [create, setCreate] = useState(null)
  const [picker, setPicker] = useState(null)
  const [stopping, setStopping] = useState(null)
  const [infoId, setInfoId] = useState(null)
  const [classAction, setClassAction] = useState(null)
  const closeSettings = () => setClassAction(null)
  const refresh = () => setRevision(value => value + 1)
  const classroom = useResource(() => api('/classes/'+id),[id,revision])
  const evaluations = useResource(() => api('/classes/'+id+'/evaluations'),[id,revision],5000)
  const materials = useResource(() => teacher ? api('/classes/'+id+'/materials') : [],[id,revision,teacher],teacher ? 3000 : undefined)
  async function action(run) {
    setError('')
    try {await run()}
    catch (failure) {setError(failure.message)}
  }
  async function start(evaluation, projectId) {
    const attempt = evaluation.attempt_id || (await api('/evaluations/'+evaluation.id+'/attempts','POST',
      projectId ? {projectId} : undefined)).id
    location.assign('/attempts/'+attempt)
  }
  if (classroom.error) return <><ClassBack/><Notice error>{classroom.error}</Notice></>
  if (!classroom.data) return <LoadingState>Opening class…</LoadingState>
  if (review) return <Review id={review} back={() => {
    refresh()
    setReview(null)
  }}/>
  const item = classroom.data
  const tabs = ['Evaluations', 'History', ...(teacher ? ['Materials', 'Roster'] : ['My project'])]
  const history = tab === 'History'
  const rows = evaluations.data?.filter(evaluation => evaluation.all_students_graded === history)
  const info = evaluations.data?.find(evaluation => evaluation.id === infoId)
  const activeEvaluations = evaluations.data?.filter(evaluation => evaluation.can_stop) ?? []
  return <>
    <div className="section-title class-toolbar">
      <ClassBack/>
      {teacher && <button type="button" className="class-toolbar-button" aria-label="Class settings" title="Class settings"
        aria-haspopup="dialog" onClick={() => setClassAction('settings')}><span className="nerd-icon" aria-hidden="true">{'\uf013'}</span></button>}
    </div>
    <div className="class-hero" style={classColorStyle(item.color)}><span className="banner-print" aria-hidden="true"/>
      <div><p className="profile-identity"><Avatar profile={{...item,name:item.teacher}} size="small"/>{item.teacher}</p><h1>{item.name}</h1></div></div>
    {classAction === 'settings' && <ClassroomDialog title="Class settings" close={closeSettings}>
      <div className="actions">
        <button type="button" className="text-button" onClick={() => setClassAction('color')}>Customize card</button>
        <button type="button" className="text-button class-delete" onClick={() => setClassAction('delete')}>Delete class</button>
      </div>
    </ClassroomDialog>}
    {classAction === 'color' && <ClassroomDialog title="Customize card" close={closeSettings}>
      <Form button="Save color" run={async fields => {
        await api('/classes/'+id+'/color','PATCH',{color:Number(fields.get('color'))})
        closeSettings()
        refresh()
      }}>
        <ClassColorPicker initial={item.color} previewTitle={item.name}/>
      </Form>
    </ClassroomDialog>}
    {classAction === 'delete' && <ClassroomDialog title="Delete class?" close={closeSettings}>
      <p><strong>{item.name}</strong> will be removed from your Classroom and your students’ Classroom. Its materials, evaluations, and grades will no longer be accessible through the class.</p>
      {activeEvaluations.length > 0 && <>
        <Notice error>Stop the following evaluations before deleting this class.</Notice>
        <ul className="plain-list">{activeEvaluations.map(evaluation => <li key={evaluation.id}>{evaluation.title}</li>)}</ul>
      </>}
      <div className="class-delete-confirm">
        <Form button="Delete class" disabled={!evaluations.data || !!evaluations.error || activeEvaluations.length > 0}
          run={async () => {
            await api('/classes/'+id,'DELETE')
            location.assign('/classes')
          }}>
          <button type="button" className="text-button" onClick={closeSettings}>Cancel</button>
        </Form>
      </div>
    </ClassroomDialog>}
    <SectionTabs items={tabs} active={tab} label="Class sections" onChange={value => {
      setTab(value); setMessage(''); setError('')
    }}/>
    <Notice>{message}</Notice><Notice error>{error || evaluations.error || materials.error}</Notice>
    <div key={tab} className="motion-section">
      {(tab === 'Evaluations' || history) && <section>
        <div className="section-title evaluations-heading"><h2>{tab}</h2>
          {teacher && !history && <button className="primary" onClick={() => setCreate(create ? null : {})} aria-expanded={!!create}>+ Schedule evaluation</button>}</div>
        {create && !history && <EvaluationForm key={create.id ?? "new"} draft={create} materials={materials.data || []} run={async body => {
          if (create.id) await api('/evaluations/'+create.id,'PATCH',body)
          else await api('/classes/'+id+'/evaluations','POST',body)
          setCreate(null); setMessage('Evaluation draft saved. Publish it to make it visible to students.'); refresh()
        }}/>}
        <div className="stack evaluation-list">{rows?.map(evaluation =>
          <EvaluationRow key={evaluation.id} evaluation={evaluation} teacher={teacher} review={setReview} showStartTime={history}
            showInfo={() => setInfoId(evaluation.id)}
            start={() => evaluation.requires_project && !evaluation.attempt_id
              ? setPicker(evaluation) : action(() => start(evaluation))}
            edit={() => action(async () => setCreate(await api('/evaluations/'+evaluation.id+'/draft')))}
            publish={() => action(async () => {
              await api('/evaluations/'+evaluation.id+'/publish','POST')
              refresh()
            })}
            stop={() => setStopping(evaluation)}/>)}</div>
        {rows?.length === 0 && <div className="panel empty"><p>{history ? 'No fully graded evaluations yet.' : 'No evaluations to show.'}</p></div>}
        {info && <EvaluationInfo evaluation={info} teacher={teacher} close={() => setInfoId(null)}/>}
        {picker && <ProjectPicker evaluation={evaluations.data?.find(item => item.id === picker.id) || picker}
          close={() => setPicker(null)} start={project => start(picker,project)}/>}
        {stopping && <ClassroomDialog title="Stop evaluation?" close={() => setStopping(null)}>
          <p><strong>{stopping.title}</strong> will close immediately. Active vivas will end and saved answers will be available for review.</p>
          <Form className="stop-evaluation-form" button="Stop evaluation" run={async () => {
            await api('/evaluations/'+stopping.id+'/stop','POST')
            setStopping(null)
            setMessage('Evaluation stopped.')
            refresh()
          }}>
            <button type="button" className="text-button" onClick={() => setStopping(null)}>Cancel</button>
          </Form>
        </ClassroomDialog>}
      </section>}
      {tab === 'My project' && <Projects/>}
      {tab === 'Materials' && <section>
        <h2>Study materials</h2>
        <section className="panel">
          <Form button="Upload material" run={async (fields, form) => {
            await api('/classes/'+id+'/materials','POST',fields)
            form.reset(); setMessage('Upload received. Analysis runs on this laptop.'); refresh()
          }}>
            <Field label="PDF or PowerPoint (.pptx)" type="file" name="file" accept=".pdf,.pptx" required/>
          </Form>
        </section>
        <div className="stack">{materials.data?.map(material => <MaterialRow key={material.id} material={material}/>)}</div>
      </section>}
      {tab === 'Roster' && <Roster id={id} user={user} notify={setMessage}/>}
    </div>
  </>
}

function ClassBack() {
  return <a className="class-toolbar-button" href="/classes" aria-label="Back to all classes" title="Back to all classes">
    <span aria-hidden="true">←</span>
  </a>
}

function EvaluationRow({evaluation,teacher,review,showStartTime,showInfo,start,edit,publish,stop}) {
  const [expanded,setExpanded] = useState(false)
  const menu = useRef(null)
  const trigger = useRef(null)
  const canStart = !teacher && (evaluation.accepting || evaluation.attempt_id && evaluation.attempt_state !== 'SETUP')
  const canReview = teacher && evaluation.published
  const startLabel = evaluation.attempt_state === 'FINALIZED' ? 'View final mark' :
    evaluation.attempt_id ? 'Open attempt' : 'Start viva'
  const roleActions = teacher ? evaluation.published
    ? [[expanded ? 'Hide student attempts' : 'Show student attempts', () => setExpanded(value => !value)],
      ...(evaluation.can_stop ? [['Stop evaluation', stop]] : [])]
    : [['Edit draft', edit], ['Publish', publish]]
    : canStart ? [[startLabel,start]] : []
  const actions = [['More info',showInfo], ...roleActions]

  useEffect(() => {
    function dismiss(event) {
      if (menu.current?.open && !menu.current.contains(event.target)) menu.current.open = false
    }
    document.addEventListener('pointerdown',dismiss)
    return () => document.removeEventListener('pointerdown',dismiss)
  },[])

  return <article className="evaluation">
    <div className={showStartTime ? 'evaluation-row evaluation-history-row' : 'evaluation-row'}>
      <h3>{canReview || canStart ? <button type="button" className="evaluation-title"
        aria-expanded={canReview ? expanded : undefined}
        aria-label={canStart ? startLabel+' · '+evaluation.title : undefined}
        onClick={canReview ? () => setExpanded(value => !value) : start}>{evaluation.title}</button> : evaluation.title}</h3>
      {showStartTime && <time className="muted evaluation-start-time" dateTime={evaluation.opens_at} title="Evaluation start">
        {date(evaluation.opens_at)}
      </time>}
      <details className="evaluation-menu" ref={menu} onKeyDown={event => {
        if (event.key === 'Escape') {
          menu.current.open = false
          trigger.current.focus()
        }
      }}>
        <summary ref={trigger} aria-label={'Actions for '+evaluation.title}>⋮</summary>
        <div className="evaluation-menu-items">{actions.map(([label,run]) => <button type="button" key={label} onClick={() => {
          menu.current.open = false
          trigger.current.focus()
          run()
        }}>{label}</button>)}</div>
      </details>
    </div>
    {canReview && expanded && <AttemptList id={evaluation.id} open={review}/>}
  </article>
}

function EvaluationInfo({evaluation,teacher,close}) {
  const status = evaluation.all_students_graded ? 'Fully graded' : !evaluation.published ? 'Draft' :
    evaluation.stopped_at ? 'Stopped' : evaluation.expired ? 'Closed' : evaluation.accepting ? 'Open' : 'Scheduled'
  const material = [evaluation.requires_project && 'Project', evaluation.syllabus_id && 'Study material'].filter(Boolean).join(' and ')
  return <ClassroomDialog title={evaluation.title} close={close}>
    <dl className="evaluation-facts">
      <div><dt>Status</dt><dd>{status}</dd></div>
      <div><dt>{evaluation.accepting || evaluation.expired || evaluation.stopped_at ? 'Opened' : 'Opens'}</dt><dd>{date(evaluation.opens_at)}</dd></div>
      <div><dt>{evaluation.stopped_at ? 'Stopped' : evaluation.expired ? 'Closed' : 'Closes'}</dt>
        <dd>{date(evaluation.stopped_at || evaluation.closes_at)}</dd></div>
      <div><dt>Based on</dt><dd>{material}</dd></div>
      <div><dt>Time limit</dt><dd>{Math.ceil(evaluation.cap_seconds / 60)} minutes</dd></div>
      {evaluation.max_questions != null && <div><dt>Question limit</dt><dd>{evaluation.max_questions}</dd></div>}
      {!teacher && evaluation.attempt_state && <div><dt>Your attempt</dt><dd>{readable(evaluation.attempt_state)}</dd></div>}
      {!teacher && evaluation.attempt_state === 'FINALIZED' && <div><dt>Your mark</dt><dd><MotionNumber value={evaluation.final_mark}/> / 100</dd></div>}
    </dl>
  </ClassroomDialog>
}

function ClassroomDialog({title,close,children}) {
  const dialog = useRef(null)
  useEffect(() => {
    dialog.current.showModal()
  },[])
  return <dialog className="panel classroom-dialog" ref={dialog} aria-label={title} onCancel={close}>
    <div className="section-title"><h2>{title}</h2>
      <button type="button" className="text-button" aria-label="Close dialog" onClick={close}>×</button></div>
    {children}
  </dialog>
}

function ProjectPicker({evaluation,close,start}) {
  const [selected,setSelected] = useState('')
  const {data,error} = useResource(() => api('/projects'),[],2500)
  const project = data?.find(item => String(item.id) === selected)
  return <ClassroomDialog title="Choose a project for this viva" close={close}>
    <p>{evaluation.title}</p>
    <Notice error>{error}</Notice>
    {evaluation.accepting ? <>
      <Form button="Continue to viva setup" disabled={project?.status !== 'READY'} run={() => start(project.id)}>
        <Field label="Your uploaded projects"><span className="project-select"><select value={selected} onChange={event => setSelected(event.target.value)}>
          <option value="">Choose a project</option>
          {data?.map(item => <option key={item.id} value={item.id}>
            {item.label}{item.revision ? ' ('+item.revision.slice(0,7)+')' : ''} · {date(item.created_at)} · {readable(item.status)}
          </option>)}
        </select></span></Field>
        <Notice error>{project?.error}</Notice>
        {selected && (!project || ['PENDING','PROCESSING'].includes(project.status)) && <Notice>Analyzing your project…</Notice>}
      </Form>
      {data?.length === 0 && <p className="muted">Upload a project in My project before starting this viva.</p>}
    </> : <Notice>The evaluation has closed.</Notice>}
  </ClassroomDialog>
}

export function Projects({standalone = false}) {
  const [revision,setRevision] = useState(0)
  const [deleting,setDeleting] = useState(null)
  const [message,setMessage] = useState('')
  const {data,error} = useResource(() => api('/projects'),[revision],2500)
  return <section aria-labelledby="student-projects-title">
    {standalone ? <div className="page-title"><h1 id="student-projects-title">My Projects</h1></div> :
      <h2 id="student-projects-title">My project</h2>}
    <Notice>{message}</Notice>
    <section className="panel">
      <Form button="Upload project" run={async (fields,form) => {
        if (!fields.get('file')?.size) fields.delete('file')
        await api('/projects','POST',fields)
        form.reset()
        setMessage('Project uploaded. You can choose it for a viva when analysis is complete.')
        setRevision(value => value + 1)
      }}>
        <Field label="Public GitHub URL" type="url" name="url" placeholder="https://github.com/owner/repository"/>
        <Field label="Or upload a ZIP" type="file" name="file" accept=".zip"/>
      </Form>
    </section>
    <Notice error>{error}</Notice>
    {!data && !error && <LoadingState>Loading projects…</LoadingState>}
    {data?.length === 0 && <p className="panel empty">No projects uploaded yet.</p>}
    <div className="stack">{data?.map(project => <article className="panel" key={project.id}>
      <div className="section-title"><div><h3>{project.label}</h3>
        <p className="muted">{date(project.created_at)}{project.revision && ' · '+project.revision.slice(0,7)}</p>
      </div><div className="actions project-actions">
        <span className="chip">{readable(project.status)}</span>
        <button type="button" className="text-button class-delete" aria-label={'Delete project '+project.label}
          onClick={() => setDeleting(project)}>Delete</button>
      </div></div>
      <Notice error>{project.error}</Notice>
    </article>)}</div>
    {deleting && <ClassroomDialog title="Delete project?" close={() => setDeleting(null)}>
      <p><strong>{deleting.label}</strong> will be removed from My project. Vivas that already use it will keep their submitted copy.</p>
      <div className="class-delete-confirm">
        <Form button="Delete project" run={async () => {
          await api('/projects/'+deleting.id,'DELETE')
          setDeleting(null)
          setRevision(value => value + 1)
          setMessage('Project removed.')
        }}>
          <button type="button" className="text-button" onClick={() => setDeleting(null)}>Cancel</button>
        </Form>
      </div>
    </ClassroomDialog>}
  </section>
}

function AttemptList({id,open}) {
  const {data,error} = useResource(() => api('/evaluations/'+id+'/attempts'),[id],5000)
  return <section className="evaluation-attempts" aria-label="Student attempts">
    <h4>Student attempts{data && <> · <MotionNumber value={data.length}/></>}</h4>
    <Notice error>{error}</Notice>
    {data?.length === 0 && <p className="muted">No students have started setup.</p>}
    <ul className="plain-list divided-list">{data?.map(item => <li key={item.id}>
      <div className="profile-identity"><Avatar profile={item} size="small"/><span>{item.name} <small className="muted">· {readable(item.state)}</small></span></div>
      {['EVALUATED','FINALIZED','INTERRUPTED','CLOSING'].includes(item.state)
        && <button className="text-button" onClick={() => open(item.id)}>Open review</button>}
    </li>)}</ul>
  </section>
}

function MaterialRow({material}) {
  const [preview,setPreview] = useState('')
  const [loading,setLoading] = useState(false)
  const [error,setError] = useState('')
  return <article className="panel">
    <div className="section-title"><div><h3>{material.label}</h3>
      <p className="muted">{readable(material.kind)} · {readable(material.status)}</p></div>
    {material.status === 'READY' && <button className="secondary" disabled={loading} aria-busy={loading} onClick={async () => {
      setLoading(true)
      try {setPreview(preview ? '' : (await api('/materials/'+material.id+'/preview')).text); setError('')}
      catch (failure) {setError(failure.message)}
      finally {setLoading(false)}
    }}>{loading ? 'Loading preview…' : preview ? 'Hide preview' : 'Preview text'}</button>}</div>
    <Notice error>{material.error || error}</Notice>
    {preview && <pre>{preview}</pre>}
  </article>
}

function localTime(days, value) {
  const now = new Date(value || Date.now() + days * 86400000)
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0,16)
}

const DEFAULT_CRITERIA = [
  {label:'Understanding',description:'Explain the design and why the main components are needed.',points:50},
  {label:'Application',description:'Apply the concepts to a concrete example, including trade-offs.',points:50},
]

function EvaluationForm({materials,run,draft}) {
  const [rules,setRules] = useState(() => (draft.criteria ?? DEFAULT_CRITERIA).map((rule,key) => ({...rule,key})))
  const nextKey = useRef(rules.length)
  const [presetId,setPresetId] = useState('default')
  const [savingPreset,setSavingPreset] = useState(false)
  const [presetRevision,setPresetRevision] = useState(0)
  const [presetMessage,setPresetMessage] = useState('')
  const {data:presets,error:presetError} = useResource(() => api('/rubric-presets'),[presetRevision])
  const selectedPreset = presetId === 'default' ? DEFAULT_CRITERIA : presets?.find(preset => String(preset.id) === presetId)?.criteria
  const criteria = rules.map(({label,description,points}) => ({label,description,points:Number(points)}))
  const total = criteria.reduce((sum,rule) => sum+rule.points,0)
  function updateRule(key,field,value) {
    setRules(current => current.map(rule => rule.key === key ? {...rule,[field]:value} : rule))
  }
  return <section className="panel">
    <Form button="Save draft" run={fields => run({
      title: fields.get('title'), opensAt: new Date(fields.get('opens')).toISOString(),
      closesAt: new Date(fields.get('closes')).toISOString(), requiresProject: fields.has('project'),
      syllabusId: Number(fields.get('syllabus')) || null, passMark: Number(fields.get('pass')),
      initialSeconds: Number(fields.get('initial')) * 60, capSeconds: Number(fields.get('cap')) * 60,
      maxQuestions: fields.get('maxQuestions') ? Number(fields.get('maxQuestions')) : null,
      difficulty: Number(fields.get('difficulty')), difficultyFloor: Number(fields.get('floor')),
      criteria,
    })}>
      <Field label="Evaluation title" name="title" defaultValue={draft.title} required/>
      <div className="form-grid">
        <Field label="Opens" type="datetime-local" name="opens" defaultValue={localTime(0,draft.opens_at)} required/>
        <Field label="Closes" type="datetime-local" name="closes" defaultValue={localTime(7,draft.closes_at)} required/>
      </div>
      <label className="check"><input name="project" type="checkbox" defaultChecked={draft.requires_project ?? true}/> Require each student to choose a project for this viva</label>
      <Field label="Study material"><select name="syllabus" defaultValue={draft.syllabus_id ?? ""}><option value="">No syllabus selected</option>
        {materials.filter(item => item.status === 'READY' && item.kind === 'SYLLABUS').map(item =>
          <option key={item.id} value={item.id}>{item.label}</option>)}</select></Field>
      <div className="form-grid">
        <Field label="Pass mark out of 100" name="pass" type="number" defaultValue={draft.pass_mark ?? 50} min={1} max={100} required/>
        <Field label="Initial oral minutes" name="initial" type="number" defaultValue={draft.initial_seconds ? draft.initial_seconds / 60 : 7} min={1} max={60} required/>
        <Field label="Maximum oral minutes" name="cap" type="number" defaultValue={draft.cap_seconds ? draft.cap_seconds / 60 : 12} min={1} max={90} required/>
        <Field label="Maximum questions (optional)" name="maxQuestions" type="number" defaultValue={draft.max_questions ?? ''} min={1} max={100}/>
        <Difficulty initial={draft.difficulty}/>
        <Field label="Minimum difficulty (1–5)" name="floor" type="number" defaultValue={draft.difficulty_floor ?? 1} min={1} max={5} required/>
      </div>
      <h3>Scoring rubric</h3><p className="muted">Total points {total} / 100</p>
      <div className="actions rubric-preset-actions">
        <Field label="Rubric preset"><select value={presetId} onChange={event => setPresetId(event.target.value)}>
          <option value="default">Default</option>
          {presets?.length > 0 && <optgroup label="Saved presets">{presets.map(preset =>
            <option key={preset.id} value={preset.id}>{preset.name}</option>)}</optgroup>}
        </select></Field>
        <button type="button" className="secondary" disabled={!selectedPreset} onClick={() => {
          const replacement = selectedPreset.map(rule => ({...rule,key:nextKey.current++}))
          setRules(replacement)
          setPresetMessage('')
        }}>Apply preset</button>
        <button type="button" className="text-button" disabled={!rules.length} onClick={() => setSavingPreset(true)}>Save as preset</button>
      </div>
      <Notice>{presetMessage}</Notice><Notice error>{presetError}</Notice>
      {rules.map((rule,i) => <fieldset className="rubric-criterion" key={rule.key}><legend>Criterion {i+1}</legend>
        <button type="button" className="text-button class-delete rubric-remove" aria-label={'Delete criterion '+(i+1)}
          title={'Delete criterion '+(i+1)} onClick={() => setRules(current => current.filter(item => item.key !== rule.key))}>
          <span className="nerd-icon" aria-hidden="true">{'\uf1f8'}</span>
        </button>
        <div className="form-grid"><Field label="Name" name={'label'+i} value={rule.label}
          onChange={event => updateRule(rule.key,'label',event.target.value)} maxLength={100} required/>
          <Field label="Points" name={'points'+i} type="number" value={rule.points}
            onChange={event => updateRule(rule.key,'points',event.target.value)} min={1} max={100} required/></div>
        <Field label="What the answer should demonstrate"><textarea name={'descriptor'+i} rows={2} value={rule.description}
          onChange={event => updateRule(rule.key,'description',event.target.value)} maxLength={800} required/></Field>
      </fieldset>)}
      <div className="actions"><button type="button" className="text-button" disabled={rules.length >= 12} onClick={() => {
        const rule = {key:nextKey.current++,label:'',description:'',points:''}
        setRules(current => [...current,rule])
      }}>Add criterion</button></div>
    </Form>
    {savingPreset && <ClassroomDialog title="Save rubric preset" close={() => setSavingPreset(false)}>
      <Form button="Save preset" run={async fields => {
        const {id} = await api('/rubric-presets','POST',{name:fields.get('name'),criteria})
        setPresetId(String(id))
        setPresetRevision(value => value+1)
        setPresetMessage('Rubric preset saved.')
        setSavingPreset(false)
      }}>
        <Field label="Preset name" name="name" maxLength={80} required/>
      </Form>
    </ClassroomDialog>}
  </section>
}

function Difficulty({initial = 3}) {
  const [value,setValue] = useState(initial)
  return <Field label={'Starting difficulty · '+value}><input name="difficulty" type="range" min="1" max="5" value={value}
    onChange={event => setValue(Number(event.target.value))}/></Field>
}
