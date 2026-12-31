// Small helps. Every page works without them.

// A second press while a form is on its way would send it twice.
document.addEventListener('submit', (event) => {
  const form = event.target
  if (event.defaultPrevented || form.method !== 'post') return
  if (form.dataset.sent) event.preventDefault()
  form.dataset.sent = 'yes'
})
// The Back button can bring back a page whose form was sent.
window.addEventListener('pageshow', () => {
  for (const form of document.forms) delete form.dataset.sent
})

for (const input of document.querySelectorAll('.copy'))
  input.addEventListener('focus', () => input.select())

// A picture that could not be drawn makes way for the icon under it.
const missing = (img) => img.matches?.('.thumb') && img.remove()
document.addEventListener('error', (event) => missing(event.target), true)
for (const img of document.querySelectorAll('.thumb'))
  if (img.complete && !img.naturalWidth && img.currentSrc) missing(img)

// Menus: one open at a time, closed by Escape or a press beside them, and never off the screen.
const closeMenus = (but = null) => {
  for (const menu of document.querySelectorAll('.menu[open]')) if (menu !== but) menu.open = false
}
document.addEventListener(
  'toggle',
  ({ target }) => {
    if (!target.open) return
    if (target.matches('.find-phone')) target.querySelector('input').focus()
    if (!target.matches('.menu')) return
    closeMenus(target)
    const button = target.getBoundingClientRect()
    const height = target.querySelector('.menu__box').offsetHeight + 8
    const bar = document.querySelector('.places')
    const floor = bar && getComputedStyle(bar).position === 'fixed' ? bar.offsetTop : innerHeight
    target.classList.toggle('menu--up', button.bottom + height > floor && button.top > height)
  },
  true,
)
document.addEventListener('click', (event) => {
  closeMenus(event.target.closest('.menu'))
  if (event.target.closest('.menu__box a')) closeMenus()
})
document.addEventListener('keydown', (event) => {
  const menu = event.key === 'Escape' && event.target.closest?.('.menu[open]')
  if (!menu) return
  menu.open = false
  menu.querySelector('summary').focus()
})
document.addEventListener('focusin', (event) => closeMenus(event.target.closest('.menu')))

// Going back to a list, with our own Back, Cancel or Undo, returns to the same order and the same
// place in it. The browser's Back button does that by itself.
const remember = (name, value) => {
  try {
    if (value === undefined) return JSON.parse(sessionStorage.getItem(name))
    if (value === null) sessionStorage.removeItem(name)
    else sessionStorage.setItem(name, JSON.stringify(value))
  } catch {
    // Private windows may keep nothing. Then a list opens at its top.
  }
  return null
}
const isList = document.querySelector('[data-place]')
const isSearch = new URLSearchParams(location.search).has('q')
if (isList) {
  if (remember('returns')) {
    const at = remember(`at:${location.pathname}${location.search}`)
    if (at) {
      scrollTo(0, at)
      document.querySelector('.says').classList.add('says--near')
    }
  }
  if (!isSearch) remember(`order:${location.pathname}`, location.search)
  window.addEventListener('pagehide', () =>
    remember(`at:${location.pathname}${location.search}`, Math.round(scrollY)),
  )
}
remember('returns', null)
// What lies over the list can be put away.
for (const note of document.querySelectorAll('.says--near .notice, .notice--undo')) {
  const close = document.createElement('button')
  const cross = document.querySelector('#upload-close .icon')
  close.type = 'button'
  close.className = 'tap'
  close.setAttribute('aria-label', 'Close message')
  close.append(cross ? cross.cloneNode(true) : '×')
  close.addEventListener('click', () => note.remove())
  note.append(close)
}
for (const link of document.querySelectorAll('a[data-returns]')) {
  const order = link.search ? '' : remember(`order:${link.pathname}`)
  if (order) link.search = order
  link.addEventListener('click', () => remember('returns', true))
}
document.addEventListener('submit', (event) => {
  if (event.target.matches('[data-returns]')) remember('returns', true)
})
