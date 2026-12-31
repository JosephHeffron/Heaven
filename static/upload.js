// Sends files in pieces. A piece that does not arrive is sent again, so a dropped connection costs
// a few seconds and not the whole video. One file that fails never stops the others.

const box = document.getElementById('upload')
const picker = document.getElementById('files')
const list = document.getElementById('upload-list')
const says = document.getElementById('upload-says')
const sure = document.getElementById('ask')
const drop = document.getElementById('drop')
const part = (name) => document.getElementById(`upload-${name}`)
const token = box.querySelector('[name=csrfmiddlewaretoken]').value
const PIECE = Number(box.dataset.chunk)
const AT_ONCE = 2
const PAUSES = [1, 2, 4, 8, 15, 30]

const jobs = []
let chosen = []
let stale = false
let screen = null

class Problem extends Error {
  constructor(message, status = 0, more = {}) {
    super(message)
    Object.assign(this, { status, more })
  }
}

const size = (bytes) => {
  const units = ['bytes', 'KB', 'MB', 'GB']
  let at = 0
  while (bytes >= 1024 && at < 3) {
    bytes /= 1024
    at += 1
  }
  return `${bytes.toFixed(at && bytes < 100 ? 1 : 0)} ${units[at]}`
}

// A name in two parts, so that a long one is cut before its ending and never in it.
function named(where, name) {
  const dot = name.lastIndexOf('.')
  const cut = dot > 0 && name.length - dot <= 9 ? dot : name.length
  const parts = [name.slice(0, cut), name.slice(cut)].map((text, at) => {
    const one = document.createElement('span')
    one.className = at ? 'files__ending' : 'files__stem'
    one.textContent = text
    return one
  })
  where.replaceChildren(...parts)
  where.title = name
}

const wait = (seconds) => new Promise((go) => setTimeout(go, seconds * 1000))

// One request. `progress` hears how much of `body` has gone.
function ask(job, method, url, body = null, progress = null) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest()
    job.request = request
    request.open(method, url)
    request.timeout = 180000
    request.setRequestHeader('Accept', 'application/json')
    request.setRequestHeader('X-CSRFToken', token)
    if (body instanceof Blob) request.setRequestHeader('Content-Type', 'application/octet-stream')
    if (progress) request.upload.onprogress = (event) => progress(event.loaded)
    request.onerror = request.ontimeout = () => reject(new Problem('Connection lost. Check your VPN.'))
    request.onabort = () => reject(new Problem('Cancelled.', -1))
    request.onload = () => {
      let answer = {}
      try {
        answer = JSON.parse(request.responseText)
      } catch {
        // Not from the app itself, such as a page from the server in front of it.
      }
      if (request.status >= 200 && request.status < 300) return resolve(answer)
      const words =
        request.status === 403
          ? 'This page has been open too long. Reload it and try again.'
          : 'Something went wrong on the server.'
      reject(new Problem(answer.error || words, request.status, answer))
    }
    request.send(body)
  })
}

// Tries again after a lost connection or a server that is restarting.
async function patient(job, work) {
  for (let turn = 0; ; turn += 1) {
    try {
      const answer = await work()
      return answer
    } catch (problem) {
      if (job.state === 'cancelled') throw problem
      const passing = [0, 400, 423, 502, 503, 504].includes(problem.status)
      const broke = problem.status !== 400 || 'received' in problem.more
      if (!passing || !broke || turn >= PAUSES.length) throw problem
      show(job, 'sending', problem.status ? 'The server is busy. Trying again…' : 'Connection lost. Check your VPN. Trying again…')
      await wait(PAUSES[turn])
    }
  }
}

function form(values) {
  const data = new FormData()
  for (const [name, value] of Object.entries(values)) data.append(name, value)
  return data
}

async function send(job) {
  show(job, 'sending', 'Starting…')
  try {
    if (!job.id) {
      const answer = await patient(job, () =>
        ask(job, 'POST', box.dataset.url, form({
          area: box.dataset.area,
          folder: box.dataset.folder,
          name: job.file.name,
          size: job.file.size,
          keep_both: job.both ? '1' : '',
        })),
      )
      job.id = answer.id
      job.sent = 0
      if (job.state === 'cancelled') return discard(job)
    }
    const url = `${box.dataset.url}${job.id}/`
    while (job.sent < job.file.size) {
      job.sent = await patient(job, async () => {
        const from = job.sent
        const piece = job.file.slice(from, from + PIECE)
        try {
          const answer = await ask(job, 'PUT', `${url}?offset=${from}`, piece, (gone) =>
            advance(job, from + gone),
          )
          return answer.received
        } catch (problem) {
          // The piece may have arrived and only its answer was lost. The server knows.
          if (problem.status === 409 && 'received' in problem.more) return problem.more.received
          throw problem
        }
      })
      advance(job, job.sent)
    }
    show(job, 'sending', 'Saving…')
    const done = await patient(job, () =>
      ask(job, 'POST', `${url}finish/`, form({ keep_both: job.both ? '1' : '' })),
    )
    named(job.name, done.name)
    stale = true
    show(job, 'done', 'Uploaded')
  } catch (problem) {
    if (job.state === 'cancelled') return discard(job)
    if (problem.more.taken) {
      job.free = problem.more.free
      return show(job, 'asking', `${problem.message} Keep both? Yours would be “${job.free}”.`)
    }
    if (problem.status === 404) job.id = null
    const kept = job.id && job.sent ? ' What was sent so far is kept.' : ''
    show(job, 'failed', problem.message + (problem.status ? '' : kept))
  }
}

function discard(job) {
  if (!job.id) return
  const url = `${box.dataset.url}${job.id}/`
  job.id = null
  ask(job, 'DELETE', url).catch(() => {}) // The server clears it away within a day in any case.
}

function advance(job, bytes) {
  job.bar.value = job.file.size ? bytes / job.file.size : 1
  const percent = Math.floor(job.bar.value * 100)
  show(job, 'sending', `${percent}% of ${size(job.file.size)}`)
}

const SHOWN = {
  waiting: ['cancel'],
  sending: ['cancel'],
  asking: ['both', 'cancel'],
  failed: ['retry', 'cancel'],
  done: [],
  cancelled: [],
}

function show(job, state, words) {
  if (job.state === 'cancelled') return
  const before = job.state
  job.state = state
  job.row.dataset.state = state
  job.words.textContent = words
  job.bar.hidden = state !== 'sending'
  // What needs somebody goes to the top, so that it is not lost among many.
  if (state !== before && ['failed', 'asking'].includes(state)) list.prepend(job.row)
  const held = job.row.contains(document.activeElement)
  for (const [name, one] of Object.entries(job.buttons)) one.hidden = !SHOWN[state].includes(name)
  if (held && !job.row.contains(document.activeElement?.closest('button:not([hidden])')))
    part('fold').focus()
  summary()
}

const count = (...states) => jobs.filter((job) => states.includes(job.state)).length
const say = (where, words) => {
  // Written only when it changes, or a screen reader says it again and again.
  if (where.textContent !== words) where.textContent = words
}

function summary() {
  const left = count('waiting', 'sending')
  const all = jobs.length - count('cancelled')
  const [done, failed, asking] = [count('done'), count('failed'), count('asking')]
  const uploaded = `${done} of ${all} uploaded`
  const trouble = failed ? `, ${failed} failed` : ''
  const question = asking ? `, ${asking} ${asking === 1 ? 'needs' : 'need'} an answer` : ''
  say(part('count'), all ? uploaded + trouble + question : 'Upload cancelled')
  const names = (state) =>
    jobs.filter((job) => job.state === state).map((job) => `${job.file.name}: ${job.words.textContent}`)
  say(says, [all ? uploaded : 'Upload cancelled', ...names('failed'), ...names('asking')].join('. '))
  const total = jobs.reduce((sum, job) => sum + (job.state === 'cancelled' ? 0 : job.file.size), 0)
  const gone = jobs.reduce(
    (sum, job) => sum + (job.state === 'cancelled' ? 0 : job.file.size * job.bar.value),
    0,
  )
  const percent = total ? Math.floor((gone / total) * 100) : all && done === all ? 100 : 0
  part('ring').setAttribute('stroke-dasharray', `${percent} 100`)
  box.dataset.state = left ? 'busy' : failed || asking ? 'stopped' : 'done'
  part('both').hidden = asking < 2
  part('stop').hidden = left < 2
  part('close').hidden = left > 0
  stayAwake(left > 0)
  if (stale && !left) refresh()
}

// Shows what has arrived, without leaving the page while something still needs an answer.
async function refresh() {
  // Not under somebody's finger.
  if (document.querySelector('#list .menu[open]')) return void setTimeout(summary, 2000)
  stale = false
  try {
    const answer = await fetch(location.href, { headers: { Accept: 'text/html' } })
    const page = new DOMParser().parseFromString(await answer.text(), 'text/html')
    const fresh = answer.ok && !answer.redirected && page.getElementById('list')
    if (fresh) document.getElementById('list').replaceWith(document.adoptNode(fresh))
    else stale = true
  } catch {
    stale = true // The list is only old. Closing the uploads loads it again.
  }
}

function next() {
  while (count('sending') < AT_ONCE) {
    const job = jobs.find((one) => one.state === 'waiting')
    if (!job) return
    send(job).finally(next)
  }
}

function again(job) {
  show(job, 'waiting', 'Waiting')
  next()
}

function cancel(job) {
  if (['done', 'cancelled'].includes(job.state)) return
  const busy = job.state === 'sending'
  show(job, 'cancelled', 'Cancelled')
  if (busy) job.request?.abort()
  else discard(job)
}

// First it asks, and says where the files go and who will see them. Nothing is sent before that.
function offer(files) {
  if (!files.length) return
  chosen = files
  document.getElementById('ask-title').textContent =
    `Upload ${files.length} ${files.length === 1 ? 'file' : 'files'}?`
  document.getElementById('ask-list').replaceChildren(
    ...files.map((file) => {
      const row = document.createElement('li')
      const [name, bytes] = [document.createElement('span'), document.createElement('span')]
      named(name, file.name)
      bytes.textContent = size(file.size)
      row.append(name, bytes)
      return row
    }),
  )
  if (!sure.open) sure.showModal()
  document.getElementById('ask-title').focus()
}

function add(files) {
  if (!count('waiting', 'sending', 'failed', 'asking')) clear()
  for (const file of files) {
    const row = document.getElementById('upload-row').content.firstElementChild.cloneNode(true)
    const [name, words, bar] = row.querySelector('.sending__text').children
    const job = { file, row, name, words, bar, id: null, sent: 0, state: '', buttons: {} }
    named(name, file.name)
    bar.setAttribute('aria-label', `Progress of ${file.name}`)
    const presses = {
      both: () => ((job.both = true), again(job)),
      retry: () => again(job),
      cancel: () => cancel(job),
    }
    for (const one of row.querySelectorAll('[data-do]')) {
      const about = document.createElement('span')
      about.className = 'unseen'
      about.textContent = ` ${file.name}`
      one.append(about)
      one.addEventListener('click', presses[one.dataset.do])
      job.buttons[one.dataset.do] = one
    }
    list.append(row)
    jobs.push(job)
    show(job, 'waiting', `Waiting, ${size(file.size)}`)
  }
  box.hidden = false
  part('fold').focus()
  next()
}

function clear() {
  jobs.length = 0
  list.replaceChildren()
  says.textContent = ''
}

// Keeps a phone from going to sleep half way through a video, where the browser can.
async function stayAwake(on) {
  try {
    if (on && !screen && document.visibilityState === 'visible') {
      screen = 'asking'
      screen = await navigator.wakeLock.request('screen')
      screen.addEventListener('release', () => (screen = null))
    } else if (!on && screen?.release) await screen.release()
  } catch {
    screen = null
  }
}

document.addEventListener('click', (event) => {
  if (event.target.closest('[data-pick]')) picker.click()
})
picker.addEventListener('change', () => {
  offer([...picker.files])
  picker.value = '' // So that the same file can be chosen again.
})
document.getElementById('ask-start').addEventListener('click', () => {
  sure.close()
  add(chosen)
})
document.getElementById('ask-cancel').addEventListener('click', () => sure.close())
part('fold').addEventListener('click', () => {
  const open = part('body').hidden
  part('body').hidden = !open
  part('fold').setAttribute('aria-expanded', String(open))
})
part('both').addEventListener('click', () => {
  for (const job of jobs.filter((one) => one.state === 'asking')) {
    job.both = true
    again(job)
  }
})
part('stop').addEventListener('click', () => {
  for (const job of jobs) if (['waiting', 'sending'].includes(job.state)) cancel(job)
})
part('close').addEventListener('click', () => {
  for (const job of jobs) if (['failed', 'asking'].includes(job.state)) cancel(job)
  clear()
  box.hidden = true
  document.querySelector('.tools [data-pick]').focus()
  if (stale) location.reload()
})

// Coming back into range, or back to this page on a phone, carries on by itself.
const carryOn = () => {
  for (const job of jobs) if (job.state === 'failed' && !job.request?.status) again(job)
}
window.addEventListener('online', carryOn)
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') carryOn()
})
window.addEventListener('beforeunload', (event) => {
  if (count('waiting', 'sending', 'asking')) event.preventDefault()
})

// Drag and drop, anywhere on the page.
const holdsFiles = (event) => event.dataTransfer?.types.includes('Files')
let depth = 0
document.addEventListener('dragenter', (event) => {
  if (!holdsFiles(event)) return
  depth += 1
  drop.hidden = false
})
document.addEventListener('dragleave', (event) => {
  if (!holdsFiles(event)) return
  depth -= 1
  if (depth <= 0) drop.hidden = true
})
document.addEventListener('dragover', (event) => {
  if (holdsFiles(event)) event.preventDefault()
})
document.addEventListener('drop', (event) => {
  if (!holdsFiles(event)) return
  event.preventDefault()
  depth = 0
  drop.hidden = true
  const entries = [...event.dataTransfer.items].filter((one) => one.kind === 'file')
  const files = entries.filter((one) => !one.webkitGetAsEntry?.()?.isDirectory)
  const real = files.map((one) => one.getAsFile()).filter(Boolean)
  offer(real)
  if (files.length < entries.length) {
    const note = 'A whole folder cannot be dropped here. Open it and drop the files inside.'
    const old = document.getElementById('no-folder')
    const line = old || document.createElement('p')
    line.id = 'no-folder'
    line.className = 'notice notice--error'
    line.textContent = note
    if (!old) document.querySelector('.says').append(line)
  }
})
