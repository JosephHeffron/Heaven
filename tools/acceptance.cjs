// The whole of Heaven with its live settings, behind Caddy with HTTPS, used by Alice on a phone and
// Bob on a laptop in a real browser. Makes everything in a temporary folder and removes it.
//
//   node tools/acceptance.cjs          needs Playwright with Chromium, and Caddy (CADDY=/path/to/caddy)
//   VIDEO_MB=2000 PICTURES=/tmp/pictures node tools/acceptance.cjs
const { spawn, execFileSync } = require('node:child_process')
const { createHash, randomBytes } = require('node:crypto')
const fs = require('node:fs')
const net = require('node:net')
const os = require('node:os')
const path = require('node:path')
const { chromium, devices } = require('playwright')

const APP = path.dirname(__dirname)
const BIN = path.join(APP, '.venv/bin')
const CADDY = process.env.CADDY || 'caddy'
const VIDEO_MB = Number(process.env.VIDEO_MB || 300)
const PASSWORD = 'correct horse battery'
const [WEB, HTTPS, LINE] = [18000, 18443, 18444]
const HOME = `https://localhost:${LINE}`
const work = fs.mkdtempSync(path.join(os.tmpdir(), 'heaven-acceptance-'))
const started = []
let steps = 0

const env = (data, more = {}) => ({
  PATH: process.env.PATH, HOME: work, HEAVEN_ENV: '/dev/null', DEBUG: '', BEHIND_PROXY: '1',
  SECRET_KEY: randomBytes(32).toString('hex'), ALLOWED_HOSTS: 'localhost', DATA_DIR: data,
  MIN_FREE_MB: '1', ...more,
})
const manage = (data, ...args) =>
  execFileSync(`${BIN}/python`, ['manage.py', ...args], { cwd: APP, env: env(data), encoding: 'utf8' })
const sha = (file) => {
  const hash = createHash('sha256')
  const fd = fs.openSync(file, 'r')
  const part = Buffer.alloc(1 << 20)
  for (let n; (n = fs.readSync(fd, part)); ) hash.update(part.subarray(0, n))
  fs.closeSync(fd)
  return hash.digest('hex')
}
const pause = (ms) => new Promise((go) => setTimeout(go, ms))
function ok(what, true_) {
  if (!true_) throw new Error(`FAILED: ${what}`)
  steps += 1
  console.log(`  ok  ${what}`)
}

function run(command, args, options) {
  const log = fs.openSync(path.join(work, 'log'), 'a')
  const child = spawn(command, args, { stdio: ['ignore', log, log], ...options })
  child.on('error', (error) => console.log(String(error)))
  started.push(child)
  return child
}
async function serve(data, more) {
  const child = run(`${BIN}/gunicorn`, ['config.wsgi', `--bind=127.0.0.1:${WEB}`, '--workers=2', '--threads=16', '--no-control-socket'], { cwd: APP, env: env(data, more) })
  for (let turn = 0; turn < 60; turn += 1) {
    const answer = await fetch(`http://localhost:${WEB}/health/`).catch(() => null)
    if (answer?.ok) return child
    await pause(250)
  }
  throw new Error('Heaven did not start')
}
const stop = (child) => new Promise((go) => (child.once('exit', go), child.kill('SIGTERM')))

// The line between the browser and Caddy, so that it can really be cut.
const line = { open: new Set(), up: true, passed: 0 }
const wire = net.createServer((near) => {
  if (!line.up) return near.destroy()
  const far = net.connect(HTTPS, '127.0.0.1')
  line.open.add(near)
  near.on('data', (data) => (line.passed += data.length))
  near.pipe(far).pipe(near)
  for (const [one, other] of [[near, far], [far, near]]) {
    one.on('error', () => {})
    one.on('close', () => (other.destroy(), line.open.delete(near)))
  }
})
function cut() {
  line.up = false
  for (const one of line.open) one.destroy()
}

async function join(browser, link, name, device) {
  const context = await browser.newContext({ ...device, ignoreHTTPSErrors: true, acceptDownloads: true })
  const page = await context.newPage()
  page.on('pageerror', (error) => { throw error })
  await page.goto(link)
  await page.fill('[name=name]', name)
  await page.fill('[name=password]', PASSWORD)
  await page.click('main button')
  return page
}
async function signIn(browser, email, device = {}) {
  const context = await browser.newContext({ ...device, ignoreHTTPSErrors: true, acceptDownloads: true })
  const page = await context.newPage()
  await page.goto(HOME)
  await page.fill('[name=email]', email)
  await page.fill('[name=password]', PASSWORD)
  await page.click('main button')
  await page.waitForURL(`${HOME}/`)
  return page
}
async function save(page, name) {
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name, exact: true }).first().click(),
  ])
  const file = path.join(work, `got-${randomBytes(4).toString('hex')}`)
  await download.saveAs(file)
  return { file, name: download.suggestedFilename() }
}
const row = (page, name) => page.locator('.sending li', { hasText: name })
async function upload(page, files) {
  await page.setInputFiles('#files', files)
  await page.click('#ask-start')
}
const finished = (page) => page.waitForSelector('#upload[data-state=done]:visible', { timeout: 60000 })
async function picture(page, name) {
  if (process.env.PICTURES) {
    fs.mkdirSync(process.env.PICTURES, { recursive: true })
    await page.screenshot({ path: path.join(process.env.PICTURES, `${name}.png`) })
  }
}
const invite = (data, email, role) =>
  HOME + execFileSync(`${BIN}/python`, ['manage.py', 'shell', '-v0', '-c',
    `from accounts.models import Invite; print(Invite.objects.make(email='${email}', role='${role}', by=None))`],
    { cwd: APP, env: env(data), encoding: 'utf8' }).trim()

async function main() {
  const data = path.join(work, 'data')
  manage(data, 'prepare_data')
  manage(data, 'migrate', '-v0')
  manage(data, 'collectstatic', '--noinput', '-v0')
  fs.writeFileSync(path.join(work, 'Caddyfile'), `{
  admin off
  skip_install_trust
  auto_https disable_redirects
  servers {
    protocols h1 h2
  }
}
https://localhost:${HTTPS} {
  bind 127.0.0.1
  tls internal
  request_body {
    max_size 9MB
  }
  reverse_proxy 127.0.0.1:${WEB}
}`)
  run(CADDY, ['run', '--adapter', 'caddyfile', '--config', path.join(work, 'Caddyfile')], { env: { PATH: process.env.PATH, HOME: work, XDG_DATA_HOME: work } })
  let app = await serve(data)
  await new Promise((go) => wire.listen(LINE, '127.0.0.1', go))
  await pause(1500)

  // A real JPEG to have a preview of, and a "video" of noise, so that nothing can hide in it.
  const photo = path.join(work, 'Tree.jpg')
  execFileSync(`${BIN}/python`, ['-c', `from PIL import Image; Image.effect_noise((4000, 3000), 60).save(${JSON.stringify(photo)}, quality=95)`])
  const video = path.join(work, 'Christmas morning.mov')
  const fd = fs.openSync(video, 'w')
  for (let mb = 0; mb < VIDEO_MB; mb += 1) fs.writeSync(fd, randomBytes(1 << 20))
  fs.closeSync(fd)

  const browser = await chromium.launch()
  const { defaultBrowserType, ...phone } = devices['iPhone 13']
  const laptop = { viewport: { width: 1280, height: 800 } }

  console.log('\n1. Alice, on a phone, makes Christmas and uploads a photo and a large video')
  const alice = await join(browser, invite(data, 'alice@example.com', 'member'), 'Alice', phone)
  await alice.waitForURL(`${HOME}/`)
  ok('she lands in Family Drive, shared with the family', await alice.getByText('Shared with your family').isVisible())
  await alice.click('text=New folder')
  await alice.fill('[name=name]', 'Christmas')
  await alice.click('main button')
  await alice.click('text=Christmas')
  let asked = 0
  alice.on('request', (request) => (asked += request.url().includes('/uploads/')))
  await alice.setInputFiles('#files', [photo, video])
  ok('where it goes and who will see it show before anything is sent', (await alice.locator('#ask').innerText()).includes('Family Drive / Christmas') && (await alice.locator('#ask').innerText()).includes('Everyone in your family') && asked === 0)
  await picture(alice, 'phone-upload')
  await alice.click('#ask-start')
  await row(alice, 'morning.mov').getByText('%').waitFor()
  await picture(alice, 'phone-progress')
  await finished(alice)
  await alice.click('#upload-close')
  await alice.locator('.files img').first().evaluate((img) => img.complete || new Promise((go) => (img.onload = go)))
  ok('the photo has a small picture', await alice.locator('.files img').evaluate((img) => img.naturalWidth > 0))
  await picture(alice, 'phone-christmas')

  console.log('\n2. Bob, on a laptop, downloads both')
  const bob = await join(browser, invite(data, 'bob@example.com', 'member'), 'Bob', laptop)
  await bob.click('text=Christmas')
  await picture(bob, 'laptop-christmas')
  for (const original of [photo, video]) {
    const got = await save(bob, path.basename(original))
    ok(`${path.basename(original)}: same name, same ${fs.statSync(original).size} bytes, same SHA-256`, got.name === path.basename(original) && sha(got.file) === sha(original))
    fs.unlinkSync(got.file)
  }

  console.log('\n3. What Bob and a visitor cannot do')
  ok('Bob is not offered Trash or Rename', (await bob.getByText('Move to Trash').count()) === 0)
  const shared = await alice.getByRole('link', { name: 'Tree.jpg', exact: true }).first().getAttribute('href')
  await alice.goto(`${HOME}/mine/`)
  const diary = path.join(work, 'Diary.txt')
  fs.writeFileSync(diary, 'only mine')
  await upload(alice, [diary])
  await finished(alice)
  await alice.click('#upload-close')
  await picture(alice, 'phone-mine')
  const secret = await alice.getByRole('link', { name: 'Diary.txt', exact: true }).first().getAttribute('href')
  const token = await bob.locator('[name=csrfmiddlewaretoken]').first().inputValue()
  const as = (page, method, address) => page.request.fetch(HOME + address, { method, maxRedirects: 0, headers: { 'X-CSRFToken': token, Referer: HOME } }).then((a) => a.status())
  ok('Bob trashing her photo by its address: 403', (await as(bob, 'POST', `${shared}trash/`)) === 403)
  ok('Bob opening her private file by its address: 404', (await as(bob, 'GET', secret)) === 404)
  ok('and trashing, sharing or previewing it: 404', (await as(bob, 'POST', `${secret}trash/`)) === 404 && (await as(bob, 'GET', `${secret}share/`)) === 404 && (await as(bob, 'GET', `${secret}preview/`)) === 404)
  const visitor = await (await browser.newContext({ ignoreHTTPSErrors: true })).newPage()
  for (const address of [shared, secret, `${shared}preview/`]) {
    const answer = await visitor.request.get(HOME + address, { maxRedirects: 0 })
    ok(`a visitor who is signed out gets the sign-in page for ${address.replace(/[0-9a-f-]{30,}/, '…')}`, answer.status() === 302 && answer.headers().location.startsWith('/account/sign-in/'))
  }

  console.log('\n4a. Names that are taken')
  await alice.goto(`${HOME}/family/`)
  await alice.click('text=Christmas')
  const other = path.join(work, 'other')
  fs.mkdirSync(other)
  fs.writeFileSync(path.join(other, 'Tree.jpg'), 'another tree')
  fs.writeFileSync(path.join(other, 'New.txt'), 'new')
  await upload(alice, [path.join(other, 'Tree.jpg'), path.join(other, 'New.txt')])
  await row(alice, 'New.txt').getByText('Uploaded').waitFor()
  await row(alice, 'Tree.jpg').getByText('Keep both?').waitFor()
  ok('she is asked, and the other file goes on', true)
  await picture(alice, 'phone-duplicate')
  await row(alice, 'Tree.jpg').getByRole('button', { name: 'Keep both' }).click()
  await finished(alice)
  await bob.reload()
  const [first, second] = [await save(bob, 'Tree.jpg'), await save(bob, 'Tree (2).jpg')]
  ok('both are there, and the first one is as it was', sha(first.file) === sha(photo) && fs.readFileSync(second.file, 'utf8') === 'another tree')

  console.log('\n4b. The connection drops in the middle of the video')
  await alice.goto(`${HOME}/family/`)
  await alice.click('text=Christmas')
  const again = path.join(work, 'Second video.mov')
  fs.copyFileSync(video, again)
  line.passed = 0
  await upload(alice, [again])
  while (line.passed < (VIDEO_MB / 3) * (1 << 20)) await pause(20)
  cut()
  await row(alice, 'Second video').getByText('Connection lost').waitFor()
  await pause(2500)
  line.up = true
  await finished(alice)
  ok(`it went on by itself, sending ${Math.round(line.passed / (1 << 20))} MB in all for a file of ${VIDEO_MB} MB`, line.passed < (VIDEO_MB + 40) * (1 << 20))
  await bob.reload()
  const resumed = await save(bob, 'Second video.mov')
  ok('and Bob gets the same bytes', sha(resumed.file) === sha(video))

  console.log('\n4c. Two people give two files the same name at the same moment')
  const race = async (page, text) => {
    const file = path.join(work, text, 'same.txt')
    fs.mkdirSync(path.dirname(file))
    fs.writeFileSync(file, text)
    await page.goto(`${HOME}/family/`)
    await page.setInputFiles('#files', file)
    return () => page.click('#ask-start')
  }
  const press = [await race(alice, 'from Alice'), await race(bob, 'from Bob')]
  await Promise.all(press.map((one) => one()))
  for (const page of [alice, bob]) {
    await page.locator('.sending [data-state=done], .sending [data-state=asking]').waitFor()
    const keep = page.locator('.sending').getByRole('button', { name: 'Keep both' })
    if (await keep.isVisible()) await keep.click()
    await finished(page)
  }
  await bob.click('#upload-close')
  await bob.reload()
  const texts = [await save(bob, 'same.txt'), await save(bob, 'same (2).txt')].map((got) => fs.readFileSync(got.file, 'utf8'))
  ok('both are kept', texts.sort().join() === 'from Alice,from Bob')

  console.log('\n4d. Trash and back')
  await alice.goto(`${HOME}/family/`)
  await alice.click('text=Christmas')
  const line1 = alice.locator('.files tbody tr').filter({ has: alice.getByRole('link', { name: 'Tree.jpg', exact: true }) })
  await line1.locator('summary').click()
  await line1.getByText('Move to Trash').click()
  ok('it is gone for Bob as well', (await as(bob, 'GET', shared)) === 404)
  await bob.goto(`${HOME}/trash/`)
  ok('Bob does not find it in his Trash', (await bob.getByText('Tree.jpg').count()) === 0)
  await alice.goto(`${HOME}/trash/`)
  await picture(alice, 'phone-trash')
  await alice.getByRole('button', { name: 'Put back Tree.jpg' }).click()
  await alice.goto(`${HOME}/family/`)
  await alice.click('text=Christmas')
  await line1.locator('summary').click()
  await line1.getByText('Move to Trash').click()
  await alice.getByRole('button', { name: 'Undo' }).click()
  await alice.getByText('is back in Family Drive / Christmas').waitFor()
  ok('Undo does the same at once, and she stays in the folder', (await alice.locator('h1').innerText()) === 'Christmas')
  await bob.goto(`${HOME}/family/`)
  await bob.click('text=Christmas')
  ok('Alice puts it back, and it is the same photo', sha((await save(bob, 'Tree.jpg')).file) === sha(photo))

  console.log('\n4e. Three photos from the phone, found on the laptop')
  await alice.goto(`${HOME}/family/`)
  await alice.click('text=New folder')
  await alice.fill('[name=name]', 'Lake')
  await alice.click('main button')
  await alice.click('text=Lake')
  const three = ['Dock.jpg', 'Boat.jpg', 'Sunset.jpg'].map((name) => path.join(work, name))
  execFileSync(`${BIN}/python`, ['-c', `import sys; from PIL import Image
for at, name in enumerate(sys.argv[1:]): Image.new('RGB', (1600, 1200), (60, 60 + 60 * at, 160)).save(name)`, ...three])
  await upload(alice, three)
  await finished(alice)
  ok('she reads "3 of 3 uploaded"', await alice.getByText('3 of 3 uploaded', { exact: true }).first().isVisible())
  await alice.waitForFunction(() => document.querySelectorAll('.files tbody tr').length === 3)
  await picture(alice, 'phone-three')
  await bob.goto(`${HOME}/family/`)
  await bob.fill('#q', 'boat')
  await bob.press('#q', 'Enter')
  await bob.waitForURL(/q=boat/)
  await picture(bob, 'laptop-search')
  const [arrow] = await Promise.all([bob.waitForEvent('download'), bob.getByRole('link', { name: 'Download Boat.jpg' }).first().click()])
  const boat = path.join(work, 'got-boat')
  await arrow.saveAs(boat)
  ok('Bob finds one and downloads it with one press, without More', sha(boat) === sha(three[1]) && (await bob.locator('.menu[open]').count()) === 0)
  await bob.goto(`${HOME}/family/?q=diary`)
  ok('her private file is not in his search', (await bob.getByText('No matches').isVisible()) && (await bob.getByText('Diary.txt').count()) === 0)
  await bob.goto(`${HOME}/nothing/`)
  await picture(bob, 'laptop-404')
  ok('a wrong address gets a page of ours', await bob.getByText('Nothing here').isVisible())
  for (const name of ['theme.css', 'app.css']) ok(`the error page finds ${name}`, (await as(bob, 'GET', `/static/${name}`)) === 200)

  console.log('\n4f. The disk is nearly full')
  await stop(app)
  const { bavail, bsize } = fs.statfsSync(data)
  app = await serve(data, { SECRET_KEY: 'the same for the rest of this run', MIN_FREE_MB: String(Math.floor((bavail * bsize) / (1 << 20)) + 1000) })
  const poor = await signIn(browser, 'alice@example.com', phone)
  await poor.click('text=Christmas')
  await poor.setInputFiles('#files', { name: 'One more.txt', mimeType: 'text/plain', buffer: Buffer.from('x') })
  await poor.click('#ask-start')
  await row(poor, 'One more').getByText('not enough space').waitFor()
  ok('she is told why, and nothing is half there', fs.readdirSync(path.join(data, 'partial')).length === 0)
  await picture(poor, 'phone-full')
  const reader = await signIn(browser, 'bob@example.com', laptop)
  await reader.click('text=Christmas')
  ok('what was there still downloads, unchanged', sha((await save(reader, 'Tree.jpg')).file) === sha(photo))

  console.log('\n5. Backup, and a restore somewhere else')
  manage(data, 'jobs', '--once')
  const backups = path.join(work, 'backups')
  console.log(`      ${manage(data, 'backup', backups).trim()}`)
  const newest = fs.readdirSync(backups).filter((name) => name.endsWith('Z')).sort().pop()
  const restored = path.join(work, 'restored')
  console.log(`      ${manage(restored, 'restore', path.join(backups, newest), '--to', restored).trim()}`)
  await stop(app)
  fs.renameSync(data, path.join(work, 'lost'))
  app = await serve(restored)
  const after = await signIn(browser, 'bob@example.com', laptop)
  await after.click('text=Christmas')
  ok('Bob signs in to the restored Heaven and gets both files', sha((await save(after, 'Tree.jpg')).file) === sha(photo) && sha((await save(after, 'Christmas morning.mov')).file) === sha(video))

  const memory = execFileSync('ps', ['-o', 'rss=', '--ppid', String(app.pid)], { encoding: 'utf8' }).trim().split('\n').map(Number)
  console.log(`\nLargest server process after that: ${Math.round(Math.max(...memory) / 1024)} MB, with files of ${VIDEO_MB} MB.`)
  await browser.close()
}

main()
  .then(() => console.log(`\nAll ${steps} checks passed.`))
  .catch((error) => {
    console.log(error)
    console.log(fs.readFileSync(path.join(work, 'log'), 'utf8').split('\n').slice(-30).join('\n'))
    process.exitCode = 1
  })
  .finally(() => {
    for (const child of started) child.kill('SIGTERM')
    wire.close()
    cut()
    setTimeout(() => {
      fs.rmSync(work, { recursive: true, force: true })
      process.exit()
    }, 1500)
  })
