// 浏览器直接读 iPhone：USB 数据口 → usbmux → lockdown（信任、加密、取值）。只用浏览器自带的加密，不依赖别的库。
const S = crypto.subtle, enc = new TextEncoder(), dec = new TextDecoder()
const cat = (...a) => { const r = new Uint8Array(a.reduce((n, x) => n + x.length, 0)); let p = 0; for (const x of a) { r.set(x, p); p += x.length } return r }
const num = (v, n) => { const r = new Uint8Array(n); for (let i = n - 1; i >= 0; i--) { r[i] = v & 255; v = Math.floor(v / 256) } return r }
const int = (b, p, n) => { let v = 0; for (let i = 0; i < n; i++) v = v * 256 + b[p + i]; return v }
const b64 = b => { let s = ""; for (const x of b) s += String.fromCharCode(x); return btoa(s) }
const unb64 = s => Uint8Array.from(atob(s.replace(/\s/g, "")), c => c.charCodeAt(0))
const random = n => crypto.getRandomValues(new Uint8Array(n))
const sleep = ms => new Promise(r => setTimeout(r, ms))
const limit = (p, ms, what) => { let t; return Promise.race([p, new Promise((_, no) => t = setTimeout(() => no(new Fail("timeout", what)), ms))]).finally(() => clearTimeout(t)) }

/** code：busy 数据口被占 / nousb 没有数据口 / timeout / gone 断开 / locked 要解锁 / denied 点了不信任 / untrusted 授权失效 / tls / phone 手机报错 */
export class Fail extends Error { constructor(code, detail = "") { super(code + (detail ? ": " + detail : "")); this.code = code } }

// 字节流：收到的先攒着，要多少取多少
class Pipe {
  buf = new Uint8Array(0); wait = null; bad = null
  push(b) { this.buf = cat(this.buf, b); this.wake() }
  end(e) { this.bad ??= e; this.wake() }
  wake() { this.wait?.(); this.wait = null }
  async take(n) {
    while (this.buf.length < n) { if (this.bad) throw this.bad; await limit(new Promise(r => this.wait = r), 10000, "read") }
    const r = this.buf.slice(0, n); this.buf = this.buf.slice(n); return r
  }
}

// ---------- USB 数据口（usbmux） ----------
const SYN = 2, RST = 4, ACK = 16, MAGIC = 0xfeedface
export class Mux {
  constructor(dev) { this.dev = dev; this.raw = new Pipe(); this.chans = new Map(); this.port = 1024 + Math.floor(Math.random() * 30000); this.tx = 0; this.rx = 0xffff; this.line = Promise.resolve() }
  static find(c) {
    for (const i of c.interfaces) for (const a of i.alternates)
      if (a.interfaceClass === 255 && a.interfaceSubclass === 254 && a.interfaceProtocol === 2) return { n: i.interfaceNumber, a }
  }
  async open() {
    const d = this.dev
    try { await limit(d.open(), 5000, "open") } catch (e) { throw new Fail("busy", e.message) }
    const list = d.configurations.filter(Mux.find)
    if (!list.length) throw new Fail("nousb")
    const cur = d.configuration?.configurationValue
    // Mac 上系统一直占着数据口。切换配置会让它松手，然后比谁先拿到；实测每次约四成能赢，所以输了马上再来，中间不等
    const now = list.find(c => c.configurationValue === cur), rest = list.filter(c => c !== now).sort((x, y) => x.interfaces.length - y.interfaces.length)
    const turns = rest.length > 1 ? rest : list, t = Date.now()
    let last
    for (let k = now ? -1 : 0, bad = 0; k < 24 && bad < 3 && Date.now() - t < 9000; k++) {
      const c = k < 0 ? now : turns[k % turns.length], m = Mux.find(c)
      try {
        if (k >= 0) try { await limit(d.selectConfiguration(c.configurationValue), 5000, "config"); bad = 0 } catch (e) { bad++; throw e }
        await limit(d.claimInterface(m.n), 5000, "claim")
        this.itf = m; break
      } catch (e) { last = e }
    }
    if (!this.itf) throw new Fail("busy", last?.message)
    const ends = this.itf.a.endpoints.filter(e => e.type === "bulk")
    this.out = ends.find(e => e.direction === "out"); this.in = ends.find(e => e.direction === "in")
    this.pump()
    await this.write(cat(num(0, 4), num(20, 4), num(2, 4), num(0, 8)))
    const head = await this.raw.take(8), body = await this.raw.take(int(head, 4, 4) - 8)
    if (int(head, 0, 4) !== 0 || int(body, 0, 4) !== 2) throw new Fail("phone", "usbmux version")
    this.serve()
    await this.packet(2, new Uint8Array([7]))
  }
  async pump() {
    try {
      while (!this.closed) {
        const r = await this.dev.transferIn(this.in.endpointNumber, 16384)
        if (r.status === "stall") await this.dev.clearHalt("in", this.in.endpointNumber)
        else if (r.data?.byteLength) this.raw.push(new Uint8Array(r.data.buffer, r.data.byteOffset, r.data.byteLength).slice())
      }
    } catch (e) { this.lost(e) }
  }
  lost(e) { const f = new Fail("gone", e?.message); this.closed = true; this.raw.end(f); for (const c of this.chans.values()) { c.no?.(f); c.pipe.end(f) } }
  write(b) { // 排队发，顺序不能乱
    return this.line = this.line.catch(() => {}).then(async () => {
      await limit(this.dev.transferOut(this.out.endpointNumber, b), 5000, "write")
      if (b.length % this.out.packetSize === 0) await limit(this.dev.transferOut(this.out.endpointNumber, new Uint8Array(0)), 5000, "write")
    })
  }
  packet(proto, body) {
    if (proto === 2) { this.tx = 0; this.rx = 0xffff }
    return this.write(cat(num(proto, 4), num(16 + body.length, 4), num(MAGIC, 4), num(this.tx++ & 0xffff, 2), num(this.rx, 2), body))
  }
  async serve() {
    try {
      for (;;) {
        while (this.raw.buf.length < 16) { if (this.raw.bad) return; await new Promise(r => this.raw.wait = r) }
        const h = await this.raw.take(16), len = int(h, 4, 4)
        if (int(h, 8, 4) !== 0xfaceface || len < 16 || len > 1 << 20) throw Error("bad frame")
        const b = await this.raw.take(len - 16)
        this.rx = int(h, 14, 2)
        if (int(h, 0, 4) === 6) this.chans.get(int(b, 2, 2))?.got(b)
      }
    } catch (e) { this.lost(e) }
  }
  async connect(port) {
    const c = new Channel(this, this.port++, port)
    this.chans.set(c.sport, c)
    const up = new Promise((ok, no) => { c.ok = ok; c.no = no })
    await c.send(SYN); await limit(up, 6000, "connect"); return c
  }
  async close() {
    this.closed = true
    for (const c of this.chans.values()) await c.close().catch(() => {})
    try { await limit(this.dev.releaseInterface(this.itf.n), 2000) } catch {}
    try { await limit(this.dev.reset(), 3000) } catch {} // 还给系统；Chrome 在 Mac 上会报错，但关掉后系统会自己接回
    try { await limit(this.dev.close(), 3000) } catch {}
  }
}

class Channel {
  constructor(mux, sport, dport) { Object.assign(this, { mux, sport, dport, seq: 0, ack: 0, pipe: new Pipe(), acked: 0, win: 0 }) }
  send(flags, data = new Uint8Array(0)) {
    const p = this.mux.packet(6, cat(num(this.sport, 2), num(this.dport, 2), num(this.seq, 4), num(this.ack, 4), new Uint8Array([0x50, flags]), num(512, 2), num(0, 4), data))
    this.seq = (this.seq + data.length) >>> 0; return p
  }
  got(b) {
    const flags = b[13], data = b.slice((b[12] >> 4) * 4)
    this.acked = int(b, 8, 4); this.win = int(b, 14, 2) * 256; this.free?.()
    if (flags & RST) { const e = new Fail("gone", "reset"); this.dead = true; this.no?.(e); this.pipe.end(e); return }
    if (flags & SYN) { this.seq = 1; this.ack = 1; this.send(ACK).catch(() => {}); return this.ok() }
    if (data.length) { this.ack = (this.ack + data.length) >>> 0; this.pipe.push(data); this.send(ACK).catch(() => {}) }
  }
  async write(b) {
    for (let p = 0; p < b.length; p += 8192) {
      const part = b.slice(p, p + 8192)
      while (this.win && ((this.seq - this.acked) >>> 0) + part.length > this.win) await limit(new Promise(r => this.free = r), 6000, "window")
      await this.send(ACK, part)
    }
  }
  read(n) { return this.pipe.take(n) }
  async close() { this.mux.chans.delete(this.sport); if (!this.dead) { this.dead = true; await this.send(RST) } }
}

// ---------- 加密（TLS 1.2，ECDHE-RSA-AES128-GCM-SHA256） ----------
const hmacKey = k => S.importKey("raw", k, { name: "HMAC", hash: "SHA-256" }, false, ["sign"])
const sha = async b => new Uint8Array(await S.digest("SHA-256", b))
async function prf(secret, label, seed, n) {
  const k = await hmacKey(secret), mac = async b => new Uint8Array(await S.sign("HMAC", k, b)), s = cat(enc.encode(label), seed)
  let a = s, r = new Uint8Array(0)
  while (r.length < n) { a = await mac(a); r = cat(r, await mac(cat(a, s))) }
  return r.slice(0, n)
}
const vec = (n, b) => cat(num(b.length, n), b), u8 = (...a) => new Uint8Array(a)

/** 手机的证书是自签的，走的是 USB 线，所以和桌面版一样不校验 */
export class Tls {
  constructor(ch) { this.ch = ch; this.log = new Uint8Array(0); this.hs = new Uint8Array(0); this.wseq = this.rseq = 0; this.plain = new Uint8Array(0) }
  async record(type, body) {
    if (this.wkey) {
      const seq = num(this.wseq++, 8), iv = cat(this.wiv, seq), aad = cat(seq, u8(type, 3, 3), num(body.length, 2))
      body = cat(seq, new Uint8Array(await S.encrypt({ name: "AES-GCM", iv, additionalData: aad }, this.wkey, body)))
    }
    await this.ch.write(cat(u8(type, 3, 3), num(body.length, 2), body))
  }
  async next() {
    const h = await this.ch.read(5); let b = await this.ch.read(int(h, 3, 2))
    if (this.rkey) {
      const aad = cat(num(this.rseq++, 8), h.slice(0, 3), num(b.length - 24, 2))
      try { b = new Uint8Array(await S.decrypt({ name: "AES-GCM", iv: cat(this.riv, b.slice(0, 8)), additionalData: aad }, this.rkey, b.slice(8))) } catch { throw new Fail("tls", "decrypt") }
    }
    if (h[0] === 21) throw new Fail(b[1] === 0 ? "gone" : "tls", "alert " + b[1])
    return { type: h[0], b }
  }
  async message(log = true) {
    while (this.hs.length < 4 || this.hs.length < 4 + int(this.hs, 1, 3)) {
      const r = await this.next(); if (r.type !== 22) throw new Fail("tls", "type " + r.type)
      this.hs = cat(this.hs, r.b)
    }
    const n = 4 + int(this.hs, 1, 3), m = this.hs.slice(0, n); this.hs = this.hs.slice(n)
    if (log) this.log = cat(this.log, m)
    return { type: m[0], b: m.slice(4) }
  }
  async say(type, body) { const m = cat(u8(type), vec(3, body)); this.log = cat(this.log, m); await this.record(22, m) }
  async start(cert, key) {
    const cr = random(32), ext = (t, b) => cat(num(t, 2), vec(2, b))
    await this.say(1, cat(u8(3, 3), cr, u8(0), vec(2, u8(0xc0, 0x2f)), u8(1, 0),
      vec(2, cat(ext(10, vec(2, u8(0, 23))), ext(11, vec(1, u8(0))), ext(13, vec(2, u8(4, 1))), ext(0xff01, u8(0))))))
    let sr, point, asked = false
    for (;;) {
      const { type, b } = await this.message()
      if (type === 2) { sr = b.slice(2, 34); const p = 35 + b[34]; if (int(b, p, 2) !== 0xc02f) throw new Fail("tls", "cipher") }
      else if (type === 12) { if (b[0] !== 3 || int(b, 1, 2) !== 23) throw new Fail("tls", "curve"); point = b.slice(4, 4 + b[3]) }
      else if (type === 13) asked = true
      else if (type === 14) break
    }
    if (!sr || !point) throw new Fail("tls", "handshake")
    const ec = { name: "ECDH", namedCurve: "P-256" }, me = await S.generateKey(ec, false, ["deriveBits"])
    const pre = new Uint8Array(await S.deriveBits({ name: "ECDH", public: await S.importKey("raw", point, ec, false, []) }, me.privateKey, 256))
    if (asked) await this.say(11, vec(3, vec(3, cert)))
    await this.say(16, vec(1, new Uint8Array(await S.exportKey("raw", me.publicKey))))
    if (asked) await this.say(15, cat(u8(4, 1), vec(2, new Uint8Array(await S.sign("RSASSA-PKCS1-v1_5", key, this.log)))))
    const master = await prf(pre, "master secret", cat(cr, sr), 48), kb = await prf(master, "key expansion", cat(sr, cr), 40)
    const aes = (b, use) => S.importKey("raw", b, "AES-GCM", false, [use])
    await this.record(20, u8(1))
    this.wkey = await aes(kb.slice(0, 16), "encrypt"); this.wiv = kb.slice(32, 36)
    await this.say(20, await prf(master, "client finished", await sha(this.log), 12))
    if ((await this.next()).type !== 20) throw new Fail("tls", "ccs")
    this.rkey = await aes(kb.slice(16, 32), "decrypt"); this.riv = kb.slice(36, 40)
    const want = await prf(master, "server finished", await sha(this.log), 12), fin = await this.message(false)
    if (fin.type !== 20 || fin.b.some((x, i) => x !== want[i])) throw new Fail("tls", "finished")
    this.log = null
  }
  write(b) { return this.record(23, b) }
  async read(n) {
    while (this.plain.length < n) { const r = await this.next(); if (r.type === 23) this.plain = cat(this.plain, r.b) }
    const r = this.plain.slice(0, n); this.plain = this.plain.slice(n); return r
  }
}

// ---------- 苹果的消息格式（XML plist） ----------
const esc = s => s.replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c])
const toXml = v => v === true ? "<true/>" : v === false ? "<false/>" : typeof v === "number" ? `<integer>${v}</integer>` : typeof v === "string" ? `<string>${esc(v)}</string>`
  : v instanceof Uint8Array ? `<data>${b64(v)}</data>` : `<dict>${Object.entries(v).map(([k, x]) => `<key>${esc(k)}</key>${toXml(x)}`).join("")}</dict>`
export const toPlist = v => `<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0">${toXml(v)}</plist>`
export function fromPlist(s) {
  const tok = s.replace(/<\?[\s\S]*?\?>|<!DOCTYPE[^>]*>|<!--[\s\S]*?-->/g, "").match(/<[^>]+>|[^<]+/g); let p = 0
  const un = t => t.replace(/&(#x?[0-9a-f]+|\w+);/gi, (_, e) => ({ amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" })[e] ?? String.fromCodePoint(/^#x/i.test(e) ? parseInt(e.slice(2), 16) : +e.slice(1)))
  const tag = () => { while (!tok[p].startsWith("<")) p++; return tok[p++] }
  const text = () => { const t = tok[p].startsWith("<") ? "" : tok[p++]; p++; return un(t) }
  const val = t => {
    const n = t.match(/^<([\w]+)/)?.[1], empty = t.endsWith("/>")
    if (n === "plist") return val(tag())
    if (n === "true" || n === "false") { if (!empty) p++; return n === "true" }
    if (n === "dict") { const r = {}; if (!empty) for (let k; (k = tag()) !== "</dict>";) { const key = text(); r[key] = val(tag()) } return r }
    if (n === "array") { const r = []; if (!empty) for (let k; (k = tag()) !== "</array>";) r.push(val(k)); return r }
    const x = empty ? "" : text()
    return n === "integer" || n === "real" ? Number(x) : n === "data" ? unb64(x) : x
  }
  return val(tag())
}

// ---------- 信任用的证书（和 pairing.py 一样：只存在这个浏览器里） ----------
const der = (t, ...b) => { const c = cat(...b), n = c.length; return cat(u8(t), n < 128 ? u8(n) : n < 256 ? u8(0x81, n) : cat(u8(0x82), num(n, 2)), c) }
const oid = (...b) => der(6, u8(...b)), pem = (n, b) => enc.encode(`-----BEGIN ${n}-----\n${b64(b).match(/.{1,64}/g).join("\n")}\n-----END ${n}-----\n`)
const unpem = b => unb64(dec.decode(b).replace(/-----[^-]+-----/g, ""))
const RSA = { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }
const spki = pkcs1 => der(0x30, der(0x30, oid(0x2a, 0x86, 0x48, 0x86, 0xf7, 0x0d, 1, 1, 1), u8(5, 0)), der(3, u8(0), pkcs1))
async function cert(pub, ca, signer) {
  const alg = der(0x30, oid(0x2a, 0x86, 0x48, 0x86, 0xf7, 0x0d, 1, 1, 11), u8(5, 0)), none = der(0x30)
  const time = ms => der(0x18, enc.encode(new Date(ms).toISOString().replace(/[-:T]/g, "").slice(0, 14) + "Z")), day = 864e5
  const serial = ca ? u8(1) : random(16); if (!ca) serial[0] = serial[0] & 0x7f | 1
  const ext = [der(0x30, oid(0x55, 0x1d, 19), der(1, u8(255)), der(4, der(0x30, ...(ca ? [der(1, u8(255))] : []))))]
  if (!ca) ext.push(der(0x30, oid(0x55, 0x1d, 15), der(1, u8(255)), der(4, der(3, u8(5, 0xa0)))))
  const tbs = der(0x30, der(0xa0, der(2, u8(2))), der(2, serial), alg, none, der(0x30, time(Date.now() - day), time(Date.now() + 3650 * day)), none, pub, der(0xa3, der(0x30, ...ext)))
  return der(0x30, tbs, alg, der(3, u8(0), new Uint8Array(await S.sign(RSA, signer, tbs))))
}
export async function certificates(deviceKey) {
  const make = () => S.generateKey({ ...RSA, modulusLength: 2048, publicExponent: u8(1, 0, 1) }, true, ["sign", "verify"])
  const [root, host] = await Promise.all([make(), make()]), pub = async k => new Uint8Array(await S.exportKey("spki", k.publicKey))
  const raw = unpem(deviceKey), dev = dec.decode(deviceKey).includes("RSA PUBLIC") ? spki(raw) : raw
  const [d, h, r] = await Promise.all([cert(dev, false, root.privateKey), cert(await pub(host), false, root.privateKey), cert(await pub(root), true, root.privateKey)])
  return { DeviceCertificate: pem("CERTIFICATE", d), HostCertificate: pem("CERTIFICATE", h), RootCertificate: pem("CERTIFICATE", r), HostPrivateKey: new Uint8Array(await S.exportKey("pkcs8", host.privateKey)) }
}

// ---------- 读手机 ----------
async function ask(s, msg) {
  const b = enc.encode(toPlist({ Label: "PhoneScan", ...msg }))
  await s.write(cat(num(b.length, 4), b))
  return fromPlist(dec.decode(await s.read(int(await s.read(4), 0, 4))))
}
const KEYS = ["DeviceClass", "ProductType", "SerialNumber", "RegionInfo", "InternationalMobileEquipmentIdentity", "InternationalMobileEquipmentIdentity2", "DeviceColor", "DeviceEnclosureColor", "DeviceHousingColor", "RegulatoryModelNumber"]

async function pair(mux, status, stop) {
  const s = await mux.connect(62078)
  try {
    const key = (await ask(s, { Request: "GetValue", Key: "DevicePublicKey" })).Value
    if (!key) throw new Fail("locked")
    const { HostPrivateKey, ...certs } = await certificates(key)
    const rec = { ...certs, HostID: crypto.randomUUID().toUpperCase(), SystemBUID: crypto.randomUUID().toUpperCase() }
    for (let told; !stop?.aborted; await sleep(1200)) {
      const e = (await ask(s, { Request: "Pair", ProtocolVersion: "2", PairRecord: rec, PairingOptions: { ExtendedPairingErrors: true } })).Error
      if (!e) return { ...rec, HostPrivateKey }
      if (e === "UserDeniedPairing") throw new Fail("denied")
      const now = e === "PairingDialogResponsePending" ? "trust" : e === "PasswordProtected" ? "unlock" : null
      if (!now) throw new Fail("phone", e)
      if (now !== told) status(told = now)
    }
    throw new Fail("stopped")
  } finally { await s.close().catch(() => {}) }
}

async function values(mux, rec) {
  const ch = await mux.connect(62078)
  try {
    const e = (await ask(ch, { Request: "StartSession", HostID: rec.HostID, SystemBUID: rec.SystemBUID })).Error
    if (e) throw new Fail(e === "PasswordProtected" ? "locked" : "untrusted", e)
    const s = new Tls(ch)
    await s.start(unpem(rec.HostCertificate), await S.importKey("pkcs8", rec.HostPrivateKey, RSA, false, ["sign"]))
    const info = {}
    for (const k of KEYS) { const v = (await ask(s, { Request: "GetValue", Key: k })).Value; if (v !== undefined) info[k] = v }
    if (!info.SerialNumber) throw new Fail("untrusted")
    return { info, size: (await ask(s, { Request: "GetValue", Domain: "com.apple.disk_usage", Key: "TotalDiskCapacity" })).Value }
  } finally { await ch.close().catch(() => {}) }
}

/** store：{get(id), set(id, 记录), del(id)}；status 会收到 connect / unlock / trust / read */
export async function readPhone(dev, { store, status = () => {}, stop } = {}) {
  const mux = new Mux(dev), id = dev.serialNumber
  try {
    status("connect"); await mux.open()
    let rec = await store.get(id)
    if (rec) try { status("read"); return await values(mux, rec) } catch (e) { if (e.code !== "untrusted") throw e; await store.del(id) }
    rec = await pair(mux, status, stop); await store.set(id, rec)
    status("read"); return await values(mux, rec)
  } finally { await mux.close() }
}
