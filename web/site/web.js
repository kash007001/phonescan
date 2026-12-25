// 网页的数据来源：库存在服务器，手机由浏览器直接读。交给界面的样子和软件的 /state 一样
import { readPhone } from "./reader.js"
import { lang } from "./words.js"

const APPLE = 0x5ac, sleep = ms => new Promise(r => setTimeout(r, ms))
const RENAME = { denied: "denied2", again: "again2" }  // 这两个代号界面里另有意思
const keep = { get: k => { try { return localStorage.getItem(k) } catch { return null } }, set: (k, v) => { try { localStorage.setItem(k, v) } catch {} }, del: k => { try { localStorage.removeItem(k) } catch {} } }
const pairs = {  // 和每台手机的配对记录，留在这个浏览器里
  get: id => { const v = keep.get("pair:" + id); if (!v) return null; try { const r = JSON.parse(v); for (const k of ["HostPrivateKey", "HostCertificate"]) r[k] = Uint8Array.from(Object.values(r[k])); return r } catch { return null } },
  set: (id, r) => keep.set("pair:" + id, JSON.stringify({ HostID: r.HostID, SystemBUID: r.SystemBUID, HostPrivateKey: [...r.HostPrivateKey], HostCertificate: [...r.HostCertificate] })),
  del: id => keep.del("pair:" + id),
}
export const mobile = /Android|iPhone|iPad|Mobile/i.test(navigator.userAgent) || /Mac/.test(navigator.platform) && navigator.maxTouchPoints > 1
export const canRead = !!navigator.usb && !mobile

export async function api(path, body) {
  let r
  try { r = await fetch(path, body ? { method: "POST", headers: { "X-App": "1", "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}) } catch { throw new Error("offline") }
  if (r.ok) return path.startsWith("/api/export") ? r : r.json()
  let code = ""
  try { code = (await r.json()).error } catch {}
  code = code || (r.status === 429 ? "tooMany" : r.status > 499 ? "offline" : "other")
  if (path !== "/api/login" && (code === "login" || code === "fresh")) web.onGate(code)
  throw new Error(RENAME[code] || code)
}

const box = () => ({ ver: "", rows: [] })
let me = null, own = box(), other = box(), task = "", last = {}, lastGone = 0
const cards = new Map()  // 插着的手机
const phoneKey = d => d.serialNumber || d
const clean = v => String(v).normalize("NFKC").replace(/[\[\]:*?/\\"\p{C}]/gu, " ").trim().replace(/^[=+\-@' ]+/, "").slice(0, 31).replace(/[' ]+$/, "")

async function pull(b, user) {
  const d = await api("/api/state?" + new URLSearchParams({ user, v: b.ver }))
  if (!d.same) { b.ver = d.v; b.rows = d.rows }
}

function show(c, state, text, more = {}) {
  if (!cards.has(c.key) || cards.get(c.key) !== c) return
  if (c.state !== state || c.text !== text) c.t = Date.now() / 1000
  Object.assign(c, { state, text, arg: "", ...more }); web.onChange()
}

async function save(c) {  // 读到的原始值交给服务器翻译、查重、存
  for (; cards.get(c.key) === c && me;) {
    const want = task
    try {
      const r = await api("/api/scan", { ...c.raw, task: want, tz: new Date().getTimezoneOffset() })
      if (want !== task) continue
      if (r.task && r.result === "done") setTask(r.task)
      const dup = r.result === "dup" || r.result === "fixed"
      await pull(own, "").catch(() => {})
      show(c, r.result.startsWith("look") ? "look" : dup ? "dup" : "done", r.result, { arg: r.task || "", id: r.id, row: { ...r.row, 任务: r.task, 原颜色: r.was || "" } })
      if (r.result !== "look" && r.result !== "lookDup") last = { ...c }
      return
    } catch (e) {
      if (e.message === "skip") return show(c, "skip", "skip")
      if (e.message !== "offline" && e.message !== "tooMany") return show(c, "error", e.message === "unread" ? "error" : e.message)
      show(c, "error", "netRetry"); await sleep(3000)
    }
  }
}

async function run(dev) {
  if (!me || !canRead || dev.vendorId !== APPLE) return
  const key = phoneKey(dev), old = cards.get(key)
  if (old && old.left && (old.row || !old.over || ours(old))) { old.left = 0; old.dev = dev; return web.onChange() }  // 只是断了一下又连上，接着原来的
  if (old && !old.left && !old.over) old.dev = dev  // “连上”有时比“断开”先到，先换成新的
  if (old && !old.left && !(old.over && (old.state === "error" || old.state === "denied"))) return
  old?.stop.abort()
  const c = { key, dev, stop: new AbortController(), row: null, t: 0 }
  cards.set(key, c); show(c, "reading", "reading")
  try { await read(c) } finally { c.over = true }
}

async function read(c) {
  const key = c.key
  const status = s => s === "trust" ? show(c, "trust", "trust") : s === "unlock" ? show(c, "trust", "unlock") : c.state === "error" ? 0 : show(c, "reading", "reading")
  for (let miss = 0; cards.get(key) === c && me;) {
    if (c.left) { await sleep(100); continue }  // 等它连回来；真拔了 gone 会清掉
    try { c.raw = await turn(c, () => readPhone(c.dev, { store: pairs, status, stop: c.stop.signal })); return await save(c) } catch (e) {
      const code = e.code
      if (cards.get(key) !== c || code === "stopped") return
      if (code === "denied") return show(c, "denied", "denied")
      if (code === "locked") show(c, "trust", "unlock")
      else if (++miss > 2) show(c, "error", code === "busy" ? "usbBusy" : "error")
      if (miss > 5) return  // 不再自己抢，免得手机一直断断续续；重插或再点一次会重来
      await sleep(1500)
    }
  }
}

// 读完把手机还给系统时，它会断开一两秒再连上，这不是用户拔的。时间记在浏览器里，别的识机网页也看得到；同一台一次只让一个网页读
const stamp = c => keep.set("used:" + c.key, Date.now())
const ours = c => c.using || Date.now() - keep.get("used:" + c.key) < 5000
const turn = (c, read) => navigator.locks.request("usb:" + c.key, async () => {
  c.using = true; stamp(c)
  try { return await read() } finally { c.using = false; stamp(c) }
})

function gone(dev) {
  const key = phoneKey(dev), c = cards.get(key)
  if (!c || c.dev !== dev) return  // 说的是换掉的那个
  const at = c.left = Date.now()
  setTimeout(() => { if (c.left === at && cards.get(key) === c) { c.stop.abort(); cards.delete(key); web.onChange() } }, ours(c) ? 5000 : 1500)
}

const setTask = v => { task = v; keep.set("task:" + me.id, v) }
const names = rows => { const n = {}; rows.forEach(r => { const d = r["录入时间"] || ""; if (!(n[r["任务"]] >= d)) n[r["任务"]] = d }); return Object.keys(n).sort((a, b) => n[a] < n[b] ? 1 : -1) }

export const web = {
  who: "", onChange() {}, onGate() {},
  get me() { return me },
  async hello() { me = await api("/api/me"); task = keep.get("task:" + me.id) || ""; return me },
  bye() { me = null; own = box(); other = box(); last = {}; web.who = ""; cards.forEach(c => c.stop.abort()); cards.clear() },
  async watch() {
    if (!canRead) return
    if (!web.on) { web.on = true; navigator.usb.addEventListener("connect", e => run(e.device)); navigator.usb.addEventListener("disconnect", e => gone(e.device)) }
    try { (await navigator.usb.getDevices()).forEach(run) } catch {}
  },
  look(who) { web.who = who; other = box() },
  async pull() { const b = other; await Promise.all([pull(own, ""), web.who && pull(b, web.who)]) },
  state() {
    const tasks = names(own.rows), d = new Date(), day = [d.getMonth() + 1, d.getDate()].map(n => String(n).padStart(2, "0")).join("-")
    let i = 1, suggest
    do suggest = lang === "en" ? `${day} Batch ${i}` : `${day} 第${i}批`; while (tasks.includes(suggest) && ++i)
    const rows = web.who ? other.rows : own.rows
    return { phones: [...cards.values()].sort((a, b) => b.t - a.t), last, rows, own: own.rows, task, tasks, viewTasks: names(rows), suggest, files: {}, guided: !!keep.get("guided"), problem: "" }
  },
  async pick() {
    let dev
    try { dev = await navigator.usb.requestDevice({ filters: [{ vendorId: APPLE }] }) } catch { return "" }  // 关掉小窗不算错
    run(dev); return ""
  },
  async act(path, d) {
    if (path === "/begin") {
      const name = d.create ? clean(d.name) : d.name, tasks = names(own.rows)
      if (!name) return "needName"
      if (d.create && tasks.some(n => n.toLowerCase() === name.toLowerCase())) return "sameName"
      if (!d.create && !tasks.includes(name)) return "noTask"
      setTask(name); last = {}
      cards.forEach(c => { if (c.state === "look" && !c.left) { show(c, "reading", "reading"); save(c) } })
    } else if (path === "/finish") setTask("")
    else if (path === "/guided") keep.set("guided", "1")
    else if (path === "/delete") {
      await api("/api/delete", { id: d.id }); lastGone = d.id
      cards.forEach(c => { if (c.id === d.id) show(c, "removed", "removed") })
      if (last.id === d.id) last = {}
      await pull(own, "")
    } else if (path === "/undo") {
      await api("/api/undo", { id: lastGone })
      cards.forEach(c => { if (c.id === lastGone) show(c, "done", "restored") })
      await pull(own, "")
    }
    return ""
  },
}
