import test from 'node:test'
import assert from 'node:assert/strict'
import {
  tokenize,
  scoreChunk,
  rankChunks,
  buildPickerPrompt,
  parsePickerReply,
  buildContextBlock
} from '../src/local/kbRetrieval.js'

const chunks = [
  {
    id: 'c01-s001',
    chapter: 'c01',
    chapterTitle: '1. 不要早死',
    title: '系安全带，前排后排都系',
    page: 16,
    text: '安全带是成本最低的保命手段。前排后排都要系，短途也要系。后排不系在追尾时会被甩向前排。'
  },
  {
    id: 'c05-s001',
    chapter: 'c05',
    chapterTitle: '5. 不要浪费钱',
    title: '租房押金要写清退还条件和时间',
    page: 341,
    text: '押金退还条件必须写进合同，写明退房后几日内退还，扣款项目和上限也要写清楚。'
  },
  {
    id: 'c09-s001',
    chapter: 'c09',
    chapterTitle: '9. 普通人容易踩的法律红线',
    title: '不要出借自己的银行卡和手机号',
    page: 222,
    text: '出借银行卡可能构成帮信罪。别人用你的卡走账，你要承担刑事风险。'
  },
  {
    id: 'c06-s002',
    chapter: 'c06',
    chapterTitle: '6. 反面清单',
    title: '不要买预付卡金额过大的课程',
    page: 150,
    text: '预付卡一旦商家跑路很难追回。单次充值不要超过三个月用量。'
  }
]

test('tokenize 生成中文二元组并过滤停用词', () => {
  const tokens = tokenize('租房押金怎么退')
  assert.ok(tokens.includes('租房'))
  assert.ok(tokens.includes('押金'))
  assert.ok(!tokens.includes('怎么'))
})

test('tokenize 处理英文与数字', () => {
  const tokens = tokenize('HPV 疫苗要打几针')
  assert.ok(tokens.includes('hpv'))
  assert.ok(tokens.includes('疫苗'))
})

test('tokenize 对空输入返回空数组', () => {
  assert.deepEqual(tokenize(''), [])
  assert.deepEqual(tokenize('   '), [])
})

test('scoreChunk 标题命中得分高于正文命中', () => {
  const tokens = tokenize('押金')
  const titleHit = scoreChunk(chunks[1], tokens)
  const textOnly = scoreChunk(chunks[0], tokens)
  assert.ok(titleHit > textOnly, `期望标题命中更高，实际 ${titleHit} vs ${textOnly}`)
})

test('rankChunks 把最相关片段排到最前', () => {
  const ranked = rankChunks(chunks, '租房押金不退怎么办')
  assert.ok(ranked.length > 0)
  assert.equal(ranked[0].id, 'c05-s001')
})

test('rankChunks 在没有命中时返回空数组', () => {
  const ranked = rankChunks(chunks, '量子纠缠的退相干时间')
  assert.equal(ranked.length, 0)
})

test('rankChunks 遵守 limit', () => {
  const ranked = rankChunks(chunks, '不要 银行卡 押金 安全带', { limit: 2 })
  assert.ok(ranked.length <= 2)
})

test('buildPickerPrompt 包含编号与用户问题', () => {
  const prompt = buildPickerPrompt('租房押金怎么退', chunks.slice(0, 3))
  assert.match(prompt, /1\./)
  assert.match(prompt, /2\./)
  assert.match(prompt, /租房押金怎么退/)
  assert.match(prompt, /只输出编号/)
})

test('parsePickerReply 解析多种分隔符', () => {
  assert.deepEqual(parsePickerReply('3,7', 10), [2, 6])
  assert.deepEqual(parsePickerReply('3、7', 10), [2, 6])
  assert.deepEqual(parsePickerReply('3 7', 10), [2, 6])
  assert.deepEqual(parsePickerReply('编号 1', 10), [0])
})

test('parsePickerReply 处理 NONE 与越界编号', () => {
  assert.deepEqual(parsePickerReply('NONE', 5), [])
  assert.deepEqual(parsePickerReply('', 5), [])
  assert.deepEqual(parsePickerReply('99', 5), [])
  assert.deepEqual(parsePickerReply('0', 5), [])
})

test('parsePickerReply 去重并最多取 4 条', () => {
  assert.deepEqual(parsePickerReply('1,1,1', 5), [0])
  assert.equal(parsePickerReply('1,2,3,4,5,6', 10).length, 4)
})

test('buildContextBlock 生成带出处的材料块', () => {
  const block = buildContextBlock(chunks.slice(0, 2))
  assert.match(block, /参考材料/)
  assert.match(block, /CC BY 4\.0/)
  assert.match(block, /系安全带/)
  assert.match(block, /不要编造/)
})

test('buildContextBlock 对空输入返回空串', () => {
  assert.equal(buildContextBlock([]), '')
  assert.equal(buildContextBlock(null), '')
})

test('buildContextBlock 遵守 maxChars 上限', () => {
  const long = [{
    id: 'x', chapter: 'c', chapterTitle: '章', title: '节',
    page: 1, text: '甲'.repeat(5000)
  }]
  const block = buildContextBlock(long, { maxChars: 500 })
  assert.ok(block.length < 1200, `实际长度 ${block.length}`)
})
