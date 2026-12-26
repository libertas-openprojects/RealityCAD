import * as T from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'

const V = T.Vector3
export const palette = {
  ll: 0x45bdbb,
  rie: 0x779ce4,
  ma: 0xefad55,
  bed: 0x899cb1,
  track: 0xaebaca,
  solid: 0x86b9cc,
}
const accents = {
  ma_column: 0xb1bdce,
  ma_mask: 0x6ab5be,
  ma_wafer: 0x5ad9e3,
  ma_base: 0xc2cbda,
  ma_microscope_0: 0x475971,
  ma_microscope_1: 0x475971,
  ma_fresnel: 0x65b9d1,
  ma_bearing_stub: 0x67788c,
  rie_window: 0x264457,
  rie_door: 0xa1b8ed,
  track_rail: 0xb4c6d9,
}
const directions = {
  Isometric: [0.61, -1, 0.74],
  Front: [0, -1, 0],
  Top: [0, -0.00001, 1],
  Right: [1, 0, 0],
  Back: [0, 1, 0],
  Left: [-1, 0, 0],
}
export const views = Object.keys(directions)

export function viewer(stage, pick, hover) {
  const renderer = new T.WebGLRenderer({ antialias: true, alpha: true })
  const canvas = renderer.domElement
  stage.append(canvas)
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio))
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = T.PCFSoftShadowMap
  const scene = new T.Scene(),
    camera = new T.OrthographicCamera()
  camera.up.set(0, 0, 1)
  const controls = new OrbitControls(camera, canvas)
  controls.screenSpacePanning = true
  controls.zoomToCursor = true
  const pmrem = new T.PMREMGenerator(renderer)
  const room = new RoomEnvironment()
  scene.environment = pmrem.fromScene(room, 0.04).texture
  scene.environmentIntensity = 0.76
  room.dispose()
  pmrem.dispose()
  const key = new T.DirectionalLight(0xfff7ee, 1.67)
  key.castShadow = true
  key.shadow.mapSize.set(2048, 2048)
  key.shadow.bias = -0.0002
  scene.add(key, key.target, new T.HemisphereLight(0xe4f0ff, 0xa9b8cb, 1.1))
  const rim = new T.DirectionalLight(0xc3deff, 1.35)
  rim.position.set(-1, 1, 0.6)
  scene.add(rim)
  const grid = new T.GridHelper(1, 100, 0x899fbc, 0x738aab)
  grid.rotation.x = Math.PI / 2
  grid.material.transparent = true
  grid.material.opacity = 0.19
  grid.material.depthWrite = false
  const shadow = new T.Mesh(new T.PlaneGeometry(1, 1), new T.ShadowMaterial({ opacity: 0.34 }))
  shadow.receiveShadow = true
  scene.add(grid, shadow)
  const content = new T.Group()
  scene.add(content)
  const marker = new T.Box3Helper(new T.Box3(), 0xff725e)
  marker.material.depthTest = false
  marker.material.transparent = true
  marker.renderOrder = 10
  marker.visible = false
  scene.add(marker)
  let items = [],
    radius = 1,
    center = new V(),
    selected = [],
    xray = false,
    exploded = false,
    edges = true
  let dirty = true,
    view = 'Isometric'
  function render() {
    dirty = true
  }
  function tick() {
    if (dirty) {
      renderer.render(scene, camera)
      axes()
      dirty = false
    }
    requestAnimationFrame(tick)
  }
  controls.addEventListener('change', render)
  controls.addEventListener('start', () => hover(null))
  function axes() {
    const ctx = document.querySelector('#axes').getContext('2d')
    ctx.clearRect(0, 0, 188, 188)
    const rot = camera.quaternion.clone().invert()
    const dirs = [
      [1, 0, 0],
      [0, 1, 0],
      [0, 0, 1],
    ].map((d, i) => ({ v: new V(...d).applyQuaternion(rot), i }))
    for (const { v, i } of dirs.sort((a, b) => a.v.z - b.v.z)) {
      const x = 94 + v.x * 59,
        y = 94 - v.y * 59,
        color = ['#ff8684', '#75d79d', '#7dbaff'][i]
      ctx.strokeStyle = color
      ctx.fillStyle = color
      ctx.lineWidth = 4
      ctx.beginPath()
      ctx.moveTo(94, 94)
      ctx.lineTo(x, y)
      ctx.stroke()
      ctx.beginPath()
      ctx.arc(x, y, 13, 0, 2 * Math.PI)
      ctx.fill()
      ctx.font = 'bold 17px sans-serif'
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillStyle = '#132034'
      ctx.fillText('XYZ'[i], x, y + 1)
    }
    document.querySelector('#scale').textContent = Math.round(100 * camera.zoom) + '%'
  }
  function frame(name = view) {
    if (!items.length) return
    view = name
    const box = new T.Box3()
    for (const p of items) if (p.mesh.visible) box.expandByObject(p.mesh)
    if (box.isEmpty()) return
    const focus = box.getCenter(new V())
    const dir = new V(...directions[view]).normalize()
    camera.position.copy(focus).addScaledVector(dir, radius * 3)
    camera.near = radius * 0.001
    camera.far = radius * 10
    camera.zoom = 1
    controls.target.copy(focus)
    controls.update()
    camera.updateMatrixWorld()
    const rect = new T.Box3()
    for (const p of items)
      if (p.mesh.visible) {
        const attr = p.mesh.geometry.attributes.position
        const matrix = new T.Matrix4().multiplyMatrices(camera.matrixWorldInverse, p.mesh.matrixWorld)
        const temp = new V()
        for (let i = 0; i < attr.count; i++)
          rect.expandByPoint(temp.fromBufferAttribute(attr, i).applyMatrix4(matrix))
      }
    const offset = rect.getCenter(new V())
    offset.z = 0
    offset.applyQuaternion(camera.quaternion)
    controls.target.add(offset)
    camera.position.add(offset)
    const size = rect.getSize(new V()),
      aspect = stage.clientWidth / stage.clientHeight
    const h = Math.max(size.y / 0.75, size.x / aspect / 0.89) / 2
    camera.top = h
    camera.bottom = -h
    camera.left = -h * aspect
    camera.right = h * aspect
    camera.updateProjectionMatrix()
    controls.update()
    render()
    document.querySelector('#view span').textContent = view
  }
  new ResizeObserver(() => {
    if (!stage.clientWidth || !stage.clientHeight) return
    renderer.setSize(stage.clientWidth, stage.clientHeight, false)
    frame()
  }).observe(stage)
  function load(parts) {
    for (const p of items) {
      for (const obj of [p.mesh, p.lines]) {
        obj.material.dispose()
        obj.geometry.dispose()
      }
    }
    marker.visible = false
    content.clear()
    items = parts
    selected = []
    exploded = false
    const box = new T.Box3()
    for (const p of parts) {
      const geom = new T.BufferGeometry()
      geom.setAttribute('position', new T.Float32BufferAttribute(p.xyz, 3))
      geom.setIndex(p.indices)
      geom.computeVertexNormals()
      const mat = new T.MeshStandardMaterial({
        metalness: 0.52,
        roughness: 0.38,
        side: T.DoubleSide,
        polygonOffset: true,
        polygonOffsetFactor: 1,
        polygonOffsetUnits: 1,
      })
      const mesh = new T.Mesh(geom, mat)
      mesh.castShadow = true
      mesh.receiveShadow = true
      p.mesh = mesh
      mesh.userData.part = p
      p.lines = new T.LineSegments(
        new T.EdgesGeometry(geom, 28),
        new T.LineBasicMaterial({
          color: 0x122239,
          transparent: true,
          opacity: 0.6,
        }),
      )
      mesh.add(p.lines)
      content.add(mesh)
      box.expandByObject(mesh)
      p.origin = new T.Box3().setFromObject(mesh).getCenter(new V())
      delete p.xyz
      delete p.indices
    }
    center = box.getCenter(new V())
    radius = box.getSize(new V()).length()
    grid.scale.setScalar(radius * 3)
    grid.position.set(center.x, center.y, box.min.z - radius * 0.004)
    shadow.scale.setScalar(radius * 4)
    shadow.position.copy(grid.position)
    shadow.position.z += radius * 0.0005
    key.position.copy(center).addScaledVector(new V(-0.4, -0.6, 1), radius * 2)
    key.target.position.copy(center)
    Object.assign(key.shadow.camera, {
      left: -radius,
      right: radius,
      top: radius,
      bottom: -radius,
      near: 0.01 * radius,
      far: 5 * radius,
    })
    key.shadow.camera.updateProjectionMatrix()
    key.shadow.normalBias = radius * 0.0012
    setStyle()
    frame('Isometric')
  }
  function setStyle() {
    for (const p of items) {
      const active = selected.includes(p.id),
        mat = p.mesh.material
      mat.color.setHex(active && selected.length === 1 ? 0x48f5d2 : accents[p.id] || palette[p.group])
      mat.emissive.setHex(active && selected.length === 1 ? 0x117165 : 0)
      mat.opacity = xray && !active ? 0.27 : 1
      mat.transparent = mat.opacity < 1
      mat.depthWrite = !mat.transparent
      p.lines.visible = edges || active
      p.lines.material.color.setHex(active ? 0xc0fff0 : 0x132339)
      p.lines.material.opacity = xray && !active ? 0.25 : active ? 0.94 : 0.55
      p.mesh.position.set(0, 0, 0)
      if (exploded) {
        const delta = p.origin.clone().sub(center).multiplyScalar(0.48)
        delta.z *= 2
        p.mesh.position.copy(delta)
      }
    }
    shadow.visible = !xray && !exploded
    render()
  }
  const ray = new T.Raycaster()
  function hit(e) {
    const r = canvas.getBoundingClientRect()
    ray.setFromCamera(
      new T.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2),
      camera,
    )
    return ray.intersectObjects(
      items.map((p) => p.mesh).filter((m) => m.visible),
      false,
    )[0]?.object.userData.part
  }
  let start
  canvas.addEventListener('pointerdown', (e) => (start = [e.clientX, e.clientY]))
  canvas.addEventListener('pointerup', (e) => {
    if (start && e.button === 0 && Math.hypot(start[0] - e.clientX, start[1] - e.clientY) < 4) pick(hit(e))
    start = null
  })
  canvas.addEventListener('pointermove', (e) => {
    if (!e.buttons) hover(hit(e), e)
  })
  canvas.addEventListener('pointerleave', () => hover(null))
  tick()
  return {
    load,
    frame,
    render,
    select(ids) {
      marker.visible = false
      selected = ids
      setStyle()
    },
    mark(finding) {
      if (!finding?.min_mm) return
      marker.box.set(new V(...finding.min_mm), new V(...finding.max_mm))
      marker.visible = true
      render()
    },
    toggle(id, on) {
      if (id === 'grid') grid.visible = on
      if (id === 'edges') edges = on
      if (id === 'xray') xray = on
      if (id === 'explode') {
        exploded = on
        marker.visible = false
      }
      if (['pan', 'orbit'].includes(id)) {
        controls.mouseButtons.LEFT = id === 'pan' ? T.MOUSE.PAN : T.MOUSE.ROTATE
        canvas.style.cursor = id === 'pan' ? 'grab' : 'default'
      }
      setStyle()
      if (id === 'explode') frame()
    },
  }
}
