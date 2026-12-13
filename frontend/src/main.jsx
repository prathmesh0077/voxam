import {LoadingState} from './motion'
import React, {useEffect, useState} from 'react'
import {createRoot} from 'react-dom/client'
import '@fontsource/roboto/400.css'
import '@fontsource/roboto/500.css'
import '@fontsource/roboto/700.css'
import './theme.css'
import './motion.css'
import {api, date} from './api'
import {Classroom, Projects} from './classroom'
import {ExamRoom} from './exam-room'
import {Admin, Review} from './review'
import {WorkspaceAttempts} from './workspace-attempts'
import {AccountSettings, Avatar, ProfileMenu} from './profile'
import {ClassColorPicker, classColorStyle} from './class-colors'

export function useResource(load, keys, interval) {
  const [state, setState] = useState({})
  useEffect(() => {
    let active = true
    async function refresh() {
      try {
        const data = await load()
        if (active) setState({data})
      } catch (error) {
        if (active) setState(previous => ({...previous, error: error.message}))
      }
    }
    refresh()
    const timer = interval ? setInterval(refresh, interval) : undefined
    return () => {active = false; clearInterval(timer)}
  }, keys)
  return state
}

export function Notice({children, error = false}) {
  return children ? <p role={error ? 'alert' : 'status'} className={error ? 'notice error' : 'notice'}>{children}</p> : null
}

export function Form({run, children, button, secondary = false, disabled = false, className}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(event) {
    event.preventDefault()
    if (busy || disabled) return
    const fields = new FormData(event.target)
    setError('')
    setBusy(true)
    try { await run(fields, event.target) }
    catch (failure) {setError(failure.message)}
    finally {setBusy(false)}
  }
  return <form className={className} onSubmit={submit}>
    {children}
    <Notice error>{error}</Notice>
    <button className={secondary ? 'secondary' : 'primary'} aria-busy={busy} disabled={busy || disabled}>{busy ? 'Working…' : button}</button>
  </form>
}

export function Field({label, children, ...input}) {
  return <label className="field"><span>{label}</span>{children || <input {...input}/>}</label>
}

function Auth({onLogin, dark, toggleTheme}) {
  const [activate, setActivate] = useState(location.pathname === '/activate')
  const [message, setMessage] = useState('')
  const themeLabel = dark ? 'Use light mode' : 'Use dark mode'
  return <div className="welcome">
    <button type="button" className="welcome-theme-toggle" onClick={toggleTheme} aria-label={themeLabel} title={themeLabel}>
      <span className="nerd-icon" aria-hidden="true">{dark ? '\uf185' : '\uf186'}</span>
    </button>
    <div className="welcome-art">
      <Brand/>
      <div className="voice-decoration" aria-hidden="true">{[24,42,64,95,137,192,137,95,64,42,24].map((n,i) =>
        <span key={i} style={{height:n,animationDelay:i*45+'ms'}}/>)}</div>
      <h1>Every answer<br/>starts with a voice.</h1>
      <p>Oral examinations for your engineering classroom.</p>
    </div>
    <section className="welcome-form">
      <h2>{activate ? 'Activate your account' : 'Sign in to Voxam'}</h2>
      <p className="muted">{activate ? 'Use the code issued by your college administrator.' : 'Use your approved college email to continue.'}</p>
      <Notice>{message}</Notice>
      <Form key={String(activate)} button={activate ? 'Set password' : 'Sign in'} run={async fields => {
        await api(activate ? '/auth/activate' : '/auth/login','POST',Object.fromEntries(fields))
        if (activate) { setActivate(false); setMessage('Password saved. Sign in to continue.') }
        else await onLogin()
      }}>
        <Field label="College email" name="email" type="email" autoComplete="username" required/>
        {activate && <Field label="Activation or reset code" name="code" required/>}
        <Field label="Password" name="password" type="password" autoComplete={activate ? 'new-password' : 'current-password'} minLength={activate ? 12 : undefined} required/>
      </Form>
      <button className="text-button" onClick={() => {setActivate(!activate); setMessage('')}}>
        {activate ? 'Back to sign in' : 'Activate account or reset password'}
      </button>
    </section>
  </div>
}

function Brand() {
  return <a href="/" className="brand"><span className="brand-mark" aria-hidden="true"><i/><i/><i/><i/><i/></span>Voxam</a>
}

function Dashboard({user}) {
  const [action, setAction] = useState(false)
  const [revision, setRevision] = useState(0)
  const [message, setMessage] = useState('')
  const {data: classes, error} = useResource(() => api('/classes'),[revision])
  const teacher = user.role === 'TEACHER'
  const next = classes?.filter(item => item.next_due &&
    new Date(item.next_due).getTime() < Date.now() + 7 * 86400000)
    .sort((a,b) => new Date(a.next_due) - new Date(b.next_due)) || []
  return <>
    <h1 className="sr-only">Classroom</h1>
    <Notice error>{error}</Notice>
    <section className="panel due">
      <h2>Due soon</h2>
      {!classes && !error ? <LoadingState>Loading evaluations…</LoadingState> : next.length === 0 ? <p className="due-empty">No evaluations due in the next 7 days.</p> :
        <ul className="plain-list divided-list">{next.map(item => <li key={item.id}><a href={'/classes/' + item.id}>{item.name}</a>
          <span>{date(item.next_due)}</span></li>)}</ul>}
    </section>
    <section className="panel classes-panel" aria-labelledby="classes-label">
      <div className="section-title classes-toolbar">
        <h2 id="classes-label">Classes</h2>
        <button className="text-button" type="button" aria-expanded={action} onClick={() => setAction(!action)}>
          <span aria-hidden="true">＋</span> {teacher ? 'Create class' : 'Join class'}
        </button>
      </div>
      <Notice>{message}</Notice>
      {action && <section className="class-action-form"><h3>{teacher ? 'Create a class' : 'Join a class'}</h3>
        <Form button={teacher ? 'Create class' : 'Join class'} run={async fields => {
          const body = teacher ? {name:fields.get('name'),color:Number(fields.get('color'))} : {code:fields.get('code')}
          const result = await api(teacher ? '/classes' : '/classes/join','POST',body)
          setMessage(result.code ? 'Share this join code with your students: ' + result.code : 'You joined the class.')
          setAction(false)
          setRevision(revision + 1)
        }}>
          {teacher ? <><Field label="Class name" name="name" maxLength={120} required/>
            <ClassColorPicker/></> :
            <Field label="Class code" name="code" autoCapitalize="none" required/>}
        </Form>
      </section>}
      {classes?.length === 0 && <div className="panel empty"><h3>No classes yet</h3>
        <p className="muted">{teacher ? 'Create a class to schedule your first viva.' :
          'Enter a join code from your teacher to get started.'}</p></div>}
      <div className="class-grid">{classes?.map(item => <a key={item.id} href={'/classes/' + item.id} className="class-card" style={classColorStyle(item.color)}>
        <div className="class-banner"><span className="banner-print" aria-hidden="true"/>
          <h3 title={item.name}>{item.name}</h3></div>
        <div className="class-meta"><Avatar profile={{...item,name:item.teacher}}/>
          <div className="class-meta-info"><span>{item.teacher}</span><small>{item.next_due ? 'Next due ' + date(item.next_due) : 'No upcoming evaluation'}</small></div></div>
      </a>)}</div>
    </section>
  </>
}

const navIcons = {
  classes: <><rect x="4" y="4" width="16" height="16" rx="1.5"/><path d="M4 9.5h16M4 14.5h16M9.5 4v16M14.5 4v16"/></>,
  projects: <><rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 9h8M8 13h8M8 16h5"/></>,
  results: <path d="m4 12 5 5L20 6"/>,
  history: <><circle cx="12" cy="12" r="8.5"/><path d="M12 6.5V12h5"/></>,
  admin: <><circle cx="12" cy="12" r="6.5"/><circle cx="12" cy="12" r="2.5"/><path d="M12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21M5.5 5.5l2 2m9 9 2 2m-13 0 2-2m9-9 2-2"/></>,
}

function App() {
  const [session, setSession] = useState()
  const [error, setError] = useState('')
  const [dark, setDark] = useState(() => localStorage.getItem('voxam-theme') === 'dark')
  const [collapsed, setCollapsed] = useState(() => {
    const saved = localStorage.getItem('voxam-sidebar')
    return saved ? saved === 'collapsed' : matchMedia('(max-width: 759px)').matches
  })
  function toggleSidebar() {
    const next = !collapsed
    localStorage.setItem('voxam-sidebar',next ? 'collapsed' : 'expanded')
    setCollapsed(next)
  }
  useEffect(() => {
    const theme = dark ? 'dark' : 'light'
    document.documentElement.dataset.theme = theme
    localStorage.setItem('voxam-theme', theme)
  }, [dark])
  const toggleTheme = () => setDark(value => !value)
  async function refresh() { setSession(await api('/session')) }
  useEffect(() => {refresh().catch(failure => setError(failure.message))},[])
  if (error) return <main className="page"><Notice error>{error}</Notice><button onClick={() => location.reload()}>Reload</button></main>
  if (!session) return <main className="page"><LoadingState>Opening Voxam…</LoadingState></main>
  const {user} = session
  if (!user) return <Auth onLogin={refresh} dark={dark} toggleTheme={toggleTheme}/>
  const [,route,id] = location.pathname.split('/')
  const student = user.role === 'STUDENT'
  const teacher = user.role === 'TEACHER'
  if (route === 'attempts' && student && id) return <ExamRoom id={id}/>
  const reviewReturn = new URLSearchParams(location.search).get('from') === 'results' ? 'results' : 'history'
  const navigation = user.role === 'ADMIN' ? [['admin','Admin']] : [
    ['classes','Classes'],
    ...(student ? [['projects','My Projects']] : []),
    ['results','Results'],
    ['history','History'],
  ]
  const activeRoute = route === 'reviews' && teacher ? reviewReturn :
    ['account','projects','results','history'].includes(route) ? route : 'classes'
  return <div className={collapsed ? 'app sidebar-collapsed' : 'app'}>
    <header className="app-bar"><div className="app-bar-start">
      <button type="button" className="sidebar-toggle" onClick={toggleSidebar}
        aria-controls="main-sidebar" aria-expanded={!collapsed} aria-label={collapsed ? 'Expand sidebar' : 'Minimize sidebar'}>
        <span className="hamburger" aria-hidden="true"><i/><i/><i/></span>
      </button>
      <Brand/>
    </div>
      <ProfileMenu user={user} dark={dark} toggleTheme={toggleTheme} signOut={async () => {
        await api('/auth/logout','POST')
        location.assign('/login')
      }}/>
    </header>
    <nav className="nav" id="main-sidebar" aria-label="Main navigation">
      {navigation.map(([page,label]) => <a key={page} href={'/'+page}
        aria-current={page === activeRoute || page === 'admin' ? 'page' : undefined} aria-label={label} data-tooltip={collapsed ? label : undefined}>
        <svg className="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
          strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">{navIcons[page]}</svg><span className="nav-label">{label}</span></a>)}
    </nav>
    <main className="page">
      {user.role === 'ADMIN' ? <Admin/> : route === 'account' ? <AccountSettings user={user}
        onSave={updated => setSession(previous => ({...previous,user:updated}))}/> :
        route === 'classes' && id ? <Classroom id={id} user={user}/> :
        route === 'projects' && student ? <Projects standalone/> :
        route === 'results' || route === 'history' ? <WorkspaceAttempts key={user.id+'-'+route} kind={route} user={user}/> :
        route === 'reviews' && teacher && id ? <Review id={id}
          backLabel={reviewReturn === 'results' ? 'Back to results' : 'Back to history'}
          back={() => location.assign('/'+reviewReturn)}/> : <Dashboard user={user}/>}
    </main>
  </div>
}

createRoot(document.getElementById('root')).render(<App/>)
