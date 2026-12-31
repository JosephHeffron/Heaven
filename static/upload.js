// Sends files in pieces. A piece that does not arrive is sent again, so a dropped connection costs
// a few seconds and not the whole video. One file that fails never stops the others.

const box = document.getElementById('upload')
const picker = document.getElementById('files')
const list = document.getElementById('upload-list')
const says = document.getElementById('upload-says')
const button = (name) => document.getElementById(`upload-${name}`)
const token = box.querySelector('[name=csrfmiddlewaretoken]').value
const PIECE = Number(box.dataset.chunk)
const AT_ONCE = 2
const PAUSES = [1, 2, 4, 8, 15, 30]

const jobs = []
let started = false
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
    request.onerror = request.ontimeout = () => reject(new Problem('The connection was lost.'))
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
      show(job, 'sending', 'Connection lost. Trying again…')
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
    job.name.textContent = done.name
    show(job, 'done', 'Uploaded')
  } catch (problem) {
    if (job.state === 'cancelled') return discard(job)
    if (problem.more.taken) {
      job.free = problem.more.free
      return show(job, 'asking', `${problem.message} Keep both? Yours would be “${job.free}”.`)
    }
    if (problem.status === 404) job.id = null
    const kept = job.id && job.sent ? ' What was sent so far is kept.' : ''
    show(job, 'failed', problem.message + (problem.status ? '' : ` Check your connection and VPN.${kept}`))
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
  job.state = state
  job.row.dataset.state = state
  job.words.textContent = words
  job.bar.hidden = !['sending', 'failed'].includes(state)
  for (const [name, one] of Object.entries(job.buttons)) one.hidden = !SHOWN[state].includes(name)
  summary()
}

const count = (...states) => jobs.filter((job) => states.includes(job.state)).length

function summary() {
  const left = count('waiting', 'sending')
  const all = jobs.length - count('cancelled')
  const done = count('done')
  const trouble = count('failed')
  const asking = count('asking')
  let words = `${all} ${all === 1 ? 'file' : 'files'} chosen.`
  if (started) words = `${done} of ${all} uploaded.`
  if (started && left) words += ' Keep this page open.'
  if (trouble) words += ` ${trouble} did not work: press Retry.`
  if (asking) words += ` ${asking} ${asking === 1 ? 'needs' : 'need'} an answer from you.`
  // Written only when it changes, or a screen reader says it again and again.
  if (says.textContent !== words) says.textContent = words
  button('start').hidden = started || !all
  button('both').hidden = asking < 2
  button('close').hidden = started && !left && !asking && !trouble && done > 0
  button('close').textContent = started && left ? 'Cancel all' : 'Cancel'
  button('done').hidden = !(started && !left && done)
  stayAwake(started && left > 0)
}

function next() {
  if (!started) return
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

function add(files) {
  for (const file of files) {
    const row = document.createElement('li')
    const name = document.createElement('strong')
    const words = document.createElement('span')
    const bar = document.createElement('progress')
    const actions = document.createElement('span')
    const job = { file, row, name, words, bar, id: null, sent: 0, state: 'waiting', buttons: {} }
    name.textContent = file.name
    bar.setAttribute('aria-label', `Progress of ${file.name}`)
    bar.value = 0
    actions.className = 'actions'
    const presses = {
      both: ['Keep both', () => ((job.both = true), again(job))],
      retry: ['Retry', () => again(job)],
      cancel: ['Cancel', () => cancel(job)],
    }
    for (const [key, [label, press]] of Object.entries(presses)) {
      const one = document.createElement('button')
      const about = document.createElement('span')
      about.className = 'unseen'
      about.textContent = ` ${file.name}`
      one.type = 'button'
      one.className = 'button button--quiet'
      one.append(label, about)
      one.addEventListener('click', press)
      job.buttons[key] = one
      actions.append(one)
    }
    row.append(name, words, bar, actions)
    list.append(row)
    jobs.push(job)
    show(job, 'waiting', size(file.size))
  }
  if (!jobs.length) return
  box.hidden = false
  document.getElementById('upload-title').focus()
  next()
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

document.getElementById('pick').addEventListener('click', () => picker.click())
button('more').addEventListener('click', () => picker.click())
picker.addEventListener('change', () => {
  add([...picker.files])
  picker.value = '' // So that the same file can be chosen again.
})
button('start').addEventListener('click', () => {
  started = true
  summary()
  next()
})
button('both').addEventListener('click', () => {
  for (const job of jobs.filter((one) => one.state === 'asking')) {
    job.both = true
    again(job)
  }
})
button('close').addEventListener('click', () => {
  const done = count('done')
  jobs.forEach(cancel)
  if (done) return
  jobs.length = 0
  list.replaceChildren()
  started = false
  box.hidden = true
  document.getElementById('pick').focus()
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
  if (started && count('waiting', 'sending', 'asking')) event.preventDefault()
})

// Drag and drop, anywhere on the page.
const holdsFiles = (event) => event.dataTransfer?.types.includes('Files')
let depth = 0
document.addEventListener('dragenter', (event) => {
  if (!holdsFiles(event)) return
  depth += 1
  document.body.classList.add('dropping')
})
document.addEventListener('dragleave', (event) => {
  if (!holdsFiles(event)) return
  depth -= 1
  if (depth <= 0) document.body.classList.remove('dropping')
})
document.addEventListener('dragover', (event) => {
  if (holdsFiles(event)) event.preventDefault()
})
document.addEventListener('drop', (event) => {
  if (!holdsFiles(event)) return
  event.preventDefault()
  depth = 0
  document.body.classList.remove('dropping')
  const entries = [...event.dataTransfer.items].filter((one) => one.kind === 'file')
  const files = entries.filter((one) => !one.webkitGetAsEntry?.()?.isDirectory)
  add(files.map((one) => one.getAsFile()).filter(Boolean))
  if (files.length < entries.length) {
    box.hidden = false
    says.textContent = 'A whole folder cannot be dropped here. Open it and drop the files inside.'
  }
})
