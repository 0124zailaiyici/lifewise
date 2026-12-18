/**
 * 知识库存储层（IndexedDB）
 *
 * 为什么不用 localStorage：全书 838 个片段、约 110 万字，JSON 序列化后约 2.5 MB。
 * localStorage 单 origin 配额通常 5 MB（以 UTF-16 计），且每次读写都要整块反序列化，
 * 还会跟会话/消息/收藏抢同一份配额。IndexedDB 容量按磁盘比例给，可按 key 增量读取。
 *
 * 设计要点：
 * - 分成两个 store：
 *   `chunks` 存正文（可单独按 id 取单条，不用加载全书）
 *   `meta`   存包元信息与导入时间
 * - 只在「导入」时全量写一次；检索时按需 get，避免把 2.5 MB 拉进内存
 */

const DB_NAME = 'lw_kb'
const DB_VERSION = 1
const STORE_CHUNKS = 'chunks'
const STORE_META = 'meta'

let dbPromise = null

function openDb() {
  if (dbPromise) return dbPromise
  dbPromise = new Promise((resolve, reject) => {
    if (typeof indexedDB === 'undefined') {
      reject(new Error('当前环境不支持 IndexedDB'))
      return
    }
    const req = indexedDB.open(DB_NAME, DB_VERSION)
    req.onupgradeneeded = () => {
      const db = req.result
      if (!db.objectStoreNames.contains(STORE_CHUNKS)) {
        const s = db.createObjectStore(STORE_CHUNKS, { keyPath: 'id' })
        s.createIndex('chapter', 'chapter', { unique: false })
      }
      if (!db.objectStoreNames.contains(STORE_META)) {
        db.createObjectStore(STORE_META, { keyPath: 'key' })
      }
    }
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error || new Error('打开知识库失败'))
  })
  return dbPromise
}

function tx(db, store, mode) {
  return db.transaction(store, mode).objectStore(store)
}

function wrap(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
}

/** 知识库是否已导入 */
export async function isKbReady() {
  const db = await openDb()
  const meta = await wrap(tx(db, STORE_META, 'readonly').get('manifest'))
  return !!meta && (meta.chunkCount || 0) > 0
}

/** 读取元信息（章节列表、片段总数、导入时间） */
export async function getKbManifest() {
  const db = await openDb()
  return (await wrap(tx(db, STORE_META, 'readonly').get('manifest'))) || null
}

/**
 * 导入知识库包。
 * @param {{source:string, chapters:Array}} payload
 */
export async function importKb(payload) {
  if (!payload || !Array.isArray(payload.chapters)) {
    throw new Error('知识库包格式错误：缺少 chapters')
  }
  const db = await openDb()

  // 先清空，保证重复导入不会叠加
  await new Promise((resolve, reject) => {
    const t = db.transaction([STORE_CHUNKS, STORE_META], 'readwrite')
    t.objectStore(STORE_CHUNKS).clear()
    t.objectStore(STORE_META).clear()
    t.oncomplete = () => resolve()
    t.onerror = () => reject(t.error)
  })

  const chunks = []
  const chapters = []
  for (const ch of payload.chapters) {
    const list = Array.isArray(ch.chunks) ? ch.chunks : []
    chapters.push({
      id: ch.id,
      title: ch.title,
      page: ch.page,
      chunkCount: list.length
    })
    for (const ck of list) {
      chunks.push({
        id: ck.id,
        chapter: ch.id,
        chapterTitle: ch.title,
        title: ck.title,
        page: ck.page,
        text: ck.text
      })
    }
  }

  // 分批写入，避免单个事务过大
  const BATCH = 200
  for (let i = 0; i < chunks.length; i += BATCH) {
    await new Promise((resolve, reject) => {
      const t = db.transaction(STORE_CHUNKS, 'readwrite')
      const store = t.objectStore(STORE_CHUNKS)
      for (const c of chunks.slice(i, i + BATCH)) store.put(c)
      t.oncomplete = () => resolve()
      t.onerror = () => reject(t.error)
    })
  }

  const manifest = {
    key: 'manifest',
    source: payload.source || 'unknown',
    pageCount: payload.pageCount || 0,
    chapterCount: chapters.length,
    chunkCount: chunks.length,
    importedAt: new Date().toISOString(),
    chapters
  }
  await new Promise((resolve, reject) => {
    const t = db.transaction(STORE_META, 'readwrite')
    t.objectStore(STORE_META).put(manifest)
    t.oncomplete = () => resolve()
    t.onerror = () => reject(t.error)
  })

  return { chunkCount: chunks.length, chapterCount: chapters.length }
}

/** 取全部片段（仅供检索模块一次性建索引，调用方不应频繁调用） */
export async function getAllChunks() {
  const db = await openDb()
  return wrap(tx(db, STORE_CHUNKS, 'readonly').getAll())
}

/** 按 id 批量取片段 */
export async function getChunksByIds(ids) {
  if (!Array.isArray(ids) || ids.length === 0) return []
  const db = await openDb()
  return new Promise((resolve, reject) => {
    const store = tx(db, STORE_CHUNKS, 'readonly')
    const out = []
    const t = store.transaction
    for (const id of ids) {
      const r = store.get(id)
      r.onsuccess = () => { if (r.result) out.push(r.result) }
    }
    t.oncomplete = () => resolve(out)
    t.onerror = () => reject(t.error)
  })
}

/** 清空知识库 */
export async function clearKb() {
  const db = await openDb()
  await new Promise((resolve, reject) => {
    const t = db.transaction([STORE_CHUNKS, STORE_META], 'readwrite')
    t.objectStore(STORE_CHUNKS).clear()
    t.objectStore(STORE_META).clear()
    t.oncomplete = () => resolve()
    t.onerror = () => reject(t.error)
  })
  return true
}

/**
 * 导入随 App 内置的知识库（public/kb/howtolive.json）。
 * 用相对 base 取，兼容 Vite 的 base:'./' 与 Capacitor 的 file:// 加载。
 */
export async function importBundledKb(onProgress) {
  const url = new URL('kb/howtolive.json', new URL(import.meta.env.BASE_URL || './', window.location.href)).href
  onProgress?.('downloading')
  const res = await fetch(url)
  if (!res.ok) throw new Error(`知识库文件读取失败（HTTP ${res.status}）`)
  const payload = await res.json()
  onProgress?.('importing')
  const result = await importKb(payload)
  onProgress?.('done')
  return result
}
