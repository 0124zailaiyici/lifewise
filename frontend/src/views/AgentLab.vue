<template>
  <div :class="['agent-lab', { embedded: props.embedded }]">
    <h2 v-if="!props.embedded">Agent 实验室</h2>
    <p v-if="!props.embedded" class="hint">
      走服务端链路：Vue → Spring Boot SSE → Python LangGraph。需要先启动 backend 和 agent 两个服务。
    </p>

    <div class="row">
      <button type="button" :disabled="connecting" @click="connect">
        {{ token ? '重新连接后端' : '连接后端账号' }}
      </button>
      <button type="button" @click="newConversation">新对话</button>
      <span class="status">{{ status }}</span>
    </div>

    <div class="pantry">
      <span class="pantry-label">冰箱</span>
      <span v-if="pantry.length" class="pantry-items">{{ pantryText }}</span>
      <span v-else class="hint">还没有记录</span>
      <button type="button" :disabled="pantryBusy" @click="loadPantry">刷新</button>
      <button type="button" :disabled="pantryBusy" @click="seedPantry">加载演示冰箱</button>
    </div>

    <div class="messages">
      <div v-if="!messages.length" class="empty">还没有消息</div>
      <div v-for="(item, index) in messages" :key="index" :class="['msg', item.role]">
        <b>{{ item.role === 'user' ? '你' : 'Agent' }}</b>

        <div v-if="item.trace && item.trace.length" class="trace">
          <div class="trace-title">工具调用 {{ item.trace.length }} 次</div>
          <div v-for="call in item.trace" :key="call.callId" class="trace-item">
            <span class="trace-dot" :class="call.status"></span>
            <span class="trace-name">{{ call.name }}</span>
            <span class="trace-latency">
              {{ call.latency == null ? (call.status === 'waiting' ? '等待确认' : '运行中') : `${call.latency} ms` }}
            </span>
            <div class="trace-line">参数：{{ call.inputText || '{}' }}</div>
            <div v-if="call.outputText" class="trace-line">返回：{{ call.outputText }}</div>
          </div>
        </div>

        <div class="msg-content" v-html="renderMarkdown(item.content)"></div>
      </div>
    </div>

    <div v-if="pendingApproval" class="approval-card">
      <div class="approval-title">需要你确认</div>
      <div class="approval-body">
        保存这份周菜单？
        <span v-if="pendingApproval.summary?.days">· {{ pendingApproval.summary.days }} 天</span>
        <span v-if="pendingApproval.summary?.estimated_shopping_cost != null">
          · 预计采购 {{ pendingApproval.summary.estimated_shopping_cost }} 元
        </span>
      </div>
      <div class="approval-actions">
        <button type="button" :disabled="sending" @click="decide(true)">确认保存</button>
        <button type="button" :disabled="sending" @click="decide(false)">取消</button>
      </div>
    </div>

    <div class="row">
      <input
        v-model="input"
        :disabled="sending"
        placeholder="例如：冰箱里有鸡蛋和西红柿，能做什么？"
        @keyup.enter="send"
      />
      <button type="button" :disabled="sending" @click="send">发送</button>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import {
  ensureServerToken,
  fetchPantry,
  getServerToken,
  resumeAgent,
  seedDemoPantry,
  streamAgentChat
} from '../api/agent'

marked.setOptions({ breaks: true, gfm: true })

const props = defineProps({
  scene: { type: String, default: 'cooking' },
  embedded: { type: Boolean, default: false }
})

function renderMarkdown(text) {
  return DOMPurify.sanitize(marked.parse(text || ''))
}

const input = ref('')
const messages = ref([])
const conversationId = ref(null)
const currentRunId = ref(null)
const pendingApproval = ref(null)
const lastUsage = ref(null)
const token = ref(getServerToken())
const status = ref('')
const sending = ref(false)
const connecting = ref(false)
const pantry = ref([])
const pantryBusy = ref(false)

const pantryText = computed(() =>
  pantry.value
    .map(item => `${item.name} ${item.quantity}${item.unit || ''}`)
    .join('、')
)

onMounted(() => {
  status.value = token.value ? '已持有后端 token' : '尚未连接后端'
  if (token.value) loadPantry()
})

async function connect() {
  connecting.value = true
  status.value = '连接中...'
  try {
    token.value = await ensureServerToken()
    status.value = '后端已连接'
    await loadPantry()
  } catch (error) {
    status.value = `连接失败：${error.message}`
  } finally {
    connecting.value = false
  }
}

async function loadPantry() {
  if (!token.value) return
  pantryBusy.value = true
  try {
    pantry.value = await fetchPantry(token.value)
  } catch (error) {
    status.value = `冰箱读取失败：${error.message}`
  } finally {
    pantryBusy.value = false
  }
}

async function seedPantry() {
  if (!token.value) {
    await connect()
    if (!token.value) return
  }
  pantryBusy.value = true
  try {
    pantry.value = await seedDemoPantry(token.value)
    status.value = '已加载演示冰箱'
  } catch (error) {
    status.value = `写入失败：${error.message}`
  } finally {
    pantryBusy.value = false
  }
}

function newConversation() {
  conversationId.value = null
  currentRunId.value = null
  pendingApproval.value = null
  messages.value = []
  status.value = '新对话（记忆已重置）'
}

function now() {
  return typeof performance !== 'undefined' ? performance.now() : Date.now()
}

function summarize(value, max = 180) {
  if (value == null) return ''
  let text
  if (typeof value === 'string') {
    text = value
  } else {
    try {
      text = JSON.stringify(value)
    } catch {
      text = String(value)
    }
  }
  return text.length > max ? `${text.slice(0, max)}…` : text
}

function applyEvent(assistant, event, data) {
  if (event === 'token') {
    assistant.content += data?.delta || ''
    return
  }
  if (event === 'meta') {
    if (data?.conversation_id) conversationId.value = data.conversation_id
    if (data?.run_id) currentRunId.value = data.run_id
    status.value = `会话 ${conversationId.value ?? '-'}`
    return
  }
  if (event === 'route') {
    status.value = `route: ${JSON.stringify(data)}`
    return
  }
  if (event === 'tool_start') {
    const callId = data?.call_id || `${data?.name || 'tool'}-${now()}`
    assistant.trace.push({
      callId,
      name: data?.name || 'tool',
      inputText: summarize(data?.input),
      outputText: '',
      status: 'running',
      startedAt: now(),
      latency: null
    })
    status.value = `调用工具：${data?.name || '未知'}`
    return
  }
  if (event === 'tool_end') {
    const callId = data?.call_id
    const trace =
      assistant.trace.find(item => item.callId === callId) ||
      [...assistant.trace].reverse().find(item => item.status === 'running')
    if (trace) {
      trace.status = 'ok'
      trace.latency = Math.max(0, Math.round(now() - trace.startedAt))
      trace.outputText = summarize(data?.output)
    }
    status.value = `工具完成：${data?.name || '未知'}`
    return
  }
  if (event === 'approval_required') {
    const lastRunning = [...assistant.trace].reverse().find(item => item.status === 'running')
    if (lastRunning) lastRunning.status = 'waiting'
    pendingApproval.value = {
      runId: data?.run_id || currentRunId.value,
      conversationId: conversationId.value,
      planId: data?.plan_id,
      summary: data?.summary || {}
    }
    status.value = '等待你确认保存'
    return
  }
  if (event === 'usage') {
    lastUsage.value = data
    return
  }
  if (event === 'error') {
    assistant.content += `\n[error] ${data?.message || '未知错误'}`
    return
  }
  if (event === 'done') {
    if (data?.status !== 'waiting_approval') {
      pendingApproval.value = null
    }
    const tokens = lastUsage.value
      ? `，tokens ${lastUsage.value.input_tokens}/${lastUsage.value.output_tokens}`
      : ''
    status.value = `完成（${data?.latency_ms ?? '?'} ms，工具 ${data?.tool_count ?? 0} 次${tokens}）`
    loadPantry()
  }
}

async function send() {
  const text = input.value.trim()
  if (!text || sending.value) return
  if (!token.value) {
    await connect()
    if (!token.value) return
  }

  input.value = ''
  messages.value.push({ role: 'user', content: text })
  const assistant = reactive({ role: 'assistant', content: '', trace: [] })
  messages.value.push(assistant)
  lastUsage.value = null
  sending.value = true

  try {
    await streamAgentChat({
      message: text,
      conversationId: conversationId.value,
      scene: props.scene || 'cooking',
      token: token.value,
      onEvent: ({ event, data }) => applyEvent(assistant, event, data)
    })
  } catch (error) {
    assistant.content += `\n[error] ${error.message}`
  } finally {
    sending.value = false
  }
}

async function decide(approved) {
  const pending = pendingApproval.value
  if (!pending || sending.value) return
  pendingApproval.value = null

  const assistant = reactive({ role: 'assistant', content: '', trace: [] })
  messages.value.push(assistant)
  lastUsage.value = null
  sending.value = true

  try {
    await resumeAgent({
      runId: Number(pending.runId),
      conversationId: pending.conversationId,
      approved,
      token: token.value,
      onEvent: ({ event, data }) => applyEvent(assistant, event, data)
    })
  } catch (error) {
    assistant.content += `\n[error] ${error.message}`
  } finally {
    sending.value = false
  }
}
</script>

<style scoped>
.agent-lab {
  max-width: 900px;
  margin: 0 auto;
  padding: 16px;
}

.agent-lab.embedded {
  max-width: none;
  margin: 0;
  padding: 0 16px 12px;
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.agent-lab.embedded .messages {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.hint {
  color: #888;
  font-size: 13px;
}

.row {
  display: flex;
  gap: 8px;
  align-items: center;
  margin: 12px 0;
}

.row input {
  flex: 1;
  padding: 8px;
}

button {
  padding: 8px 14px;
}

.status {
  color: #888;
  font-size: 12px;
}

.pantry {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  padding: 8px 10px;
  margin: 8px 0 12px;
  background: #f7f7f4;
  border-radius: 8px;
  font-size: 13px;
}

.pantry-label {
  font-weight: 600;
  color: #555;
}

.pantry-items {
  color: #333;
}

.messages {
  min-height: 260px;
  padding: 12px;
  border: 1px solid #eee;
  border-radius: 8px;
}

.empty {
  color: #aaa;
}

.msg {
  margin: 10px 0;
  line-height: 1.6;
}

.msg-content {
  margin-top: 6px;
  white-space: normal;
}

.msg-content :deep(p) {
  margin: 6px 0;
}

.msg-content :deep(ul),
.msg-content :deep(ol) {
  margin: 6px 0;
  padding-left: 20px;
}

.msg-content :deep(table) {
  width: 100%;
  margin: 8px 0;
  border-collapse: collapse;
  font-size: 13px;
}

.msg-content :deep(th),
.msg-content :deep(td) {
  padding: 6px 8px;
  border: 1px solid #e5e5e5;
  text-align: left;
  vertical-align: top;
}

.msg-content :deep(th) {
  background: #fafafa;
}

.msg-content :deep(code) {
  padding: 1px 4px;
  border-radius: 3px;
  background: #f4f4f4;
}

.msg-content :deep(pre) {
  padding: 10px;
  overflow-x: auto;
  border-radius: 6px;
  background: #f4f4f4;
}

.trace {
  margin: 8px 0;
  padding: 8px 10px;
  background: #f5f8f6;
  border: 1px solid #e2ece6;
  border-radius: 6px;
  font-size: 12px;
  white-space: normal;
}

.trace-title {
  color: #4a6b5c;
  font-weight: 600;
  margin-bottom: 6px;
}

.trace-item {
  padding: 4px 0;
  border-top: 1px dashed #dbe7e0;
}

.trace-item:first-of-type {
  border-top: none;
}

.trace-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  margin-right: 6px;
  background: #c9a227;
}

.trace-dot.ok {
  background: #2f9e6f;
}

.trace-dot.waiting {
  background: #b07d2b;
}

.trace-name {
  font-weight: 600;
  color: #2f5d4a;
}

.trace-latency {
  margin-left: 8px;
  color: #888;
}

.trace-line {
  margin-top: 2px;
  color: #666;
  word-break: break-all;
  white-space: pre-wrap;
}

.approval-card {
  margin: 12px 0;
  padding: 12px 14px;
  border: 1px solid #e7d3a6;
  border-radius: 8px;
  background: #fdf9ef;
}

.approval-title {
  font-weight: 600;
  color: #8a5a12;
  margin-bottom: 6px;
}

.approval-body {
  font-size: 13px;
  color: #5c4a2a;
  margin-bottom: 10px;
}

.approval-actions {
  display: flex;
  gap: 8px;
}
</style>
