<template>
  <div class="page-container">
    <div class="page-header">
      <h3>👤 我的</h3>
    </div>

    <div class="content">
      <div class="user-card">
        <div class="avatar">{{ (user?.username || 'U')[0].toUpperCase() }}</div>
        <div class="user-info">
          <div class="username">{{ user?.username || '未登录' }}</div>
          <div class="phone">{{ user?.phone || '' }}</div>
        </div>
      </div>

      <!-- ===== 设置区域 ===== -->
      <div class="menu-section">
        <div class="menu-label">⚙️ 设置</div>
        <div class="menu-list">
          <div class="menu-item setting-item">
            <div class="si-left">
              <el-icon><Picture /></el-icon>
              <div class="si-text">
                <div class="si-title">🖼️ 自动场景配图</div>
                <div class="si-desc">开启后自动为结构化回答生成配图；关闭则只显示文字</div>
              </div>
            </div>
            <el-switch v-model="setting_foodImage" @change="saveFoodImageSetting" />
          </div>
          <div
            class="menu-item setting-item ai-config-summary"
            role="button"
            tabindex="0"
            :aria-expanded="aiConfigExpanded"
            @click="aiConfigExpanded = !aiConfigExpanded"
            @keydown.enter.prevent="aiConfigExpanded = !aiConfigExpanded"
            @keydown.space.prevent="aiConfigExpanded = !aiConfigExpanded"
          >
            <div class="si-left">
              <el-icon><Cpu /></el-icon>
              <div class="si-text">
                <div class="si-title">🤖 AI 直连配置</div>
                <div class="si-desc">{{ aiConfigured ? ('已配置 · ' + (aiForm.model || '未填模型')) : '未配置，聊天前请先填写' }}</div>
              </div>
            </div>
            <div class="ai-config-state">{{ aiConfigured ? '就绪' : '待填' }}</div>
            <el-icon class="ai-config-arrow" :class="{ open: aiConfigExpanded }"><ArrowDown /></el-icon>
          </div>
          <transition name="fold">
          <div v-show="aiConfigExpanded" class="ai-config-card">
            <div class="ai-config-tip">本地独立模式：手机直连你的 AI 接口，不经过 LifeWise 服务器。Key 仅保存在本机。建议先点「测试连接」通过后再聊天。</div>
            <el-input v-model="aiForm.baseUrl" placeholder="接口地址，如 https://dashscope.aliyuncs.com/compatible-mode/v1" clearable class="ai-input" @change="refreshEndpointPreview" @blur="refreshEndpointPreview" />
            <div v-if="endpointPreview.chatUrl" class="endpoint-preview">将请求：{{ endpointPreview.chatUrl }}</div>
            <el-input v-model="aiForm.apiKey" type="password" show-password placeholder="API Key" clearable class="ai-input" />
            <el-input v-model="aiForm.model" placeholder="聊天模型，如 gpt-5.4-mini" clearable class="ai-input" />
            <button
              type="button"
              class="advanced-toggle"
              :aria-expanded="aiAdvancedExpanded"
              @click="aiAdvancedExpanded = !aiAdvancedExpanded"
            >
              <span>高级设置</span>
              <el-icon :class="{ open: aiAdvancedExpanded }"><ArrowDown /></el-icon>
            </button>
            <transition name="fold">
              <div v-show="aiAdvancedExpanded" class="advanced-config">
                <el-input v-model="aiForm.imageModel" placeholder="生图模型，可留空沿用聊天模型" clearable class="ai-input" />
                <div class="speech-config-heading">语音转写（可选）</div>
                <div class="speech-config-tip">默认使用手机系统语音识别，无需语音模型。填写后优先使用你的语音转写服务。</div>
                <el-input v-model="aiForm.speechBaseUrl" placeholder="语音接口地址，可留空沿用聊天接口" clearable class="ai-input" />
                <el-input v-model="aiForm.speechApiKey" type="password" show-password placeholder="语音 API Key，可留空沿用聊天 Key" clearable class="ai-input" />
                <el-input v-model="aiForm.speechModel" placeholder="语音模型，如 whisper-1 或 qwen3-asr-flash" clearable class="ai-input" />
                <div class="ai-config-actions">
                  <el-input-number v-model="aiForm.contextRounds" :min="1" :max="20" size="small" />
                  <span class="rounds-label">保留最近 {{ aiForm.contextRounds }} 轮聊天记录</span>
                </div>
              </div>
            </transition>
            <div class="ai-config-actions ai-config-buttons">
              <el-button type="success" size="small" round @click="saveAiConfigForm">保存配置</el-button>
              <el-button type="primary" size="small" round :loading="testLoading" @click="runAiTest">测试连接</el-button>
            </div>

            <div v-if="testResult" class="test-result" :class="{ ok: testResult.ok, bad: !testResult.ok }">
              <div class="test-title">{{ testResult.ok ? '✅ 测试通过，可以去聊天' : '❌ 测试未通过' }}</div>
              <div v-for="(s, i) in (testResult.steps || [])" :key="i" class="test-step">
                <span>{{ s.ok ? '✓' : '!' }}</span>
                <b>{{ s.name }}</b>
                <span>{{ s.detail }}</span>
              </div>
              <div v-if="testResult.chatUrl" class="test-meta">chat：{{ testResult.chatUrl }}</div>
              <div v-if="testResult.models?.length" class="model-pick">
                <div class="model-pick-title">识别到的模型（点选填入）：</div>
                <div class="model-chips">
                  <button
                    v-for="m in testResult.models"
                    :key="m"
                    type="button"
                    class="model-chip"
                    :class="{ active: aiForm.model === m }"
                    @click="pickModel(m)"
                  >{{ m }}</button>
                </div>
              </div>
            </div>
          </div>
          </transition>
        </div>
      </div>


      <div class="menu-section ai-section">
        <div class="section-heading">
          <div>
            <div class="section-title">🛡️ AI 状态</div>
            <div class="section-sub">本地直连 · Key/地址在上方配置</div>
          </div>
          <div class="section-actions">
            <el-button size="small" round :loading="aiStatusLoading" @click="loadAiStatus">刷新</el-button>
          </div>
        </div>

        <div class="ai-status-card standalone" v-loading="aiStatusLoading">
          <div v-if="aiStatus" class="ai-status-body">
            <div class="guard-hero ok">
              <div class="guard-icon">✅</div>
              <div>
                <div class="guard-title">{{ aiConfigured ? "本地 AI 已就绪" : "本地 AI 未配置" }}</div>
                <div class="guard-desc">{{ aiStatus?.model || aiForm.model || "未设置模型" }}</div>
              </div>
            </div>
            <div class="audit-summary">
              <div class="summary-tile"><b>{{ todayStats.total }}</b><span>今日记录</span></div>
              <div class="summary-tile free"><b>{{ todayStats.cacheHits }}</b><span>今日缓存</span></div>
              <div class="summary-tile paid"><b>{{ todayStats.externalCalls }}</b><span>今日外调</span></div>
              <div class="summary-tile blocked"><b>{{ todayStats.blocked }}</b><span>今日拦截</span></div>
            </div>
            <div v-if="todayStats.latestExternalAt" class="latest-external">
              最近外部调用：{{ formatAuditTime(todayStats.latestExternalAt) }}
            </div>

            <div class="detail-toggle-row" @click="aiDetailExpanded = !aiDetailExpanded">
              <span class="detail-toggle-text">{{ aiDetailExpanded ? '收起调用详情' : '查看调用明细和成本说明' }}</span>
              <span class="detail-toggle-pill" :class="{ open: aiDetailExpanded }" aria-hidden="true"></span>
            </div>

            <transition name="fold">
              <div v-show="aiDetailExpanded" class="ai-detail-panel">
                <div v-if="aiStatus.warnings?.length" class="warn-box">
                  <div v-for="w in aiStatus.warnings" :key="w">⚠️ {{ w }}</div>
                </div>
                <div class="cost-guard">{{ aiStatus.costGuard }}</div>
                <div class="audit-box">
                  <div class="audit-head">
                    <div><span>最近 AI 调用记录</span><small>只展示状态，不展示对话内容</small></div>
                    <el-button v-if="recentCalls.length" size="small" text type="danger" @click="clearAuditRecords">清空</el-button>
                  </div>
                  <div v-if="recentCalls.length" class="audit-filters">
                    <button v-for="item in auditFilterOptions" :key="item.value" class="audit-chip" :class="{ active: auditFilter === item.value }" @click="auditFilter = item.value">
                      <span>{{ item.label }}</span><b>{{ auditFilterCounts[item.value] || 0 }}</b>
                    </button>
                  </div>
                  <div v-if="filteredRecentCalls.length" class="audit-list">
                    <div v-for="(item, idx) in filteredRecentCalls" :key="idx" class="audit-item">
                      <div class="audit-main"><span class="audit-provider">{{ providerName(item.provider) }}</span><span class="audit-status" :class="item.status">{{ statusName(item.status) }}</span><span class="audit-time">{{ formatAuditTime(item.time) }}</span></div>
                      <div class="audit-detail">{{ item.model || '-' }} · {{ item.detail || '-' }}</div>
                    </div>
                  </div>
                  <div v-else class="audit-empty">{{ recentCalls.length ? '当前筛选下暂无记录' : '暂无 AI 调用记录' }}</div>
                </div>
              </div>
            </transition>
          </div>
          <div v-else class="ai-empty">点“刷新”查看本地配置与调用记录</div>
        </div>
      </div>
      <div class="menu-section">
        <div class="menu-label">功能</div>
        <div class="menu-list">
          <div class="menu-item" @click="$router.push('/dashboard')">
            <el-icon><DataAnalysis /></el-icon><span>数据统计</span><el-icon class="menu-arrow"><ArrowRight /></el-icon>
          </div>
          <div class="menu-item" @click="$router.push('/knowledge')">
            <el-icon><Notebook /></el-icon><span>常识库</span><el-icon class="menu-arrow"><ArrowRight /></el-icon>
          </div>
          <div class="menu-item" @click="openGuideKb">
            <el-icon><Reading /></el-icon>
            <span>人生指南知识库</span>
            <span class="kb-state-tag" :class="{ on: guideKbReady }">{{ guideKbReady ? '已导入' : '未导入' }}</span>
            <el-icon class="menu-arrow"><ArrowRight /></el-icon>
          </div>
        </div>
      </div>

      <div class="menu-section">
        <div class="menu-label">账号</div>
        <div class="menu-list">
          <div class="menu-item logout" @click="handleLogout">
            <el-icon><SwitchButton /></el-icon><span>退出登录</span>
          </div>
        </div>
      </div>

      <div class="footer-info">
        <div class="app-name">LifeWise v1.2</div>
        <div class="app-desc">AI 生活常识助手 · 本地独立版</div>
      </div>
    </div>

    <BottomTabs active="profile" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '../stores/user'
import { ArrowRight, ArrowDown, DataAnalysis, Notebook, SwitchButton, Picture, Cpu, Reading } from '@element-plus/icons-vue'
import { ElMessageBox, ElMessage } from 'element-plus'
import { getAiConfigStatus, clearAiAudit, loadLocalAiConfig, saveLocalAiConfig, testAiConnection, previewAiEndpoints } from '../api'
import { isKbReady, getKbManifest, importBundledKb, clearKb } from '../local/kbStore'
import { invalidateKbCache } from '../local/aiClient'
import BottomTabs from '../components/BottomTabs.vue'

const router = useRouter()
const userStore = useUserStore()
const user = computed(() => userStore.user)

// ===== 设置状态 =====
const setting_foodImage = ref(localStorage.getItem('setting_foodImage') !== 'off')
const setting_aiProvider = ref('local')
const aiForm = ref({ baseUrl: '', apiKey: '', model: 'qwen-plus', imageModel: '', speechBaseUrl: '', speechApiKey: '', speechModel: '', contextRounds: 5 })
const aiConfigured = computed(() => !!(aiForm.value.baseUrl && aiForm.value.apiKey))
const testLoading = ref(false)
const testResult = ref(null)
const endpointPreview = ref({ chatUrl: '', modelsUrl: '', displayBase: '' })
const aiConfigExpanded = ref(false)
const aiAdvancedExpanded = ref(false)

const aiStatus = ref(null)
const aiStatusLoading = ref(false)
const aiDetailExpanded = ref(false)
const auditFilter = ref('all')

// ---- 人生指南知识库 ----
const guideKbReady = ref(false)
const guideKbManifest = ref(null)
const guideKbBusy = ref(false)

async function refreshGuideKb() {
  try {
    guideKbReady.value = await isKbReady()
    guideKbManifest.value = guideKbReady.value ? await getKbManifest() : null
  } catch {
    guideKbReady.value = false
    guideKbManifest.value = null
  }
}

async function openGuideKb() {
  await refreshGuideKb()
  if (guideKbBusy.value) return

  if (!guideKbReady.value) {
    try {
      await ElMessageBox.confirm(
        '把内置的《如何活得更好》导入为本地知识库：44 章、838 个小节，约 2.4 MB，只需导入一次。导入后聊天会自动检索书中内容，并按 CC BY 4.0 注明出处。',
        '导入人生指南知识库',
        { confirmButtonText: '导入', cancelButtonText: '取消', type: 'info' }
      )
    } catch {
      return
    }
    guideKbBusy.value = true
    const loading = ElMessage({ message: '正在导入知识库…', duration: 0, type: 'info' })
    try {
      const r = await importBundledKb()
      invalidateKbCache()
      await refreshGuideKb()
      ElMessage.success(`导入完成：${r.chapterCount} 章 / ${r.chunkCount} 个小节`)
    } catch (e) {
      ElMessage.error(e?.message || '导入失败')
    } finally {
      loading.close()
      guideKbBusy.value = false
    }
    return
  }

  const m = guideKbManifest.value
  try {
    await ElMessageBox.confirm(
      `已导入：${m?.chapterCount || 0} 章、${m?.chunkCount || 0} 个小节。\n来源：${m?.source || 'HowToLiveBetter.pdf'}\n\n可以重新导入（覆盖现有数据）或清空。`,
      '人生指南知识库',
      { confirmButtonText: '重新导入', cancelButtonText: '关闭', type: 'success' }
    )
  } catch {
    return
  }
  guideKbBusy.value = true
  const loading = ElMessage({ message: '正在重新导入…', duration: 0, type: 'info' })
  try {
    const r = await importBundledKb()
    invalidateKbCache()
    await refreshGuideKb()
    ElMessage.success(`重新导入完成：${r.chunkCount} 个小节`)
  } catch (e) {
    ElMessage.error(e?.message || '导入失败')
  } finally {
    loading.close()
    guideKbBusy.value = false
  }
}
const auditFilterOptions = [
  { label: '全部', value: 'all' },
  { label: '扣费', value: 'paid' },
  { label: '不扣费', value: 'free' },
  { label: '已拦截', value: 'blocked' }
]
const recentCalls = computed(() => aiStatus.value?.recentCalls || [])
function isExternalAudit(item) {
  return item.status === 'calling' && !['cache', 'ollama'].includes(item.provider)
}

function isFreeAudit(item) {
  return item.provider === 'cache' || item.provider === 'ollama'
}

const filteredRecentCalls = computed(() => recentCalls.value.filter(item => {
  if (auditFilter.value === 'all') return true
  if (auditFilter.value === 'paid') return isExternalAudit(item)
  if (auditFilter.value === 'free') return isFreeAudit(item)
  if (auditFilter.value === 'blocked') return item.status === 'blocked'
  return true
}))
const auditFilterCounts = computed(() => {
  const list = recentCalls.value
  return {
    all: list.length,
    paid: list.filter(isExternalAudit).length,
    free: list.filter(isFreeAudit).length,
    blocked: list.filter(item => item.status === 'blocked').length
  }
})
const todayStats = computed(() => {
  const s = aiStatus.value?.todayStats || {}
  return {
    total: s.total || 0,
    cacheHits: s.cacheHits || 0,
    externalCalls: s.externalCalls || 0,
    blocked: s.blocked || 0,
    latestExternalAt: s.latestExternalAt || ''
  }
})

function currentAiFormPayload() {
  return {
    baseUrl: String(aiForm.value.baseUrl || '').trim(),
    apiKey: String(aiForm.value.apiKey || '').trim(),
    model: String(aiForm.value.model || 'qwen-plus').trim(),
    imageModel: String(aiForm.value.imageModel || '').trim(),
    speechBaseUrl: String(aiForm.value.speechBaseUrl || '').trim(),
    speechApiKey: String(aiForm.value.speechApiKey || '').trim(),
    speechModel: String(aiForm.value.speechModel || '').trim(),
    contextRounds: Number(aiForm.value.contextRounds || 5)
  }
}

function refreshEndpointPreview() {
  const p = previewAiEndpoints(aiForm.value.baseUrl)
  endpointPreview.value = p?.error ? { chatUrl: '', modelsUrl: '', displayBase: '', error: p.error } : p
}

function saveAiConfigForm(silent = false) {
  if (!aiForm.value.baseUrl || !aiForm.value.apiKey) {
    ElMessage.warning('请填写接口地址和 API Key')
    return false
  }
  saveLocalAiConfig(currentAiFormPayload())
  refreshEndpointPreview()
  if (!silent) ElMessage.success('AI 配置已保存到本机')
  loadAiStatus()
  return true
}

function loadAiConfigForm() {
  const cfg = loadLocalAiConfig()
  aiForm.value = {
    baseUrl: cfg.baseUrl || '',
    apiKey: cfg.apiKey || '',
    model: cfg.model || 'qwen-plus',
    imageModel: cfg.imageModel || '',
    speechBaseUrl: cfg.speechBaseUrl || '',
    speechApiKey: cfg.speechApiKey || '',
    speechModel: cfg.speechModel || '',
    contextRounds: cfg.contextRounds || 5
  }
  refreshEndpointPreview()
  aiConfigExpanded.value = !aiConfigured.value
}

function pickModel(m) {
  aiForm.value.model = m
  saveLocalAiConfig(currentAiFormPayload())
  ElMessage.success('已选择模型：' + m)
}

async function runAiTest() {
  if (!aiForm.value.baseUrl || !aiForm.value.apiKey) {
    ElMessage.warning('请先填写接口地址和 API Key')
    return
  }
  // 测试前先静默保存，确保聊天也能读到同一份配置
  saveAiConfigForm(true)
  testLoading.value = true
  testResult.value = null
  try {
    const res = await testAiConnection(currentAiFormPayload())
    testResult.value = res
    if (res.ok) {
      ElMessage.success('连接测试通过')
    } else {
      ElMessage.error('连接测试未通过')
    }
    loadAiStatus()
  } catch (e) {
    testResult.value = e?.testResult || {
      ok: false,
      steps: [{ name: '聊天测试', ok: false, detail: e?.message || '测试失败' }],
      models: e?.testResult?.models || []
    }
    ElMessage.error(e?.message || '测试失败')
    loadAiStatus()
  } finally {
    testLoading.value = false
  }
}

function saveFoodImageSetting(val) {
  localStorage.setItem('setting_foodImage', val ? 'on' : 'off')
  ElMessage.success(val ? '自动场景配图已开启' : '自动场景配图已关闭')
}




function providerName(provider) {
  const names = { qwen: '千问', deepseek: 'DeepSeek', ollama: 'Ollama', cache: '常识库', vision: '视觉' }
  return names[provider] || provider || '-'
}

function statusName(status) {
  const names = { hit: '命中缓存', calling: '已发起', blocked: '已拦截' }
  return names[status] || status || '-'
}

function formatAuditTime(time) {
  if (!time) return ''
  const d = new Date(time)
  if (Number.isNaN(d.getTime())) return String(time).slice(11, 19)
  return d.toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

async function loadAiStatus() {
  aiStatusLoading.value = true
  try {
    const res = await getAiConfigStatus()
    aiStatus.value = res.data
  } catch (e) {
    console.error('AI config status unavailable:', e)
    aiStatus.value = { _error: true, _errorMsg: '无法获取 AI 状态，请检查后端是否启动' }
  } finally {
    aiStatusLoading.value = false
  }
}

async function clearAuditRecords() {
  try {
    await ElMessageBox.confirm('只清空 AI 调用记录，不会删除聊天、常识库或收藏。确定清空吗？', '清空记录', {
      confirmButtonText: '清空',
      cancelButtonText: '取消',
      type: 'warning'
    })
    await clearAiAudit()
    ElMessage.success('AI 调用记录已清空')
    await loadAiStatus()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') {
      console.error(e)
      ElMessage.error('清空失败')
    }
  }
}

onMounted(() => {
  loadAiConfigForm()
  loadAiStatus()
  refreshGuideKb()
})

function handleLogout() {
  ElMessageBox.confirm('确定退出登录吗？', '提示', {
    confirmButtonText: '退出', cancelButtonText: '取消', type: 'warning'
  }).then(() => { userStore.logout(); router.push('/login') }).catch(() => {})
}
</script>

<style scoped>
.content { padding: 20px 20px calc(80px + env(safe-area-inset-bottom, 0px)); }
.user-card {
  display: flex; align-items: center; gap: 16px; padding: 20px;
  background: linear-gradient(135deg, var(--paper), var(--paper-deep));
  border-radius: 18px; margin-bottom: 28px;
}
.avatar {
  width: 54px; height: 54px; border-radius: 50%;
  background: linear-gradient(135deg, var(--accent), var(--accent-deep));
  color: #fff; display: flex; align-items: center; justify-content: center;
  font-size: 24px; font-weight: 700; flex-shrink: 0;
}
.username { font-size: 18px; font-weight: 600; color: #111; }
.phone { font-size: 13px; color: #666; margin-top: 4px; }

.menu-section { margin-bottom: 24px; }
.menu-label { font-size: 12px; color: #999; margin-bottom: 8px; padding-left: 4px; font-weight: 500; }
.menu-list { background: #fff; border-radius: 14px; border: 1px solid #f0f0f0; overflow: hidden; }
.menu-item {
  display: flex; align-items: center; padding: 16px;
  border-bottom: 1px solid #f5f5f5; cursor: pointer; gap: 12px;
  color: #333; font-size: 14px;
}
.menu-item:last-child { border: none; }
.menu-item:active { background: #fafafa; }
.menu-item .el-icon:first-child { font-size: 18px; color: #666; }
.menu-arrow { margin-left: auto; color: #ccc; font-size: 14px; }
.kb-state-tag {
  margin-left: auto;
  margin-right: 6px;
  font-size: 11px;
  line-height: 1;
  padding: 3px 7px;
  border-radius: 8px;
  background: #f1f5f9;
  color: #94a3b8;
}
.kb-state-tag.on { background: #dcfce7; color: #16a34a; }
.menu-item.logout { color: #ef4444; }
.menu-item.logout .el-icon:first-child { color: #ef4444; }

/* 设置项样式 */
.setting-item { cursor: default; padding: 14px 16px; }
.setting-item:active { background: inherit; }
.ai-config-summary { cursor: pointer; }
.ai-config-summary:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.setting-item .si-left { display: flex; align-items: center; gap: 12px; flex: 1; }
.setting-item .si-text { flex: 1; }
.setting-item .si-title { font-size: 14px; font-weight: 500; color: #1a1a1a; }
.setting-item .si-desc { font-size: 11px; color: #999; margin-top: 2px; line-height: 1.4; }
.ai-status-card { padding: 14px 16px 16px; background: #fafafa; border-top: 1px solid #f5f5f5; }
.ai-section { margin-top: 2px; }
.section-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; padding: 0 2px; }
.section-title { font-size: 15px; font-weight: 800; color: #111827; }
.section-sub { font-size: 11px; color: #9ca3af; margin-top: 3px; }
.section-actions { display: flex; align-items: center; gap: 6px; flex-shrink: 0; }
.fold-btn { border: 1px solid #d1fae5; background: #ecfdf5; color: var(--accent-deep); border-radius: 999px; padding: 5px 10px; font-size: 12px; cursor: pointer; font-weight: 700; }
.fold-btn:active { transform: scale(.96); }
.ai-status-card.standalone { background: linear-gradient(180deg, #ffffff 0%, #fbfefc 100%); border: 1px solid #e5f3e9; border-radius: 18px; padding: 14px; box-shadow: 0 8px 24px rgba(22, 163, 74, .06); }
.ai-status-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 12px; }
.ai-status-title { font-size: 14px; font-weight: 700; color: #111827; }
.ai-status-sub { font-size: 11px; color: #9ca3af; margin-top: 2px; }
.guard-line { padding: 9px 10px; border-radius: 10px; font-size: 12px; background: #fff7ed; color: #c2410c; margin-bottom: 10px; }
.guard-line.ok { background: #ecfdf5; color: var(--accent-deep); }
.guard-hero { display: flex; align-items: center; gap: 10px; padding: 12px; border-radius: 14px; background: #fff7ed; color: #c2410c; border: 1px solid #fed7aa; margin-bottom: 12px; }
.guard-hero.ok { background: #ecfdf5; color: var(--accent-deep); border-color: var(--line); }
.guard-icon { width: 30px; height: 30px; border-radius: 10px; display: flex; align-items: center; justify-content: center; background: rgba(255,255,255,.75); flex-shrink: 0; }
.guard-title { font-size: 13px; font-weight: 800; }
.guard-desc { font-size: 11px; margin-top: 2px; opacity: .78; }
.provider-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.provider-card { border: 1px solid #e5e7eb; border-radius: 12px; background: #fff; padding: 10px 8px; display: flex; flex-direction: column; gap: 5px; min-width: 0; }
.provider-card.active { border-color: var(--accent); box-shadow: 0 0 0 2px rgba(34,197,94,.08); }
.provider-card.danger { border-color: #fed7aa; }
.provider-name { font-size: 12px; font-weight: 700; color: #111827; }
.provider-badge { width: fit-content; padding: 2px 6px; border-radius: 999px; font-size: 10px; }
.provider-badge.ok { background: var(--paper-deep); color: var(--accent-deep); }
.provider-badge.warn { background: #ffedd5; color: #c2410c; }
.provider-badge.bad { background: #fee2e2; color: #b91c1c; }
.provider-card small { color: #9ca3af; font-size: 10px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.audit-summary { display: grid; grid-template-columns: repeat(4, 1fr); gap: 7px; margin-top: 10px; }
.summary-tile { min-width: 0; padding: 9px 6px; border-radius: 12px; background: #f9fafb; border: 1px solid #eef2f7; text-align: center; }
.summary-tile b { display: block; font-size: 16px; line-height: 1; color: #111827; }
.summary-tile span { display: block; margin-top: 5px; font-size: 10px; color: #6b7280; white-space: nowrap; }
.summary-tile.free { background: #ecfdf5; border-color: var(--line); }
.summary-tile.free b, .summary-tile.free span { color: var(--accent-deep); }
.summary-tile.paid { background: #eff6ff; border-color: #bfdbfe; }
.summary-tile.paid b, .summary-tile.paid span { color: #1d4ed8; }
.summary-tile.blocked { background: #fef2f2; border-color: #fecaca; }
.summary-tile.blocked b, .summary-tile.blocked span { color: #b91c1c; }
.latest-external { margin-top: 8px; padding: 7px 10px; border-radius: 10px; background: #eff6ff; color: #1d4ed8; font-size: 11px; font-weight: 700; text-align: center; }
.detail-toggle-row { margin-top: 12px; padding: 8px 8px 8px 12px; border-radius: 999px; background: linear-gradient(135deg, #f8fafc, var(--paper)); color: #64748b; font-size: 12px; font-weight: 700; display: flex; align-items: center; justify-content: space-between; cursor: pointer; border: 1px solid #eef7f0; box-shadow: inset 0 1px 0 rgba(255,255,255,.9); }
.detail-toggle-row:active { transform: scale(.99); background: var(--paper); }
.detail-toggle-text { display: inline-flex; align-items: center; gap: 6px; }
.detail-toggle-text::before { content: '账'; display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; border-radius: 50%; background: #ecfdf5; color: var(--accent-deep); font-size: 11px; font-weight: 800; }
.detail-toggle-pill { width: 20px; height: 20px; border-radius: 50%; background: #fff; border: 1px solid #e2e8f0; display: inline-flex; align-items: center; justify-content: center; transition: transform .2s ease, border-color .2s ease, background .2s ease; position: relative; flex-shrink: 0; }
.detail-toggle-pill::before { content: ''; width: 6px; height: 6px; border-right: 1.8px solid #64748b; border-bottom: 1.8px solid #64748b; transform: rotate(45deg); margin-top: -3px; transition: border-color .2s ease; }
.detail-toggle-pill.open { transform: rotate(180deg); border-color: var(--line); background: var(--paper); }
.detail-toggle-pill.open::before { border-color: var(--accent-deep); }
.ai-detail-panel { overflow: hidden; }
.fold-enter-active, .fold-leave-active { transition: opacity .18s ease, transform .18s ease; }
.fold-enter-from, .fold-leave-to { opacity: 0; transform: translateY(-4px); }
.warn-box { margin-top: 10px; padding: 8px 10px; border-radius: 10px; background: #fff7ed; color: #c2410c; font-size: 11px; line-height: 1.5; }
.cost-guard { margin-top: 10px; color: #6b7280; font-size: 11px; line-height: 1.5; }
.audit-box { margin-top: 12px; padding: 10px; border-radius: 12px; background: #fff; border: 1px solid #e5e7eb; }
.audit-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; margin-bottom: 8px; }
.audit-head > div { display: flex; flex-direction: column; gap: 2px; }
.audit-head span { font-size: 12px; font-weight: 700; color: #111827; }
.audit-head small { font-size: 10px; color: #9ca3af; }
.audit-filters { display: flex; gap: 6px; margin: 8px 0; overflow-x: auto; padding-bottom: 2px; }
.audit-chip { border: 1px solid #e5e7eb; background: #fff; color: #6b7280; border-radius: 999px; padding: 4px 5px 4px 9px; font-size: 11px; white-space: nowrap; cursor: pointer; display: inline-flex; align-items: center; gap: 5px; }
.audit-chip.active { border-color: var(--accent); background: #ecfdf5; color: var(--accent-deep); font-weight: 700; }
.audit-chip b { min-width: 18px; height: 18px; padding: 0 5px; border-radius: 999px; background: #f3f4f6; color: #6b7280; font-size: 10px; line-height: 18px; text-align: center; }
.audit-chip.active b { background: var(--accent); color: #fff; }
.audit-list { display: flex; flex-direction: column; gap: 8px; max-height: 190px; overflow-y: auto; }
.audit-item { padding: 8px; border-radius: 10px; background: #f9fafb; }
.audit-main { display: flex; align-items: center; gap: 6px; min-width: 0; }
.audit-provider { font-size: 12px; font-weight: 700; color: #111827; }
.audit-status { padding: 2px 6px; border-radius: 999px; font-size: 10px; background: #e5e7eb; color: #4b5563; }
.audit-status.hit { background: var(--paper-deep); color: var(--accent-deep); }
.audit-status.calling { background: #dbeafe; color: #1d4ed8; }
.audit-status.blocked { background: #fee2e2; color: #b91c1c; }
.audit-time { margin-left: auto; color: #9ca3af; font-size: 10px; }
.audit-detail { margin-top: 4px; color: #6b7280; font-size: 10px; line-height: 1.4; word-break: break-word; }
.audit-empty { color: #9ca3af; font-size: 11px; padding: 4px 0; }
.ai-empty { color: #999; font-size: 12px; padding: 10px 0; }

.footer-info { text-align: center; margin-top: 48px; }
.app-name { font-size: 13px; color: #ccc; font-weight: 500; }
.app-desc { font-size: 11px; color: #bbb; margin-top: 4px; }


.ai-config-card {
  margin: 0 12px 12px;
  padding: 12px;
  border-radius: 16px;
  background: rgba(255,250,241,0.95);
  border: 1px solid rgba(87,68,49,0.10);
}
.ai-config-tip {
  font-size: 12px;
  color: #7b7064;
  line-height: 1.5;
  margin-bottom: 10px;
}
.ai-input { margin-bottom: 8px; }
.ai-config-state { color: var(--accent-deep); font-size: 12px; font-weight: 700; white-space: nowrap; }
.ai-config-arrow { margin-left: 2px; color: #9ca3af; transition: transform .2s ease; }
.ai-config-arrow.open, .advanced-toggle .el-icon.open { transform: rotate(180deg); }
.advanced-toggle {
  width: 100%; min-height: 38px; margin: 2px 0 10px; padding: 0 10px;
  border: 1px solid rgba(87,68,49,.12); border-radius: 8px; background: #fffdf8;
  color: #6b5e52; display: flex; align-items: center; justify-content: space-between;
  font-size: 12px; font-weight: 700; cursor: pointer;
}
.advanced-toggle:active { background: #f7efe5; }
.advanced-toggle .el-icon { transition: transform .2s ease; }
.advanced-config { overflow: hidden; }
.speech-config-heading { margin: 4px 0 3px; color: #3f352c; font-size: 12px; font-weight: 800; }
.speech-config-tip { margin-bottom: 8px; color: #8a7c6d; font-size: 11px; line-height: 1.45; }
.ai-config-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.ai-config-buttons { margin-top: 8px; }
.rounds-label { font-size: 12px; color: #7b7064; margin-right: auto; }

.endpoint-preview {
  font-size: 11px;
  color: #8d5f3f;
  margin: -2px 0 8px;
  word-break: break-all;
  line-height: 1.4;
}
.test-result {
  margin-top: 10px;
  padding: 10px 12px;
  border-radius: 14px;
  background: #fff;
  border: 1px solid rgba(87,68,49,0.12);
}
.test-result.ok { border-color: rgba(34,197,94,0.35); background: rgba(34,197,94,0.06); }
.test-result.bad { border-color: rgba(239,68,68,0.3); background: rgba(239,68,68,0.05); }
.test-title { font-weight: 700; margin-bottom: 6px; color: #2d2924; }
.test-step { font-size: 12px; color: #5c5349; line-height: 1.5; margin: 3px 0; display: grid; grid-template-columns: 14px 72px 1fr; gap: 6px; }
.test-meta { margin-top: 6px; font-size: 11px; color: #8a7c6d; word-break: break-all; }
.model-pick { margin-top: 8px; }
.model-pick-title { font-size: 12px; color: #5c5349; margin-bottom: 6px; }
.model-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.model-chip {
  border: 1px solid rgba(87,68,49,0.16);
  background: #fffaf1;
  color: #5a4636;
  border-radius: 999px;
  padding: 4px 10px;
  font-size: 12px;
}
.model-chip.active { background: #8d5f3f; color: #fff; border-color: #8d5f3f; }
</style>
