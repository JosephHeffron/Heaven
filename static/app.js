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
