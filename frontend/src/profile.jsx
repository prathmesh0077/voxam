import React, {useEffect, useRef, useState} from 'react'
import {api, readable} from './api'
import {Notice} from './main'

const avatars = {
  fern: {label:'Fern', background:'#D9F8DF', ink:'#092E13', drawing:<>
    <path d="M31 51c4-11 11-20 20-29-3 18-11 26-20 29Z" fill="#217A36"/>
    <path d="M33 43c-1-13-8-19-19-22 3 13 8 21 19 22Z" fill="#34C759"/>
    <path d="M30 53c3-16 6-29 14-41M30 52c-2-12-6-19-11-24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/>
    <path d="M38 35c-4-7-2-17 6-23 3 9 1 18-6 23Z" fill="#30D158"/>
    <circle cx="13" cy="43" r="2" fill="#FFE88A"/><circle cx="49" cy="16" r="2" fill="#FFE88A"/>
  </>},
  sunbird: {label:'Sunbird', background:'#FFE8CC', ink:'#402000', drawing:<>
    <circle cx="46" cy="17" r="9" fill="#FFCC00"/>
    <path d="M13 36c8 3 13-1 17-7 4-6 9-8 13-5s4 10 0 16c-5 8-17 13-27 8l6-4Z" fill="#FF9500"/>
    <path d="M20 40c10-1 13-6 19-7-2 7-6 12-16 13Z" fill="#874900"/>
    <path d="m46 29 7 1-7 4Z" fill="currentColor"/><circle cx="43" cy="28" r="1.6" fill="currentColor"/>
    <path d="M13 52h35" stroke="#874900" strokeWidth="2" strokeLinecap="round"/>
  </>},
  orca: {label:'Orca', background:'#D6E8FF', ink:'#00254D', drawing:<>
    <path d="M7 44c8 3 10-1 17-1s10 5 17 4 10-4 16-3v12H7Z" fill="#64A8FF"/>
    <path d="M10 33c6 2 10 3 15-2 1-8 5-13 7-14l4 10c11-2 17 3 17 9 0 8-15 11-23 8-6-2-10-7-14-8l-6 2Z" fill="currentColor"/>
    <path d="M29 40c8 1 15 0 23-5-1 7-11 12-23 5Z" fill="#F5F5F7"/>
    <ellipse cx="42" cy="31" rx="4" ry="2" fill="#F5F5F7"/>
    <path d="M48 18q2-4 5-2m-7-6q-4-2-5 2" stroke="#005CBF" strokeWidth="2" strokeLinecap="round" fill="none"/>
  </>},
  fox: {label:'Fox', background:'#FFE8CC', ink:'#402000', drawing:<>
    <path d="m13 39 3-22 13 9h6l13-9 3 22-19 14Z" fill="#FF9500"/>
    <path d="m18 32 1-10 8 6m19 4-1-10-8 6" fill="#FFB340"/>
    <path d="M13 39c9-1 15 4 19 11 4-7 10-12 19-11L32 53Z" fill="#F5F5F7"/>
    <path d="M23 38h2m14 0h2" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round"/>
    <path d="m29 49 3-2 3 2-3 3Z" fill="currentColor"/>
  </>},
  moth: {label:'Moon moth', background:'#F3E2FC', ink:'#300D45', drawing:<>
    <path d="M31 32C24 19 16 16 10 16c-2 15 4 23 14 24-7 4-8 10-3 13 6 1 9-6 11-13 2 7 5 14 11 13 5-3 4-9-3-13 10-1 16-9 14-24-6 0-14 3-21 16Z" fill="#AF52DE"/>
    <circle cx="20" cy="30" r="4" fill="#FFCC00"/><circle cx="44" cy="30" r="4" fill="#FFCC00"/>
    <path d="M32 44V30m0 2c-2-6-4-8-7-9m7 9c2-6 4-8 7-9" stroke="currentColor" strokeWidth="2" strokeLinecap="round" fill="none"/>
    <path d="M31 10a6 6 0 0 0 5 9 7 7 0 0 1-5-9Z" fill="#805000"/>
  </>},
  frog: {label:'Frog', background:'#D9F8DF', ink:'#092E13', drawing:<>
    <path d="M14 39c0-7 3-11 6-13-2-6 2-10 7-9 3 1 4 3 5 6 1-3 2-5 5-6 5-1 9 3 7 9 3 2 6 6 6 13 0 7-8 12-18 12s-18-5-18-12Z" fill="#34C759"/>
    <path d="M21 43q11-7 22 0c-4 4-7 6-11 6s-7-2-11-6Z" fill="#30D158"/>
    <circle cx="25" cy="24" r="2" fill="currentColor"/><circle cx="39" cy="24" r="2" fill="currentColor"/>
    <path d="M26 37q6 6 12 0" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/>
    <circle cx="20" cy="35" r="2" fill="#FFE5E3"/><circle cx="44" cy="35" r="2" fill="#FFE5E3"/>
  </>},
}

export function Avatar({profile, size = 'inline', preview, onPreviewError}) {
  const accountId = profile.profile_id ?? profile.teacher_id ?? profile.id
  const avatarId = profile.avatarId ?? profile.avatar_id
  const version = profile.photoVersion ?? profile.photo_version
  const src = preview || (version ? '/api/profiles/'+accountId+'/photo?v='+encodeURIComponent(version) : '')
  const [failed, setFailed] = useState('')
  const illustration = avatars[avatarId]
  const name = profile.name || ''
  const initial = Array.from(name.trim())[0]?.toLocaleUpperCase() || '?'
  return <span className={'profile-avatar profile-avatar--'+size} aria-hidden="true">
    {src && failed !== src ? <img src={src} alt="" draggable={false} onError={() => {
      setFailed(src)
      if (preview) onPreviewError?.()
    }}/> : illustration ? <svg viewBox="0 0 64 64" focusable="false" style={{color: illustration.ink}}>
      <rect width="64" height="64" fill={illustration.background}/>{illustration.drawing}
    </svg> : <span>{initial}</span>}
  </span>
}

const icons = {
  theme:<path d="M20.6 15.1A8.1 8.1 0 0 1 8.9 3.4 8.7 8.7 0 1 0 20.6 15.1Z"/>,
  account:<><circle cx="12" cy="8" r="3.2"/><path d="M5 20v-2a4.5 4.5 0 0 1 4.5-4.5h5A4.5 4.5 0 0 1 19 18v2Z"/></>,
  exit:<><path d="M10 4H5v16h5m4-12 4 4-4 4m-5-4h11"/></>,
}

function Icon({name}) {
  return <svg className="profile-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{icons[name]}</svg>
}

export function ProfileMenu({user, dark, toggleTheme, signOut}) {
  const [open,setOpen] = useState(false)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const container = useRef(null)
  const trigger = useRef(null)
  const panel = useRef(null)

  useEffect(() => {
    if (!open) return
    const dismiss = event => {
      if (!container.current?.contains(event.target) && !busy) setOpen(false)
    }
    document.addEventListener('pointerdown',dismiss)
    document.addEventListener('focusin',dismiss)
    return () => {
      document.removeEventListener('pointerdown',dismiss)
      document.removeEventListener('focusin',dismiss)
    }
  },[open,busy])

  function keyboard(event) {
    if (event.key === 'Escape' && open) {
      event.preventDefault()
      setOpen(false)
      trigger.current.focus()
    }
    if (['ArrowDown','ArrowUp','Home','End'].includes(event.key) && open) {
      const options = Array.from(panel.current.querySelectorAll('button:not(:disabled),a[href]'))
      const current = options.indexOf(document.activeElement)
      const direction = event.key === 'ArrowDown' ? 1 : -1
      const next = event.key === 'Home' || current < 0 && direction > 0 ? 0 :
        event.key === 'End' || current < 0 ? options.length-1 :
        (current+direction+options.length)%options.length
      event.preventDefault()
      options[next]?.focus()
    }
  }

  return <div className="profile-menu" ref={container} onKeyDown={keyboard}>
    <button className="profile-trigger" ref={trigger} aria-label="Account options" aria-expanded={open}
      aria-controls={open ? 'account-options' : undefined} onClick={() => setOpen(value => !value)}>
      <Avatar profile={user} size="navbar"/>
    </button>
    <div hidden={!open} inert={!open} className="profile-dropdown" id="account-options" ref={panel}>
      <div className="profile-dropdown-identity">
        <Avatar profile={user} size="navbar"/>
        <div><strong>{user.name}</strong><small>{readable(user.role)}</small></div>
      </div>
      <button className="profile-action" type="button" role="switch" aria-checked={dark} onClick={toggleTheme}>
        <Icon name="theme"/> Dark mode <span className="profile-switch" aria-hidden="true"/>
      </button>
      {user.role !== 'ADMIN' && <a className="profile-action" href="/account"><Icon name="account"/> Manage your account</a>}
      <button className="profile-action" type="button" aria-busy={busy} disabled={busy} onClick={async () => {
        setBusy(true); setError('')
        try {await signOut()}
        catch (failure) {setError(failure.message);setBusy(false)}
      }}><Icon name="exit"/> {busy ? 'Signing out…' : 'Sign out'}</button>
      <Notice error>{error}</Notice>
    </div>
  </div>
}

const maxPhotoBytes = 5 * 1024 * 1024
const photoTypes = ['image/png','image/jpeg','image/webp']

export function AccountSettings({user,onSave}) {
  const [choice,setChoice] = useState(null)
  const [preview,setPreview] = useState('')
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const [message,setMessage] = useState('')
  const fileInput = useRef(null)
  const file = choice?.file

  useEffect(() => {
    if (!file) {setPreview(''); return}
    const url = URL.createObjectURL(file)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  },[file])

  const current = choice ? {...user,avatarId:choice.id,photoVersion:null} : user
  const selected = choice?.kind === 'illustration' ? choice.id : !choice && user.avatarId
  const initialSelected = choice?.kind === 'initial' || !choice && !user.avatarId && !user.photoVersion

  function select(next) {
    setChoice(next)
    setError('')
    setMessage('')
  }

  function upload(event) {
    const photo = event.target.files[0]
    event.target.value = ''
    if (!photo) return
    if (!photoTypes.includes(photo.type) || !photo.size || photo.size > maxPhotoBytes) {
      setMessage('')
      setError('Choose a PNG, JPG, or WebP photo up to 5 MB.')
      return
    }
    select({kind:'photo',file:photo})
  }

  async function save(event) {
    event.preventDefault()
    if (!choice || busy) return
    const body = new FormData()
    body.set('choice',choice.kind)
    if (choice.id) body.set('avatarId',choice.id)
    if (file) body.set('photo',file)
    setBusy(true)
    setError('')
    setMessage('')
    try {
      onSave(await api('/profile','PUT',body))
      setChoice(null)
      setMessage('Profile saved.')
    } catch (failure) {
      setError(failure.message)
    } finally {setBusy(false)}
  }

  return <div className="account-settings">
    <h1>Manage your account</h1>
    <form onSubmit={save} aria-busy={busy}>
      <section className="panel">
        <div className="settings-preview">
          <Avatar profile={current} preview={file ? preview : undefined} size="large" onPreviewError={() => {
            setChoice(null)
            setError('This photo could not be previewed. Choose another image.')
          }}/>
          <div>
            <h2>Profile avatar</h2>
            <p className="muted">{choice ? 'Unsaved preview' : 'Current avatar'}</p>
            <div className="settings-photo-actions">
              <button type="button" className="secondary" disabled={busy} onClick={() => fileInput.current.click()}>Upload photo</button>
              <input type="file" ref={fileInput} accept={photoTypes.join(',')} onChange={upload} hidden/>
              {(user.photoVersion || file) && <button type="button" className="text-button" disabled={busy}
                onClick={() => select({kind:'initial'})}>Remove photo</button>}
            </div>
            <small className="muted">PNG, JPG, or WebP up to 5 MB.</small>
          </div>
        </div>
        <fieldset className="avatar-picker" disabled={busy}>
          <legend>Choose an illustration or your initial</legend>
          <div className="avatar-options">
            <button type="button" className="avatar-option" aria-pressed={initialSelected}
              onClick={() => select(user.avatarId || user.photoVersion ? {kind:'initial'} : null)}>
              <Avatar profile={{name:user.name}} size="choice"/><span>Initial</span>
            </button>
            {Object.entries(avatars).map(([id,{label}]) => <button type="button" className="avatar-option" key={id}
              aria-pressed={selected === id} onClick={() => select(user.avatarId === id ? null : {kind:'illustration',id})}>
              <Avatar profile={{avatarId:id}} size="choice"/><span>{label}</span>
            </button>)}
          </div>
        </fieldset>
        <Notice error>{error}</Notice><Notice>{message}</Notice>
        <div className="settings-save">
          <button type="submit" aria-busy={busy} className="primary" disabled={!choice || busy || !!file && !preview}>{busy ? 'Saving…' : 'Save changes'}</button>
          <button type="button" className="text-button" disabled={!choice || busy} onClick={() => select(null)}>Cancel</button>
        </div>
      </section>
    </form>
    <section className="panel">
      <h2>Account information</h2>
      <dl className="account-facts">
        <div><dt>Name</dt><dd>{user.name}</dd></div>
        <div><dt>Role</dt><dd>{readable(user.role)}</dd></div>
        <div><dt>College sign-in email</dt><dd>{user.email}</dd></div>
      </dl>
    </section>
  </div>
}
