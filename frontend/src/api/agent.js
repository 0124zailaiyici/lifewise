// Agent 模式客户端：只走服务端，不碰 local-first 数据层
const TOKEN_KEY = 'lw_server_token'

function readJson(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(key) || 'null') ?? fallback
  } catch {
    return fallback
  }
}

export function getServerToken() {
  return localStorage.getItem(TOKEN_KEY) || ''
}

// 把本地账号桥接到后端：登录失败则注册，再登录。
// 手机号/密码不满足后端校验时会抛错，Agent 模式仅对这类账号不可用。
export async function ensureServerToken() {
  const current = readJson('user', {})
  const users = readJson('lw_local_users', {})
  const record = users[current.phone] ||
    Object.values(users).find(item => String(item.id) === String(current.id))
  if (!record?.phone || !record?.password) {
    throw new Error('本地账号信息不完整，请重新登录后再试')
  }

  const loginBody = JSON.stringify({ phone: record.phone, password: record.password })
  let response = await fetch('/api/users/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: loginBody
  })
  let result = await response.json().catch(() => ({}))

  if (result.code !== 200) {
    const registerResponse = await fetch('/api/users/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        username: record.username || `本地用户${String(record.phone).slice(-4)}`,
        phone: record.phone,
        password: record.password
      })
    })
    const registerResult = await registerResponse.json().catch(() => ({}))
    if (registerResult.code !== 200 && !/已被注册/.test(registerResult.message || '')) {
      throw new Error(registerResult.message || result.message || '后端账号创建失败')
    }
    response = await fetch('/api/users/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: loginBody
    })
    result = await response.json().catch(() => ({}))
  }

  const token = result?.data?.token
  if (result.code !== 200 || !token) {
    throw new Error(result.message || '后端登录失败')
  }
  localStorage.setItem(TOKEN_KEY, token)
  return token
}

export async function fetchPantry(token) {
  const response = await fetch('/api/agent/pantry', {
    headers: { Authorization: `Bearer ${token}` }
  })
  const result = await response.json().catch(() => ({}))
  if (!response.ok || result.code !== 200) {
    throw new Error(result.message || '读取冰箱失败')
  }
  return result.data || []
}

export async function seedDemoPantry(token) {
  const response = await fetch('/api/agent/pantry/demo', {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}` }
  })
  const result = await response.json().catch(() => ({}))
  if (!response.ok || result.code !== 200) {
    throw new Error(result.message || '写入演示冰箱失败')
  }
  return result.data || []
}

async function consumeSse(response, onEvent) {
  if (!response.body) {
    throw new Error('浏览器不支持流式响应')
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    let boundary
    while ((boundary = buffer.indexOf('\n\n')) >= 0) {
      const block = buffer.slice(0, boundary)
      buffer = buffer.slice(boundary + 2)

      let event = 'message'
      const dataLines = []
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim())
      }
      if (!dataLines.length) continue

      const raw = dataLines.join('\n')
      let data = raw
      try {
        data = JSON.parse(raw)
      } catch {
        // 保留原始文本
      }
      onEvent?.({ event, data })
    }
  }
}

export async function streamAgentChat({
  message,
  conversationId,
  scene = 'other',
  mode = 'auto',
  imageUrl,
  token,
  onEvent,
  signal
}) {
  const response = await fetch('/api/chat/stream', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      ...(token ? { Authorization: `Bearer ${token}` } : {})
    },
    body: JSON.stringify({ message, conversationId, scene, mode, imageUrl }),
    signal
  })

  if (!response.ok) {
    const text = await response.text().catch(() => '')
    throw new Error(`HTTP ${response.status} ${text}`)
  }
  await consumeSse(response, onEvent)
}

export async function resumeAgent({ runId, conversationId, approved, token, onEvent, signal }) {
  const response = await fetch('/api/agent/approve', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      ...(token ? { Authorization: `Bearer ${token}` } : {})
    },
    body: JSON.stringify({ runId, conversationId, approved }),
    signal
  })

  if (!response.ok) {
    const text = await response.text().catch(() => '')
    throw new Error(`HTTP ${response.status} ${text}`)
  }
  await consumeSse(response, onEvent)
}
