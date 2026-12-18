/**
 * 知识库混合检索
 *
 * 两段式，对应「先粗筛、再让模型挑」：
 *   1) 关键词粗排（本地、零调用）：中文按二元组 + 单字切分，对标题加权，
 *      从 838 个片段里取前 N 个候选。
 *   2) 由调用方把候选交给模型精排（见 aiClient.pickRelevantChunks）——
 *      模型只做「挑编号」，不生成答案，成本很低。
 *
 * 为什么不用向量：APK 是本地优先、用户自配接口，很多端点没有 embedding 能力，
 * 预热全量向量还要一次性 838 次调用。关键词粗排 + 模型精排能在零额外依赖下
 * 拿到接近的效果。
 */

const STOPWORDS = new Set([
  '怎么', '什么', '如何', '为什么', '可以', '需要', '应该', '这个', '那个',
  '一下', '我们', '你们', '他们', '是不', '不是', '有没有', '请问', '帮我',
  // 泛化词：几乎每章都会出现，作为检索词没有区分度
  '时间', '时候', '东西', '事情', '问题', '方法', '情况', '地方', '一般',
  '是否', '多少', '哪些', '这种', '那种', '如果', '但是', '因为', '所以',
  '要不要', '还能', '不能', '不要', '要不', '可以吗', '怎么办'
])

/** 中日韩字符 */
const CJK = /[\u4e00-\u9fff]/

/**
 * 把查询切成检索词。
 * 中文：去掉停用词后取相邻二元组（长度 >= 2 才有区分度），同时保留词本身。
 * 英文/数字：按非字母数字切分，保留长度 >= 2 的词。
 */
/**
 * 把查询切成检索词。
 *
 * 中文按二元组切分，但要过滤「跨词噪音」：像「燃气软管」里切出的「气软」、
 * 「多久换」里切出的「管多」，都不构成真实词语，若计入会用虚假命中拉低覆盖率。
 * 处理方式：二元组只在实际检索时产生，而「覆盖率分母」只统计整段词与高频实词。
 */
export function tokenize(query) {
  const q = String(query || '').toLowerCase().trim()
  if (!q) return []
  const tokens = new Set()

  // 英文与数字
  for (const m of q.matchAll(/[a-z0-9][a-z0-9_-]{1,}/g)) {
    tokens.add(m[0])
  }

  // 中文
  for (const seg of q.split(/[^\u4e00-\u9fff]+/)) {
    if (!seg) continue
    if (seg.length === 1) {
      tokens.add(seg)
      continue
    }
    // 整段作为一个词（长词命中说明整句话题对上了）
    if (seg.length >= 2 && !STOPWORDS.has(seg)) tokens.add(seg)
    for (let i = 0; i < seg.length - 1; i++) {
      const bg = seg.slice(i, i + 2)
      if (!STOPWORDS.has(bg)) tokens.add(bg)
    }
  }

  return Array.from(tokens)
}

/**
 * 取出「用于判断话题是否相关」的实词单元（二元组）。
 *
 * 与 tokenize 的区别：这里不做整段词匹配（「房东不退押金怎么办」当成一个词在书里
 * 永远命中不了），而是用二元组，并剔除跨词噪音——噪音的特征是它在全书的文档频率
 * 极低（「气软」「管多」几乎不出现），真正的实词（「押金」「社保」「燃气」）会出现在
 * 若干相关小节里。
 *
 * @param {string} query
 * @param {Map<string,number>} idf tokenize 得到的 IDF
 * @param {number} [minIdf] 低于此值视为满书通用词
 * @param {number} [maxIdf] 高于此值视为可疑的跨词噪音
 */
export function topicTerms(query, idf, minIdf = 1.0, maxIdf = 3.9) {
  const terms = []
  for (const t of tokenize(query)) {
    // 英文词直接可用
    if (!CJK.test(t)) { terms.push(t); continue }
    // 单字保留（「摔」「药」这类有信息量）
    if (t.length === 1) { terms.push(t); continue }
    const w = idf?.get(t) ?? 1
    if (w >= minIdf && w <= maxIdf) terms.push(t)
  }
  return terms
}

/**
 * 为片段打分。
 * 标题命中权重高于正文，因为本书每个小节标题就是一句可执行动作。
 * @param {object} chunk
 * @param {string[]} tokens
 * @param {Map<string,number>} [idf] 词 -> 逆文档频率权重，缺省为 1
 */
export function scoreChunk(chunk, tokens, idf) {
  if (!tokens.length) return 0
  const title = String(chunk.title || '').toLowerCase()
  const text = String(chunk.text || '').toLowerCase()
  let score = 0
  for (const tk of tokens) {
    const w = idf?.get(tk) ?? 1
    if (title.includes(tk)) score += 6 * w
    // 正文里出现的次数，封顶避免长片段刷分
    let n = 0
    let from = 0
    while (n < 5) {
      const at = text.indexOf(tk, from)
      if (at < 0) break
      n++
      from = at + tk.length
    }
    score += n * w
  }
  // 轻微偏好较短的片段（信息密度更高）
  if (score > 0) {
    const len = text.length
    if (len > 0 && len < 800) score += 1
  }
  return score
}

/**
 * 统计词的文档频率并换算 IDF。
 * 满书 838 个片段里到处都出现的词（例如各章标题都有的「不要」）权重会被压低，
 * 只在一两节里出现的具体词（「押金」「社保」）权重接近上限。
 */
/**
 * 计算 IDF 并缓存：同一个知识库包只算一次，避免每次提问都扫 838 个片段。
 * 缓存键用片段数量 + 首尾 id，足够区分不同的导入。
 */
const _idfCache = new Map()

export function computeIdf(chunks, tokens) {
  const idf = new Map()
  if (!Array.isArray(chunks) || !chunks.length || !tokens.length) return idf
  const N = chunks.length

  const sig = `${N}|${chunks[0]?.id || ''}|${chunks[N - 1]?.id || ''}`
  let perWord = _idfCache.get(sig)
  if (!perWord) {
    perWord = new Map()
    _idfCache.set(sig, perWord)
    // 只保留最近一份，避免导入多次后无限增长
    if (_idfCache.size > 2) {
      const firstKey = _idfCache.keys().next().value
      if (firstKey !== sig) _idfCache.delete(firstKey)
    }
  }

  for (const tk of tokens) {
    if (perWord.has(tk)) {
      idf.set(tk, perWord.get(tk))
      continue
    }
    let df = 0
    for (const c of chunks) {
      const hay = String(c.title || '') + '\n' + String(c.text || '')
      if (hay.includes(tk)) df++
    }
    // 平滑 IDF，并压到 [0.35, 4] 区间，避免极端值主导排序
    const raw = Math.log((N + 1) / (df + 1)) + 1
    const w = Math.max(0.35, Math.min(4, raw))
    perWord.set(tk, w)
    idf.set(tk, w)
  }
  return idf
}

/**
 * 粗排：返回得分最高的前 limit 个片段。
 * @param {Array} chunks 全部片段
 * @param {string} query 用户问题
 * @param {{limit?:number, minScore?:number}} [opts]
 */
/**
 * 判断一个问题是否值得用这本书来回答。
 *
 * 注意：这是一个「便宜但粗糙」的前置过滤，只用来挡掉明显不相关的输入
 * （例如完全没有中文实词、或整句词项一个都没出现在标题里）。
 * 它不试图精确区分「房东不退押金」和「推荐好看的电影」——这种语义判断
 * 交给模型精排（pickChunksByModel）和上下文里的免责说明。
 *
 * @param {Array} chunks 全部片段
 * @param {string} query
 * @param {{minHits?:number}} [opts]
 */
export function judgeCoverage(chunks, query, opts = {}) {
  const minHits = opts.minHits ?? 1
  const raw = tokenize(query).filter(t => {
    if (!t || t.length < 2) return false
    if (CJK.test(t) && t.length > 4) return false
    return true
  })
  if (!raw.length || !Array.isArray(chunks) || !chunks.length) {
    return { usable: false, hitRate: 0, hits: [], misses: raw }
  }

  const titleBlob = chunks.map(c => String(c.title || '')).join('\n')
  const words = raw.filter(t => titleBlob.includes(t))
  const noise = raw.filter(t => !titleBlob.includes(t))
  const hitRate = words.length / raw.length

  // 只要有一个词能对上书的标题，就交给后续检索和模型判断
  const usable = words.length >= minHits
  return { usable, hitRate, hits: words, misses: noise }
}

/**
 * 粗排：返回得分最高的前 limit 个片段。
 * 只负责「按相关度排序 + 截断」，是否真的该用这些材料由 judgeCoverage 判断。
 *
 * @param {Array} chunks 全部片段
 * @param {string} query 用户问题
 * @param {{limit?:number, minScore?:number, relative?:number}} [opts]
 */
export function rankChunks(chunks, query, opts = {}) {
  const limit = opts.limit ?? 12
  const minScore = opts.minScore ?? 6
  const relative = opts.relative ?? 0.3
  const tokens = tokenize(query)
  if (!tokens.length || !Array.isArray(chunks)) return []

  const idf = computeIdf(chunks, tokens)

  const scored = []
  for (const c of chunks) {
    const s = scoreChunk(c, tokens, idf)
    if (s >= minScore) scored.push({ chunk: c, score: s })
  }
  if (!scored.length) return []

  scored.sort((a, b) => {
    if (b.score !== a.score) return b.score - a.score
    return String(a.chunk.id).localeCompare(String(b.chunk.id))
  })

  const cutoff = scored[0].score * relative
  const kept = scored.filter(x => x.score >= cutoff)
  return kept.slice(0, limit).map(x => ({ ...x.chunk, _score: x.score }))
}

/**
 * 把候选片段编号化，供模型挑选。
 * 只给编号 + 标题 + 极短摘要，控制 token 消耗。
 */
export function buildPickerPrompt(query, candidates) {
  const lines = candidates.map((c, i) => {
    const brief = String(c.text || '').replace(/\s+/g, ' ').slice(0, 90)
    return `${i + 1}. [${c.chapterTitle}] ${c.title} — ${brief}`
  })
  return [
    '下面是从《如何活得更好》里按关键词粗筛出的候选小节。',
    '请选出与用户问题最相关的 1-4 条，只输出编号，用英文逗号分隔，例如：3,7',
    '如果没有任何一条相关，只输出：NONE',
    '',
    `用户问题：${query}`,
    '',
    '候选：',
    ...lines
  ].join('\n')
}

/**
 * 解析模型返回的编号。
 * 容错：允许 "3,7" / "3、7" / "3 7" / "编号3和7" 等形式。
 */
export function parsePickerReply(reply, candidateCount) {
  const raw = String(reply || '').trim()
  if (!raw || /^none$/i.test(raw)) return []
  const nums = []
  for (const m of raw.matchAll(/\d+/g)) {
    const n = parseInt(m[0], 10)
    if (n >= 1 && n <= candidateCount && !nums.includes(n - 1)) nums.push(n - 1)
    if (nums.length >= 4) break
  }
  return nums
}

/**
 * 把选中的片段拼成注入 system prompt 的文本。
 * @param {Array} picked 片段数组
 * @param {{maxChars?:number}} [opts]
 */
export function buildContextBlock(picked, opts = {}) {
  const maxChars = opts.maxChars ?? 3600
  if (!Array.isArray(picked) || !picked.length) return ''

  const parts = []
  let used = 0
  for (const c of picked) {
    const head = `【${c.chapterTitle} / ${c.title}】`
    const body = String(c.text || '').trim()
    const room = maxChars - used - head.length
    if (room <= 120) break
    const slice = body.length > room ? body.slice(0, room) + '…' : body
    parts.push(head + '\n' + slice)
    used += head.length + slice.length
    if (used >= maxChars) break
  }

  if (!parts.length) return ''

  return [
    '## 参考材料（来自《如何活得更好》，CC BY 4.0）',
    '以下片段与用户问题相关。回答时优先依据这些材料：',
    '- 材料里有明确结论或数字时，直接采用并说明出自哪一节；',
    '- 材料没有覆盖到的部分，明确说「书中没有写到」，可再补充通用建议并标注；',
    '- 不要编造材料里不存在的规定、金额、期限。',
    '',
    ...parts
  ].join('\n')
}
