import { COLS, T, lang, setLang, t, col, word } from "./words.js"
import LOOK from "./phones.js"

const APP = document.documentElement.hasAttribute("data-app")  // 软件里打开时，软件会加上这个记号
const { web, api, canRead, mobile } = APP ? { canRead: true } : await import("./web.js")
const $ = id => document.getElementById(id)
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e }
const button = (cls, text, onclick) => Object.assign(el("button", cls, text), { type: "button", onclick })
const memo = { get: k => { try { return localStorage.getItem(k) } catch { return null } }, set: (k, v) => { try { localStorage.setItem(k, v) } catch {} } }
const list = a => a.filter(Boolean).join(lang === "en" ? ", " : "，")
const spec = r => [r["容量"], r["颜色"], r["国家版本"]].filter(Boolean).map(word)
const say = code => t(T[code] ? code : "other")

let now = { phones: [], last: {}, rows: [], own: [], task: "", tasks: [], viewTasks: [], files: {} }
let all = [], rows = [], model = "", view = "", current = "", suggest = "", most = 300, WIN = false, screen = "", people = []
let rowsKey = "", heroKey = "", fade, queue = [], seen = new Set()

// ---------- 颜色和样子 ----------
function looks(r) {
  const name = (r["型号"] || "").replace(/^iPhone ?/, ""), [shape, colors] = LOOK.looks[name] || LOOK.looks[name.replace(/ (Max|Plus|mini)$/, "")] || ["one", {}]
  return shape + "-" + (colors[(r["颜色"] || "").split(" ")[0]] || LOOK.plain)
}
let dressed = ""
function dress(look, empty, wait, trusting) {
  const s = LOOK.stage[look.split("-")[1]] || LOOK.stage[LOOK.plain], root = document.documentElement.style, box = $("phone")
  ;["a", "m", "z", "ink", "dim", "on"].forEach((k, i) => root.setProperty("--" + k, "#" + s[i]))
  const key = look + (empty ? "" : current)
  if ($("shot").getAttribute("src") !== `/p/${look}.webp`) $("shot").src = `/p/${look}.webp`
  if (!empty && key !== dressed) { box.classList.remove("in"); box.offsetWidth; box.classList.add("in") }
  dressed = key
  box.classList.toggle("empty", empty); box.classList.toggle("wait", empty && wait); box.classList.toggle("trusting", trusting)
  if (empty) box.classList.remove("in")
}
const mini = r => Object.assign(el("img", "mini"), { src: `/p/s-${looks(r)}.webp`, alt: "", loading: "lazy" })

// ---------- 上半屏：当前这台 ----------
function title(text, name) { $("model").textContent = name ? text.replace(" ", "\n") : text; $("model").className = name ? "" : "cn" }
function hero(s) {
  const p = s.phones[0], show = p || (s.task && s.last.row ? s.last : null), r = show && show.row, own = s.own
  const key = JSON.stringify([s.phones.map(p => [p.state, p.text, p.arg, p.row, p.t]), s.last.row, s.task, own.length, lang]); if (key === heroKey) return; heroKey = key
  const only = !canRead, trust = !r && p && p.state === "trust", asking = trust && p.text === "trust", wait = !r && !!(p ? p.state === "reading" || trust : s.task)
  current = r ? r["序列号"] : ""
  $("say").className = "say" + (p && p.state === "done" ? " good" : "")
  $("sayText").textContent = only ? t("viewOnly") : p ? t(p.text === "unlock" ? "unlockSay" : T[p.text] ? p.text : "other", p.arg) : t(s.task ? "ready" : "idle")
  if (r) title(r["型号"] || "iPhone", true)
  else if (only) title(mobile ? t("countAll", own.length) : t("useChrome"))
  else title(t(p ? p.text === "unlock" ? "unlockTitle" : p.text === "usbBusy" ? "usbBusy" : { reading: "reading", trust: "tapTrust", denied: "notTrusted", skip: "notPhone" }[p.state] || "failed" : s.task ? APP ? "plug" : "webPlug" : "first"))
  $("spec").replaceChildren(...(r ? spec(r) : []).map(v => el("span", "", v)))
  $("hint").textContent = r ? "" : only ? t(mobile ? "mobileHint" : "useChromeHint") : asking ? t("autoHint") : trust ? "" : p ? p.text === "usbBusy" ? t("usbBusyHint") : "" : s.task ? APP && !WIN ? t("helpAllow") : "" : APP ? t("previewHint") : ""
  $("steps").replaceChildren(...(asking ? [1, 2, 3] : []).map(n => { const li = el("li"); li.append(el("i", "", n), t("step" + n)); return li }))
  if (asking && APP) $("hint").textContent += (lang === "en" ? " " : "。") + t(WIN ? "helpWin" : "helpMac")
  $("facts").replaceChildren(...(r ? ["IMEI1", "IMEI2", "序列号"] : []).filter(k => r[k]).map(k => { const d = el("div"); d.append(el("dt", "", col(k)), el("dd", "", r[k])); return d }))
  $("others").replaceChildren(...s.phones.slice(1).map(o => { const e = el("span"); if (o.row) e.append(mini(o.row)); e.append(list([o.row && o.row["型号"], t(T[o.text] ? o.text : "other", o.arg)])); return e }))
  $("start").hidden = only || !!s.task
  $("pickBox").hidden = APP || (only ? mobile : !s.task || wait && !!p)
  $("pick").textContent = t(only ? "copyLink" : r ? "pickNext" : "pick")
  $("pickHint").replaceChildren(...(only ? [Object.assign(el("a", "", t("getChrome")), { href: lang === "zh" ? "https://www.google.cn/chrome/" : "https://www.google.com/chrome/", target: "_blank", rel: "noopener" })] : r ? [] : [t("pickHint")]))
  const newest = r || own.reduce((a, b) => (a["录入时间"] || "") > (b["录入时间"] || "") ? a : b, own[0] || {})
  const look = newest["型号"] ? looks(newest) : memo.get("look") || "tri-e0bf92"
  if (r) memo.set("look", look)
  dress(look, !r && !(only && own.length), wait, !!asking)
}

// ---------- 弹窗，一个一个来 ----------
function ask(box) { queue.push(box); nextBox() }
function nextBox() {
  if ($("box").open || !queue.length) return
  const b = queue.shift()
  $("boxTag").className = "tag" + (b.danger ? " bad" : ""); $("boxTag").textContent = b.tag || ""
  $("boxTitle").textContent = b.title; $("boxSub").textContent = b.sub || ""; $("boxWrong").textContent = ""
  $("boxInfo").replaceChildren(...(b.info || []).flatMap(([k, v]) => [el("dt", "", k), el("dd", "", v || "—")]))
  const inputs = (b.fields || []).map(f => Object.assign(el("input"), { type: f.type || "text", autocomplete: f.auto || "off", maxLength: 128, required: true, autocapitalize: "none" }))
  $("boxFields").replaceChildren(...(b.fields || []).map((f, i) => { const l = el("label"); l.append(el("span", "", f.label), inputs[i]); return l }))
  $("boxNo").textContent = b.no || ""; $("boxNo").hidden = !b.no; $("boxYes").textContent = b.yes
  $("boxYes").className = "dark" + (b.danger ? " danger" : ""); $("boxYes").disabled = false
  $("boxNo").onclick = () => { $("box").close(); b.onNo && b.onNo() }
  $("box").oncancel = () => b.onCancel && b.onCancel()
  $("boxForm").onsubmit = async e => {
    e.preventDefault()
    if (!b.fields) { if (b.stay) return b.onYes(); $("box").close(); return b.onYes && b.onYes() }
    $("boxYes").disabled = true
    const error = await b.onYes(...inputs.map(i => i.value))
    $("boxYes").disabled = false
    if (error) { $("boxWrong").textContent = say(error); return (inputs.find(i => i.type === "password") || inputs[0]).select() }
    $("box").close()
  }
  $("box").showModal();
  (inputs[0] || (b.danger || b.rest ? $("boxNo") : $("boxYes"))).focus()
}
$("box").onclose = nextBox
function toast(text, undo) {
  $("toastText").textContent = text; $("undo").hidden = !undo; $("toast").hidden = false
  clearTimeout(fade); fade = setTimeout(() => $("toast").hidden = true, 8000)
}
async function copy(text) { try { await navigator.clipboard.writeText(text); toast(t("copied")) } catch { toast(t("copyNo")) } }

// ---------- 做事：软件交给本机程序，网页交给 web.js ----------
async function local(path, body = {}) {
  try { return (await (await fetch(path, { method: "POST", headers: { "X-App": "1" }, body: JSON.stringify(body) })).json()).error } catch { return "stopped" }
}
const act = async (path, body = {}) => { if (APP) return local(path, body); try { return await web.act(path, body) } catch (e) { return e.message } }
async function post(path, body, undo) {  // 成功返回 true；失败把原因显示出来
  const error = await act(path, body)
  if (error) toast(say(error), undo)
  await refresh()
  return !error
}
const begin = async (name, create) => { if (await post("/begin", { name, create })) { $("name").value = suggest = ""; $("q").value = ""; if (web && web.who) scope("") ; await refresh() } }

function dups(phones) {
  phones.filter(p => p.state === "dup" && !seen.has(p.row["序列号"] + p.t)).forEach(({ row: r, t: at }) => {
    seen.add(r["序列号"] + at)
    ask({ tag: t(r["原颜色"] ? "fixedTitle" : "dupTitle"), title: r["型号"], sub: list(spec(r)),
      info: [...(r["原颜色"] ? [[t("was"), word(r["原颜色"])], [t("right"), word(r["颜色"])]] : []), [t("inWhich"), r["任务"]], [t("firstTime"), word(r["录入时间"])], ["IMEI1", r["IMEI1"]], [col("序列号"), r["序列号"]]],
      no: t("seeRow"), yes: t("gotIt"),
      onNo: () => { if (web && web.who) scope(""); view = model = ""; $("q").value = r["序列号"] || r["IMEI1"]; tasks(); pick(); $("q").scrollIntoView({ block: "center" }) } })
  })
}
function remove(r) {
  ask({ tag: t("delTitle"), title: r["型号"], sub: list(spec(r)), danger: true,
    info: [[t("taskWord"), r["任务"]], ["IMEI1", r["IMEI1"]], [col("序列号"), r["序列号"]]], no: t("cancel"), yes: t("del"),
    onYes: async () => { if (await post("/delete", { id: r.id, task: r["任务"], 序列号: r["序列号"], IMEI1: r["IMEI1"] })) toast(t("deleted", r["型号"]), true) } })
}

// ---------- 下半屏：清单 ----------
const size = (name, from = all) => from.filter(r => r["任务"] === name).length
function options(box, items, value) {
  const key = JSON.stringify(items)
  if (box.dataset.key !== key) { box.dataset.key = key; box.replaceChildren(...items.map(([v, text]) => Object.assign(el("option", "", text), { value: v }))) }
  box.value = value
}
function tasks() {
  const s = now, names = s.task && !(web && web.who) && !s.viewTasks.includes(s.task) ? [s.task, ...s.viewTasks] : s.viewTasks
  if (!names.includes(view)) view = ""
  $("job").hidden = $("finish").hidden = !s.task || screen !== "main"
  $("taskName").textContent = s.task || ""; $("taskCount").textContent = t("inTask", size(s.task, s.own))
  $("resume").hidden = !s.tasks.length; $("resume").textContent = s.tasks.length ? t("resumeLast", size(s.tasks[0], s.own), s.tasks[0]) : ""
  if ($("name").value === suggest) $("name").value = suggest = s.suggest  // 你改过名字就不再覆盖
  options($("view"), [["", t("allTasks", all.length)], ...names.map(n => [n, n])], view)
  const f = APP && (s.files[view] || s.book)
  $("open").hidden = $("path").hidden = !f; if (f && $("path").textContent !== f) $("path").textContent = f
  $("export").textContent = t(APP ? WIN ? "showWin" : "show" : "export"); $("export").hidden = APP ? !f : !(view ? size(view) : all.length)
  $("again").hidden = !canRead || !view || view === s.task || !s.tasks.includes(view) || !!(web && web.who)
}
function pick() { rows = view ? all.filter(r => r["任务"] === view) : all; most = 300; chips(); table() }
function chips() {
  const n = {}
  rows.forEach(r => n[r["型号"]] = (n[r["型号"]] || 0) + 1)
  if (!n[model]) model = ""
  $("chips").hidden = !rows.length
  $("chips").replaceChildren(...[["", rows.length], ...Object.entries(n)].map(([m, c]) => {
    const b = button("", m || t("allModels"), () => { model = m; most = 300; chips(); table() }); b.append(el("b", "", t("units", c))); b.setAttribute("aria-pressed", m === model); return b }))
}
function table() {
  const words = $("q").value.toLowerCase().split(/\s+/).filter(Boolean), keys = Object.keys(COLS), mine = APP || !web.who, many = web && web.who === "all"
  const hit = rows.filter(r => (!model || r["型号"] === model) && words.every(w => r._text.includes(w)))
  $("head").replaceChildren(el("th"), ...keys.map(k => Object.assign(el("th", "", col(k)), { scope: "col" })), many ? el("th", "", t("userCol")) : "", el("th"))
  $("body").replaceChildren(...hit.slice(0, most).flatMap((r, i) => {
    const tr = el("tr", r["序列号"] && r["序列号"] === current ? "now" : ""), pic = el("td", "pic"); pic.append(mini(r)); tr.append(pic)
    keys.forEach(k => { const v = r[k] || "", td = el("td", k === "型号" ? "name" : v ? "" : "blank", /IMEI|序列号/.test(k) ? v : word(v)); if (/IMEI|序列号/.test(k)) td.dataset.k = col(k); tr.append(td) })
    if (many) tr.append(el("td", "who", r["用户"]))
    const end = el("td", "act"); tr.append(end)
    if (mine) { const b = button("del", t("del"), () => remove(r)); b.setAttribute("aria-label", t("delAria", r["型号"], r["序列号"] || r["IMEI1"])); end.append(b) }
    if (!i || hit[i - 1]["型号"] === r["型号"]) return [tr]
    const gap = el("tr", "gap"), td = el("td"); td.colSpan = keys.length + 3; gap.append(td); return [gap, tr] }))
  document.querySelector(".wrap").hidden = !hit.length; $("more").hidden = hit.length <= most
  $("none").hidden = hit.length > 0
  $("none").textContent = t(rows.length ? "noMatch" : !canRead || !mine ? "noMatch" : now.task ? "emptyTaskList" : "emptyAll")
  const d = new Date(), day = [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(n => String(n).padStart(2, "0")).join("-"), fresh = rows.filter(r => (r["录入时间"] || "").startsWith(day)).length
  $("count").textContent = hit.length < rows.length ? t("countHit", hit.length) : view ? view === now.task ? t("countTask", rows.length) : t("countView", rows.length, view) : t("countAll", rows.length)
  $("today").textContent = fresh && (view !== now.task || !view) ? t("today", fresh) : ""
}

function load(s) {
  if (s.task && s.task !== now.task) { view = s.task; model = "" }  // 开始录哪个就看哪个
  now = s
  const key = JSON.stringify([s.rows.map(r => [r.id, r["序列号"], r["颜色"], r["任务"], r["IMEI1"]]), s.task, view, current, lang, web && web.who]), changed = key !== rowsKey
  if (changed) { rowsKey = key; all = s.rows.map(r => ({ ...r, _text: [...Object.keys(COLS), "任务", "用户"].map(k => r[k] || "").join(" ").toLowerCase() })) }
  tasks()
  if (changed) pick()
}
function draw(s) {
  WIN = APP ? s.win : /Win/.test(navigator.platform)
  s.own = s.own || s.rows; s.viewTasks = s.viewTasks || s.tasks
  if (s.lang && s.lang !== lang && !switching) speak(s.lang)
  hero(s); load(s); dups(s.phones); account()
  if (!s.guided && !toured && canRead) { toured = true; guide(0) }
}
function trouble(msg) {
  const text = msg ? say(msg) : ""
  if ($("alertText").textContent !== text) $("alertText").textContent = text
  $("alert").hidden = !msg; $("driver").hidden = msg !== "driver"
}
async function refresh() {
  if (APP) {
    let s
    try { s = await (await fetch("/state" + (lang === "en" ? "?lang=en" : ""))).json() } catch { return trouble("stopped") }
    draw(s); return trouble(s.problem)
  }
  if (screen !== "main") return
  let msg = ""
  try { await web.pull() } catch (e) { msg = e.message; if (msg === "login" || msg === "fresh") return }
  if (screen === "main") { draw(web.state()); trouble(msg) }
}

// ---------- 登录、改密码 ----------
let held = ""  // 刚输过的初始密码，改密码时不用再输一遍
function go(to) {
  screen = to
  const gate = to === "login" || to === "password"
  document.body.classList.toggle("gating", gate)
  $("gate").hidden = !gate; $("read").hidden = gate; $("list").hidden = to !== "main"; $("people").hidden = to !== "people"; $("stage").hidden = to === "people"
  $("account").hidden = to === "login"; $("menu").hidden = true; $("alert").hidden = true
  if (gate) {
    $("job").hidden = $("finish").hidden = true
    $("gateTitle").textContent = t(to === "login" ? "signInTitle" : "setPass"); $("gateTitle").className = "cn"
    $("gateSub").textContent = to === "login" ? "" : t("setPassSub")
    $("fUser").hidden = to !== "login"; $("fAgain").hidden = to === "login"
    $("passLabel").textContent = t(to === "login" ? "passWord" : "passNew"); $("pass").autocomplete = to === "login" ? "current-password" : "new-password"
    $("gateGo").textContent = t(to === "login" ? "signIn" : "setPassGo")
    dress(memo.get("look") || "tri-e0bf92", false, false, false)
  }
  if (to === "main") heroKey = rowsKey = ""
  account()
}
async function enter() {
  const me = await web.hello()
  if (me.fresh) { if (!held) { await api("/api/logout", {}).catch(() => {}); return go("login") } go("password"); return $("pass").focus() }
  held = ""; go("main"); await refresh(); web.watch(); fillWho()
}
$("gate").onsubmit = async e => {
  e.preventDefault()
  const pw = $("pass").value; let error = ""
  $("gateWrong").textContent = ""; $("gateGo").disabled = true
  try {
    if (screen === "login") { await api("/api/login", { name: $("user").value, password: pw }); held = pw }
    else if (pw !== $("pass2").value) throw new Error("notSame")
    else await api("/api/password", { old: held, new: pw })
    $("pass").value = $("pass2").value = ""
    await enter()
  } catch (e) { error = e.message }
  $("gateGo").disabled = false
  if (error) { $("gateWrong").textContent = say(error); $("pass").select() }
}
function changePass() {
  ask({ title: t("changePass"), fields: [{ label: t("passNow"), type: "password", auto: "current-password" }, { label: t("passNew"), type: "password", auto: "new-password" }, { label: t("passAgain"), type: "password", auto: "new-password" }], no: t("cancel"), yes: t("changePass"),
    onYes: async (old, pw, again) => {
      if (pw !== again) return "notSame"
      try { await api("/api/password", { old, new: pw }) } catch (e) { return e.message === "wrong" ? "wrongOld" : e.message }
      toast(t("passChanged")) } })
}
async function signOut() { await api("/api/logout", {}).catch(() => {}); web.bye(); go("login") }

// ---------- 右上角菜单 ----------
function account() {
  const s = now.sync || {}, me = web && web.me
  $("menuBtn").textContent = (APP ? s.user : me && me.name) || t("menu")
  $("lang").textContent = t("otherLang"); $("lang").lang = lang === "en" ? "zh-CN" : "en"
  const items = screen === "password" ? [button("", t("signOut"), signOut)] : [
    ...(APP ? s.user ? [el("p", "", s.state === "login" ? t("syncOff") : s.state === "full" ? t("full") : s.waiting ? t("syncWait", s.waiting) : t("syncOk"))] : [] : []),
    ...(APP ? now.server ? s.user && s.state !== "login" ? [] : [button("", t("syncIn"), signIn)] : [] : []),
    ...(me && me.admin ? [button("", t("people"), openPeople)] : []),
    ...(me ? [button("", t("changePass"), changePass)] : []),
    ...(canRead && screen === "main" ? [button("", t("guide"), () => guide(0))] : []),
    ...(me ? [button("", t("signOut"), signOut)] : APP && s.user ? [button("", t("signOut"), () => post("/logout"))] : []),
    ...(APP && now.version ? [el("p", "", t("version", now.version))] : [])]
  const key = items.map(i => i.textContent).join("|")
  if ($("menu").dataset.key !== key) { $("menu").dataset.key = key; $("menu").replaceChildren(...items) }
}
const menu = on => { $("menu").hidden = !on; $("menuBtn").setAttribute("aria-expanded", on) }
$("menuBtn").onclick = e => { e.stopPropagation(); menu($("menu").hidden) }
document.addEventListener("click", () => menu(false))

// ---------- 软件里的可选登录 ----------
function signIn() {
  ask({ title: t("syncIn"), sub: t("syncSub"), fields: [{ label: t("userName"), auto: "username" }, { label: t("passWord"), type: "password", auto: "current-password" }], no: t("cancel"), yes: t("signIn"),
    onYes: async (name, password) => {
      const error = await local("/login", { name, password }); await refresh()
      if (error) return error
      const n = now.sync.old
      if (n) ask({ title: t("syncOldTitle", n), sub: t("syncOldSub"), rest: true, no: t("syncOldNo"), yes: t("syncOldYes"), onYes: () => post("/upload") }) } })
}

// ---------- 管理用户 ----------
async function loadPeople() {
  try { people = (await api("/api/users")).users } catch (e) { return toast(say(e.message)) }
  $("folk").replaceChildren(...people.map(u => {
    const d = el("div", u.off ? "off" : ""), acts = el("div", "acts"), seen = u.seen ? new Date(u.seen * 1000).toLocaleString(lang === "en" ? "en" : "zh-CN", { dateStyle: "medium", timeStyle: "short" }) : ""
    acts.append(button("link", t("seeStock"), () => { scope(u.id === web.me.id ? "" : String(u.id)); go("main"); refresh() }))
    if (u.id !== web.me.id) acts.append(button("link", t("resetPass"), () => ask({ title: t("resetTitle", u.name), sub: t("resetSub"), danger: true, no: t("cancel"), yes: t("resetPass"), onYes: () => manage("reset", { id: u.id }, "userReset") })),
      button("link", t(u.off ? "enable" : "disable"), () => u.off ? manage("off", { id: u.id, off: false }) : ask({ title: t("disableTitle", u.name), sub: t("disableSub"), danger: true, no: t("cancel"), yes: t("disable"), onYes: () => manage("off", { id: u.id, off: true }) })))
    d.append(el("b", "", u.name), el("span", "", t("units", u.count)), el("span", "soft", u.off ? t("disabled") : u.admin ? t("adminTag") : seen ? t("seenAt", seen) : t("notYet")), acts); return d }))
}
async function manage(what, body, done) {
  let r
  try { r = await api("/api/users/" + what, body) } catch (e) { toast(say(e.message)); return false }
  if (done) {
    const info = [[t("webAddr"), location.origin], [t("userName"), r.name], [t("firstPass"), r.password]]
    ask({ tag: t(done), title: r.name, sub: t("handOver"), info, no: t("fine"), yes: t("copyAll"), stay: true, onYes: () => copy(info.map(i => i.join(lang === "en" ? ": " : "：")).join("\n")) })
  }
  await loadPeople(); return true
}
async function openPeople() { go("people"); scrollTo(0, 0); await loadPeople() }
function scope(who) { web.look(who); view = model = ""; rowsKey = "" }
async function fillWho() {
  if (!web || !web.me || !web.me.admin) return $("who").hidden = true
  if (!people.length) try { people = (await api("/api/users")).users } catch { return }
  $("who").hidden = people.length < 2
  options($("who"), [["", t("mine")], ["all", t("everyone")], ...people.filter(u => u.id !== web.me.id).map(u => [String(u.id), u.name])], web.who)
}

// ---------- 引导：气泡指着界面上的真东西 ----------
const TOUR = [["g1", "start", "job"], ["g2", "pickBox", "model"], ["g3", "q"], ["g4", "open", "export", "view"]]
let at = -1, switching = false, toured = false
function guide(n) {
  at = n
  const on = n >= 0 && n < TOUR.length
  for (const id of ["guide", "ring", "shade"]) $(id).hidden = !on
  if (!on) return
  menu(false)
  const [key, ...ids] = TOUR[n], box = $(ids.find(i => $(i).offsetParent) || "view"), alt = key + (APP ? WIN ? "textWin" : "text" : "textWeb")
  $("gNum").textContent = `${n + 1} / ${TOUR.length}`
  $("gTitle").textContent = t(key); $("gText").textContent = t(T[alt] ? alt : key + "text")
  $("gBack").hidden = !n; $("gSkip").hidden = n === TOUR.length - 1; $("gNext").textContent = t(n === TOUR.length - 1 ? "gEnd" : "gNext")
  box.scrollIntoView({ block: "center" })
  const r = box.getBoundingClientRect(), g = $("guide"), pad = 10, x = r.left + scrollX, y = r.top + scrollY
  Object.assign($("ring").style, { left: x - pad + "px", top: y - pad + "px", width: r.width + pad * 2 + "px", height: r.height + pad * 2 + "px" })
  const up = r.bottom + g.offsetHeight + 30 > innerHeight && r.top > g.offsetHeight + 30
  g.className = up ? "up" : ""
  const left = Math.max(16, Math.min(x, innerWidth - g.offsetWidth - 16))
  g.style.left = left + "px"; g.style.top = (up ? y - g.offsetHeight - 26 : y + r.height + 26) + "px"
  g.style.setProperty("--tip", Math.max(18, Math.min(x + Math.min(r.width, 120) / 2 - left - 8, g.offsetWidth - 36)) + "px")
  $("gNext").focus({ preventScroll: true })
}
const leave = () => { guide(-1); scrollTo(0, 0); post("/guided") }
$("gSkip").onclick = leave
$("gBack").onclick = () => guide(at - 1)
$("gNext").onclick = () => at < TOUR.length - 1 ? guide(at + 1) : leave()
onresize = () => guide(at)
onkeydown = e => { if (e.key === "Escape") { menu(false); if (at >= 0) leave() } }

// ---------- 语言 ----------
function speak(v) {
  setLang(v); document.title = t("brand")
  document.querySelectorAll("[data-t]").forEach(e => e.textContent = t(e.dataset.t))
  document.querySelectorAll("[data-ph]").forEach(e => e.placeholder = t(e.dataset.ph))
  document.querySelectorAll("[data-aria]").forEach(e => e.setAttribute("aria-label", t(e.dataset.aria)))
  setTimeout(() => { if (at >= 0) guide(at) })
  rowsKey = heroKey = ""; if (screen === "login" || screen === "password") go(screen); if (screen === "people") loadPeople(); account(); fillWho()
}
$("lang").onclick = async () => {
  switching = true; speak(lang === "en" ? "zh" : "en"); memo.set("lang", lang)
  if (APP) await post("/lang", { lang }); else await refresh()
  switching = false
}

$("driver").onclick = async () => { if (await post("/driver")) toast(t("driverGo")) }
$("q").oninput = () => { most = 300; table() }
$("more").onclick = () => { most += 500; table() }
$("view").onchange = () => { view = $("view").value; model = ""; tasks(); pick() }
$("who").onchange = () => { scope($("who").value); refresh() }
$("start").onsubmit = e => { e.preventDefault(); begin($("name").value, true) }
$("name").onfocus = () => $("name").select()  // 点一下就全选，直接打字就能换
$("resume").onclick = () => begin(now.tasks[0], false)
$("again").onclick = () => begin(view, false)
$("undo").onclick = async () => { if (await post("/undo", {}, true)) toast(t("restored")) }
$("pick").onclick = () => canRead ? web.pick() : copy(location.origin)
$("back").onclick = () => { people = []; go("main"); refresh(); fillWho() }
$("add").onsubmit = async e => { e.preventDefault(); if (await manage("new", { name: $("newName").value }, "userMade")) $("newName").value = "" }
async function download(task) {
  try {
    const r = await api("/api/export?" + new URLSearchParams({ ...(task && { task }), user: web.who })), name = decodeURIComponent((/filename\*=UTF-8''([^;]+)/.exec(r.headers.get("Content-Disposition")) || [, "iPhone.xlsx"])[1])
    const url = URL.createObjectURL(await r.blob()); Object.assign(el("a"), { href: url, download: name }).click(); setTimeout(() => URL.revokeObjectURL(url), 60000)
  } catch (e) { toast(say(e.message)) }
}
const picked = () => ({ task: now.files[view] ? view : "" })  // 选了哪个任务，就看哪个任务的表格
$("open").onclick = () => post("/open", picked())
$("export").onclick = () => APP ? post("/show", picked()) : download(view)
$("finish").onclick = async () => {
  const name = now.task
  if (!await post("/finish")) return
  const n = {}, done = now.own.filter(r => r["任务"] === name)
  done.forEach(r => n[r["型号"]] = (n[r["型号"]] || 0) + 1)
  ask({ tag: t("finished"), title: t("finishedTitle", done.length, name), sub: t(done.length ? APP ? "finishedSub" : "finishedSubWeb" : "finishedNone"),
    info: Object.entries(n).map(([m, c]) => [m, t("units", c)]), no: done.length ? t(APP ? "seeFile" : "export") : "", yes: t("fine"), onNo: () => APP ? post("/show", { task: name }) : download(name) })
}

// ---------- 开始 ----------
if (memo.get("lang") && !APP) speak(memo.get("lang")); else speak(lang)
if (APP) go("main")
else {
  web.onChange = () => { if (screen === "main") draw(web.state()) }
  web.onGate = code => { if (screen !== "login" && screen !== "password") { const was = web.me; web.bye(); held = ""; go("login"); if (was) $("gateWrong").textContent = t(code === "login" ? "login" : "fresh") } }
  try { await enter() } catch (e) { go("login"); if (e.message === "offline") $("gateWrong").textContent = t("offline") }
}
const tick = async () => { if (!document.hidden || APP) await refresh(); setTimeout(tick, APP ? 1000 : 3000) }
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh() })
tick()
