import './style.css'
import { viewer, palette, views } from './viewer'
import {
  Box,
  Boxes,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Upload,
  Play,
  Search,
  Eye,
  EyeOff,
  PanelLeft,
  FolderTree,
  ChevronsDownUp,
  SlidersHorizontal,
  ShieldCheck,
  Download,
  Mouse,
  CircleHelp,
  Maximize2,
  Hand,
  Orbit,
  Scan,
  Layers,
  Grid2x2,
  Blend,
  Check,
  CheckCircle2,
  AlertTriangle,
  CircleX,
  Clock3,
  FlaskConical,
  Combine,
  MoveVertical,
  Expand,
  Drill,
  ArrowRightLeft,
  DoorOpen,
  Info,
  Copy,
  FileText,
  Focus,
  Component,
} from 'lucide'
const icons = {
  box: Box,
  boxes: Boxes,
  down: ChevronDown,
  right: ChevronRight,
  up: ChevronUp,
  upload: Upload,
  play: Play,
  search: Search,
  eye: Eye,
  hidden: EyeOff,
  panel: PanelLeft,
  tree: FolderTree,
  collapse: ChevronsDownUp,
  sliders: SlidersHorizontal,
  shield: ShieldCheck,
  download: Download,
  mouse: Mouse,
  help: CircleHelp,
  expand: Maximize2,
  hand: Hand,
  orbit: Orbit,
  fit: Scan,
  layers: Layers,
  grid: Grid2x2,
  xray: Blend,
  check: Check,
  pass: CheckCircle2,
  warn: AlertTriangle,
  fail: CircleX,
  time: Clock3,
  chem: FlaskConical,
  collision: Combine,
  seat: MoveVertical,
  envelope: Expand,
  drill: Drill,
  transfer: ArrowRightLeft,
  access: DoorOpen,
  info: Info,
  copy: Copy,
  file: FileText,
  focus: Focus,
  edges: Component,
}
const $ = (id) => document.getElementById(id)
const esc = (str) =>
  String(str).replace(
    /[&<>"']/g,
    (x) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[x],
  )
const icon = (name, size = 16, color = 'currentColor') =>
  '<svg width="' +
  size +
  '" height="' +
  size +
  '" viewBox="0 0 24 24" fill="none" stroke="' +
  color +
  '" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
  icons[name]
    .map(
      ([tag, props]) =>
        '<' +
        tag +
        ' ' +
        Object.entries(props)
          .map(([k, v]) => k + '="' + v + '"')
          .join(' ') +
        '/>',
    )
    .join('') +
  '</svg>'
document
  .querySelectorAll('[data-i]')
  .forEach((n) => (n.outerHTML = icon(n.dataset.i, n.closest('#tools') ? 19 : 16)))
const archive = window.realityArchive
const names = {
  baseline: 'Machine assembly',
  cross_module_interference: 'Module collision',
  floating_module: 'Floating module',
  sunk_module: 'Sunk module',
  misaligned_mount: 'Misaligned mount',
  blocked_access: 'Blocked access',
}
if (archive) {
  for (const key of Object.keys(names)) if (!archive[key]) delete names[key]
  $('import').hidden = true
  $('profiles').hidden = true
  $('run').innerHTML = icon('file') + 'Saved report'
}
const groups = {
  ll: 'Load lock',
  rie: 'RIE chamber',
  ma: 'Mask aligner',
  bed: 'Machine bed',
  track: 'Track rail',
  solid: 'Imported solids',
}
const profiles = {
  geometry: 'Assembly checks',
  systems: 'Assembly + systems',
  structural: 'Chamber buckling · FINAL',
}
const labels = {
  check_zero: [
    'chem',
    'Process constraints',
    'Declared substances and process rules only. STEP contains no verified material inventory.',
  ],
  assembly: ['box', 'Geometry validity', 'Checks solid validity, positive volume and fixture identity.'],
  interference: [
    'collision',
    'Interference',
    'Exact solid intersections after conservative bounding-box filtering.',
  ],
  seating: ['seat', 'Module seating', 'Mounting faces and bed datum.'],
  envelope: ['envelope', 'Envelope & gaps', 'Checks bed boundaries and horizontal gaps between modules.'],
  mounting: ['drill', 'Mount alignment', 'Nominal through-hole probes across the bed and mating plate.'],
  transfer: ['transfer', 'Transfer planes', 'Measured wafer heights and stack order.'],
  access: ['access', 'Access clearance', 'Rail corridor, top ports and aligner exposure volume.'],
  'interfaces and systems': [
    'tree',
    'Interfaces & states',
    'Physical and declared interfaces, operating states and failure paths.',
  ],
}
const fmt = (n, d = 2) => Number(n).toLocaleString('en-US', { maximumFractionDigits: d })
const line = (a, b) => '<div class="line"><span>' + esc(a) + '</span><b>' + esc(b) + '</b></div>'
const caption = (id) =>
  id
    .replace(/^(ll|rie|ma)_/, '')
    .replace(/_/g, ' ')
    .replace(/^./, (s) => s.toUpperCase())
let parts = [],
  selected = [],
  collapsed = new Set(['ma']),
  model = 'baseline',
  profile = 'geometry',
  compatible = false
let record,
  note,
  busy = false,
  timer,
  scene
function toast(text) {
  $('toast').textContent = text
  $('toast').hidden = false
  clearTimeout(timer)
  timer = setTimeout(() => ($('toast').hidden = true), 3600)
}
function modal(title, body) {
  $('dialogBody').innerHTML = '<h2>' + esc(title) + '</h2>' + body
  $('dialog').showModal()
}
$('close').onclick = () => $('dialog').close()
$('help').onclick = () =>
  modal(
    'Assembly inspector',
    '<p>Drag to orbit, right drag to pan, scroll to zoom. Select a part in the scene or assembly tree. Use the eye icons to reveal internal components.</p><p>Visibility, X-ray and exploded view change only the display. Gate runs always use the complete original geometry.</p><p>F · fit assembly &nbsp; E · edges &nbsp; X · X-ray<br>B · explode &nbsp; G · grid &nbsp; / · search &nbsp; Esc · clear</p><p>Imported files stay in build/gui on this machine. Only trusted STEP files should be opened. Assembly checks require the OL-000-001 contract.</p>',
  )
function menu(anchor, title, options, active, choose) {
  const m = $('menu'),
    r = anchor.getBoundingClientRect()
  m.innerHTML =
    '<h3>' +
    esc(title) +
    '</h3>' +
    Object.entries(options)
      .map(
        ([key, name]) =>
          '<button data-value="' +
          esc(key) +
          '">' +
          (key === active ? icon('check') : '<span style="width:16px"></span>') +
          esc(name) +
          '</button>',
      )
      .join('')
  m.hidden = false
  m.style.top = r.bottom + 7 + 'px'
  m.style.left = Math.max(6, Math.min(r.left, innerWidth - m.offsetWidth - 8)) + 'px'
  m.querySelectorAll('button').forEach(
    (b) =>
      (b.onclick = () => {
        m.hidden = true
        choose(b.dataset.value)
      }),
  )
}
document.addEventListener('pointerdown', (e) => {
  if (!$('menu').contains(e.target)) $('menu').hidden = true
})
function tab(showReport) {
  $('reportTab').classList.toggle('active', showReport)
  $('propsTab').classList.toggle('active', !showReport)
  $('report').hidden = !showReport
  $('properties').hidden = showReport
}
$('reportTab').onclick = () => tab(true)
$('propsTab').onclick = () => {
  properties()
  tab(false)
}
function select(ids, show = true) {
  selected = ids
  scene.select(ids)
  for (const p of parts) if (ids.includes(p.id)) collapsed.delete(p.group)
  tree()
  properties()
  if (show) tab(!ids.length)
  $('tree').querySelector('.selected')?.scrollIntoView({ block: 'nearest' })
}
function hover(p, e) {
  const h = $('hover')
  h.hidden = !p
  if (!p) return
  h.textContent = p.name
  const r = $('stage').getBoundingClientRect()
  h.style.left = Math.min(e.clientX - r.left + 15, r.width - h.offsetWidth - 6) + 'px'
  h.style.top = Math.max(4, e.clientY - r.top - 36) + 'px'
}
function tree() {
  const root = $('tree'),
    y = root.scrollTop,
    search = $('search').value.toLowerCase().trim()
  root.replaceChildren()
  function row(group, items, child) {
    const multi = !child && items.length > 1,
      allHidden = items.every((p) => !p.mesh.visible)
    const el = document.createElement('div')
    el.className =
      'row ' +
      (child ? 'child' : 'group') +
      (allHidden ? ' hiddenPart' : '') +
      (!multi && selected.includes(items[0].id) ? ' selected' : '')
    const color = '#' + palette[group].toString(16).padStart(6, '0')
    const label = multi ? groups[group] : items[0].name
    const closed = collapsed.has(group) && !search
    el.innerHTML =
      (multi
        ? '<button class="toggle ' +
          (closed ? 'closed' : '') +
          '" title="Expand or collapse">' +
          icon('down', 14) +
          '</button>'
        : child
          ? ''
          : '<span style="width:26px"></span>') +
      '<button class="label" title="' +
      esc(label) +
      '">' +
      icon(multi ? 'boxes' : 'box', child ? 15 : 17, child ? '#9caec6' : color) +
      '<span>' +
      esc(label) +
      '</span></button>' +
      (multi ? '<span class="count">' + items.length + '</span>' : '') +
      '<button class="eye" title="' +
      (allHidden ? 'Show ' : 'Hide ') +
      esc(label) +
      '">' +
      icon(allHidden ? 'hidden' : 'eye', 15) +
      '</button>'
    const toggle = () => {
      if (closed) collapsed.delete(group)
      else collapsed.add(group)
      tree()
    }
    if (multi) el.querySelector('.toggle').onclick = toggle
    el.querySelector('.label').onclick = multi ? toggle : () => select([items[0].id])
    el.querySelector('.eye').onclick = () => {
      items.forEach((p) => (p.mesh.visible = allHidden))
      scene.render()
      tree()
      properties()
    }
    root.append(el)
  }
  for (const [group, title] of Object.entries(groups)) {
    const all = parts.filter((p) => p.group === group)
    const matches = all.filter((p) => (p.name + ' ' + p.id + ' ' + title).toLowerCase().includes(search))
    if (!matches.length) continue
    row(group, all, false)
    if (all.length > 1 && (search || !collapsed.has(group))) matches.forEach((p) => row(group, [p], true))
  }
  if (!root.childElementCount) root.innerHTML = '<p>No matching parts.</p>'
  root.scrollTop = y
  $('stats').textContent =
    parts.filter((p) => p.mesh.visible).length + ' / ' + parts.length + ' parts visible'
}
$('search').oninput = tree
$('collapse').onclick = () => {
  collapsed = collapsed.size === Object.keys(groups).length ? new Set() : new Set(Object.keys(groups))
  tree()
}
function showAll() {
  parts.forEach((p) => (p.mesh.visible = true))
  select([], false)
  scene.frame()
}
$('showAll').onclick = showAll
function isolate(ids) {
  parts.forEach((p) => (p.mesh.visible = ids.includes(p.id)))
  select(ids, false)
  scene.frame()
}
function properties() {
  const p = parts.find((p) => selected.includes(p.id))
  if (!p) {
    $('properties').innerHTML =
      '<p>Select a part in the assembly tree or the viewport to inspect its geometry.</p>'
    return
  }
  $('properties').innerHTML =
    '<h2>' +
    esc(p.name) +
    '</h2>' +
    line('Part ID', p.id) +
    line('Module', groups[p.group]) +
    line('Solids', p.solids) +
    line('Volume', fmt(p.volume) + ' mm³') +
    '<h3>Bounds · mm</h3>' +
    ['X', 'Y', 'Z'].map((a, i) => line(a, fmt(p.min[i], 4) + ' → ' + fmt(p.max[i], 4))).join('') +
    '<h3>Dimensions · mm</h3>' +
    ['X', 'Y', 'Z'].map((a, i) => line(a, fmt(p.max[i] - p.min[i], 4))).join('') +
    '<p>Measured on the imported STEP in its original coordinates.</p><button class="outlined" id="isolate">' +
    icon('focus') +
    'Isolate</button><button id="restore" class="outlined">Show all</button>'
  $('isolate').onclick = () => isolate([p.id])
  $('restore').onclick = () => {
    showAll()
    scene.frame()
  }
}
function save(filename, value) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([value], { type: 'application/octet-stream' }))
  a.download = filename
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
$('download').onclick = () => save(record.run_id + '.json', JSON.stringify(record, null, 2))
function evidence() {
  if (record.systems)
    return (
      '<h3>Systems</h3>' +
      line('Interfaces', record.counts.interfaces) +
      line('States', record.counts.modes) +
      line('Failure paths', record.counts.paths)
    )
  const score = record.fem?.credibility?.vacuum
  if (!score) return ''
  let text = '<h3>Buckling · load lock</h3>' + line('Decision', record.fem.final ? 'FINAL' : 'Incomplete')
  for (const row of record.fem.history.vacuum) {
    const val = record.results.quantities[row.quantity],
      interval = record.results.uncertainty[row.quantity]
    if (val && interval)
      text +=
        line('λ₁ · ' + row.length + ' mm', fmt(val.value, 3)) +
        line('Observed span', fmt(interval.lower, 3) + ' – ' + fmt(interval.upper, 3))
  }
  if (score.change != null) text += line('Finest change', fmt(score.change * 100, 4) + '%')
  return text + '<p>' + esc(score.confidence) + '</p>'
}
function display() {
  const { gate, counts, timings_s: t, findings } = record
  const pass = gate.verdict === 'PASS',
    review = gate.verdict === 'REVIEW_REQUIRED'
  const tone = pass ? 'var(--pass)' : review ? '#f4bd63' : 'var(--bad)'
  const checks = gate.checks_run
  const problems = gate.failures
    .map((reason, i) => {
      const f = findings.find((x) => x.message === reason),
        feedback = gate.feedback?.[i]
      const ids = parts.filter((p) => f?.parts?.includes(p.id) || reason.includes(p.id)).map((p) => p.id)
      const description =
        f?.check === 'interference' && f.volume_mm3
          ? f.parts.join(' and ') + ' overlap by ' + fmt(f.volume_mm3, 4) + ' mm³'
          : reason
      return (
        '<div class="finding"><p>' +
        esc(description) +
        '</p><p>' +
        esc(feedback?.action || '') +
        '</p>' +
        (ids.length
          ? '<button data-index="' +
            i +
            '" data-focus="' +
            ids.join(',') +
            '">' +
            icon('focus') +
            'Inspect parts</button>'
          : '') +
        '</div>'
      )
    })
    .join('')
  const rows = checks.filter((key) => !key.includes('/'))
  const entries = rows
    .map((key) => {
      const [sym, label, text] = labels[key] || [
        'shield',
        key,
        'Evidence and solver settings are in the manifest.',
      ]
      const fail = findings.some(
        (f) =>
          f.check === key ||
          {
            clearance: 'envelope',
            exposure: 'access',
            corridor: 'access',
            mode: 'interfaces and systems',
            interface: 'interfaces and systems',
          }[f.check] === key,
      )
      return (
        '<details><summary>' +
        icon(sym) +
        esc(label) +
        '<div class="spacer"></div>' +
        (fail ? icon('fail', 16, 'var(--bad)') : pass ? icon('pass', 16, 'var(--pass)') : '') +
        icon('right', 13) +
        '</summary><p>' +
        esc(text) +
        '<br>' +
        fmt(t[key] * 1000, 1) +
        ' ms</p></details>'
      )
    })
    .join('')
  const skip = Object.entries(gate.skipped)
    .map(([k, v]) => '<p><b>' + esc(k) + '</b> — ' + esc(v) + '</p>')
    .join('')
  const limits = gate.limits
    .filter((x) => !x.startsWith('Wall seconds'))
    .map((x) => '<p>' + esc(x) + '</p>')
    .join('')
  $('report').innerHTML =
    '<div class="summary" style="--tone:' +
    tone +
    '">' +
    icon(pass ? 'pass' : review ? 'warn' : 'fail', 30) +
    '<div><strong>' +
    (pass
      ? 'All checks passed'
      : review
        ? 'Review required'
        : gate.verdict === 'ERROR'
          ? 'Run incomplete'
          : 'Gate failed') +
    '</strong><p>' +
    (pass ? rows.length + ' of ' + rows.length + ' checks passed' : gate.failures.length + ' findings') +
    '</p></div></div>' +
    problems +
    evidence() +
    '<h3>Checks<span>' +
    fmt(t.total) +
    ' s</span></h3>' +
    entries +
    '<h3>Run details</h3>' +
    line('Parts', counts.parts ?? '—') +
    line('Solid bodies', counts.bodies ?? '—') +
    line('Body pairs', counts.pairs ?? '—') +
    line('Exact pair checks', counts.completed ?? '—') +
    line('Run ID', record.run_id.slice(0, 8)) +
    (note ? '<button id="note">' + icon('file') + 'Download V&V note</button>' : '') +
    '<details><summary>' +
    icon('info') +
    'Scope & limits<div class="spacer"></div>' +
    icon('right', 13) +
    '</summary>' +
    '<p>' +
    esc(gate.disposition) +
    '</p>' +
    skip +
    limits +
    '</details>'
  $('report')
    .querySelectorAll('[data-focus]')
    .forEach(
      (b) =>
        (b.onclick = () => {
          if ($('explode').classList.contains('on')) $('explode').click()
          isolate(b.dataset.focus.split(','))
          const f = findings.find((x) => x.message === gate.failures[b.dataset.index])
          if (f?.min_mm) {
            scene.mark(f)
            toast('Red box · bounds of the intersection')
          }
        }),
    )
  if (note) $('note').onclick = () => save(record.run_id + '.md', note)
  $('report').scrollTop = 0
  tab(true)
}
function pending(state) {
  busy = state
  for (const id of ['run', 'profiles', 'examples', 'import'])
    $(id).disabled = state || (!compatible && ['run', 'profiles'].includes(id))
  $('download').disabled = state || !record
  $('status').textContent = state ? 'Working…' : archive ? 'Offline preview' : 'Local engine'
}
async function request(action, key, body) {
  if (archive) {
    const bytes = Uint8Array.from(atob(archive[key][action]), (ch) => ch.charCodeAt(0))
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))
    return [await new Response(stream).json(), key]
  }
  const res = await fetch('/' + action + '?model=' + encodeURIComponent(key) + '&profile=' + profile, {
    method: 'POST',
    headers: { 'X-RealityCAD': 'local' },
    body,
  })
  if (!res.ok)
    throw Error(
      res.status === 413
        ? 'This file exceeds 64 MiB.'
        : action === 'open'
          ? 'Could not open this STEP file.'
          : 'Gate failed to complete. Check the local server log.',
    )
  return [await res.json(), res.headers.get('X-Model')]
}
async function load(key, file) {
  if (busy) return
  pending(true)
  $('loading').hidden = false
  try {
    const [data, id] = await request('open', key, file)
    model = id
    profile = 'geometry'
    compatible = data.compatible
    selected = []
    note = record = null
    $('project').textContent = file ? file.name : 'OL-000-001'
    $('projectName').textContent = file ? 'Imported STEP' : names[key]
    $('search').value = ''
    $('explode').classList.remove('on')
    parts = data.parts.map((p) => ({
      ...p,
      group: p.id.split('_')[0],
      name: groups[p.id] || (p.id === 'track_rail' ? 'Track rail' : caption(p.id)),
    }))
    scene.load(parts)
    tree()
    properties()
    tab(true)
    $('loading').hidden = true
    if (compatible) await run()
    else
      $('report').innerHTML =
        '<h2>View only</h2><p>This model does not match the OL-000-001 assembly contract. You can inspect its geometry, but its fit and process checks have not run.</p>'
  } catch (e) {
    toast(e.message)
  } finally {
    $('loading').hidden = true
    pending(false)
  }
}
async function run() {
  pending(true)
  tab(true)
  record = note = null
  $('run').title = archive ? 'About this saved report' : 'Run ' + profiles[profile]
  $('report').innerHTML =
    '<div class="spinner"></div><h2>' +
    esc(profiles[profile]) +
    '</h2><p>Checking the original STEP assembly…</p>' +
    (profile === 'structural'
      ? '<p>CalculiX is running the Euler benchmark and mesh refinements. This can take several minutes.</p>'
      : '')
  try {
    const [data] = await request('gate', model)
    record = data.record
    note = data.note
    display()
  } catch (e) {
    $('report').innerHTML = '<h2>Run incomplete</h2><p>' + esc(e.message) + '</p>'
  } finally {
    pending(false)
  }
}
$('run').onclick = archive
  ? () =>
      modal(
        'Offline inspection',
        '<p>This file contains saved STEP display meshes and gate reports. Choose an example in the header to inspect it. Start RealityCAD in the project workspace to import new files and run new checks.</p>',
      )
  : run
$('profiles').onclick = () =>
  menu(
    $('profiles'),
    'Run a profile',
    Object.fromEntries(Object.entries(profiles).filter(([k]) => k !== 'structural' || model === 'baseline')),
    profile,
    (k) => {
      profile = k
      run()
    },
  )
$('examples').onclick = () => menu($('examples'), 'OL-000-001 · Examples', names, model, (k) => load(k))
$('import').onclick = () => $('file').click()
$('file').onchange = (e) => {
  const file = e.target.files[0]
  if (file) load('', file)
  e.target.value = ''
}
$('view').onclick = () =>
  menu(
    $('view'),
    'View',
    Object.fromEntries(views.map((v) => [v, v])),
    document.querySelector('#view span')?.textContent,
    (v) => scene.frame(v),
  )
$('fullscreen').onclick = () => document.body.classList.toggle('wide')
$('fit').onclick = () => scene.frame()
for (const id of ['orbit', 'pan', 'edges', 'grid', 'explode', 'xray'])
  $(id).onclick = () => {
    if (['orbit', 'pan'].includes(id))
      for (const other of ['orbit', 'pan']) $(other).classList.toggle('on', other === id)
    else $(id).classList.toggle('on')
    scene.toggle(id, $(id).classList.contains('on'))
    if (id === 'explode')
      toast(
        $('explode').classList.contains('on')
          ? 'Exploded display · Gate uses original positions'
          : 'Original positions restored',
      )
  }
document.onkeydown = (e) => {
  if (e.ctrlKey || e.altKey || e.metaKey || $('dialog').open) return
  if (e.key === 'Escape') {
    $('search').blur()
    $('menu').hidden = true
    select([])
    return
  }
  if (document.activeElement === $('search')) return
  if (e.key === '/') {
    e.preventDefault()
    $('search').focus()
    return
  }
  const action = { f: 'fit', b: 'explode', e: 'edges', x: 'xray', g: 'grid' }[e.key.toLowerCase()]
  if (action) $(action).click()
}
try {
  scene = viewer($('stage'), (p) => select(p ? [p.id] : []), hover)
  load('baseline')
} catch (e) {
  console.error(e)
  $('loading').textContent = '3D view unavailable. Enable WebGL 2 and reload.'
}
