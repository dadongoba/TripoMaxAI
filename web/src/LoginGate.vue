<script setup lang="ts">
/**
 * 面板内登录。
 *
 * 用户看到的是插件里的表单，实际发码/校验全部发生在官网页面里（后台隐藏的
 * Edge），插件只把值写进官网自己的输入框。任何结构不符或站点拒绝，后端会把
 * 那个窗口弹到前台，这里只负责把原因说清楚，并给「已登录，重新检测」出口。
 *
 * 三条界面规则（M3c 定死）：
 * 1. 具体错误原样显示，不套通用文案——上一版就是用「Studio 页面未就绪」
 *    盖掉了真实原因，排查时完全看不出是 401 还是 DOM 变了。
 * 2. 登录失败不给「重试」，只给「重新填写/打开窗口」：重试等于二次发码。
 * 3. 文案必须说明凭据不落盘，否则用户会怀疑插件在偷存手机号。
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { NAlert, NButton, NCard, NInput, NSpace, NTag } from 'naive-ui'
import { invoke } from './host/bridge'

type Stage = 'need_browser' | 'need_phone' | 'code_sent' | 'logged_in' | 'manual'

interface AuthState {
  stage: Stage
  region: string
  loggedIn: boolean
  identity: 'phone' | 'email'
  auto: boolean
  message?: string
  reason?: string
  revealed?: boolean
  browserReady?: boolean
  pageOpen?: boolean
  resendAfterSec?: number
  total?: number
}

const emit = defineEmits<{ (e: 'ready', region: string): void }>()

const stage = ref<Stage>('need_browser')
const region = ref('cn')
const auto = ref(true)
const busy = ref(false)
const checking = ref(true)
const errorText = ref('')
const hint = ref('')
const phone = ref('')
const code = ref('')
const cooldown = ref(0)

let timer: ReturnType<typeof setInterval> | undefined

const canResend = computed(() => cooldown.value <= 0 && !busy.value)
const regionLabel = computed(() => (region.value === 'cn' ? '国内站' : '国际站'))
const needWindow = computed(() => stage.value === 'manual' || !auto.value)

const stageTitle = computed(() => {
  switch (stage.value) {
    case 'need_browser':
      return '连接 Tripo Studio'
    case 'need_phone':
      return auto.value ? '登录 Tripo Studio' : '在官方窗口登录'
    case 'code_sent':
      return '输入短信验证码'
    case 'manual':
      return '需要你手动完成'
    default:
      return '已登录'
  }
})

// 具体 message 优先：BridgeError.message 已经带上了后端的原始原因。
function explain(err: unknown): string {
  const e = err as { code?: string; message?: string }
  if (e?.message) return e.message
  return String(err)
}

function startCooldown(sec: number) {
  cooldown.value = Math.max(0, Math.round(sec))
  if (timer) clearInterval(timer)
  timer = setInterval(() => {
    cooldown.value -= 1
    if (cooldown.value <= 0 && timer) {
      clearInterval(timer)
      timer = undefined
    }
  }, 1000)
}

function applyState(data: AuthState) {
  stage.value = data.stage
  region.value = data.region || 'cn'
  auto.value = data.auto !== false
  if (data.stage === 'logged_in') {
    if (timer) clearInterval(timer)
    emit('ready', region.value)
    return
  }
  hint.value = data.message ?? (data.stage === 'manual' ? '登录页结构与插件预置的不一致' : '')
  if (data.resendAfterSec) startCooldown(data.resendAfterSec)
}

async function check() {
  checking.value = true
  errorText.value = ''
  try {
    applyState(await invoke<AuthState>('auth.state'))
  } catch (err) {
    errorText.value = explain(err)
  } finally {
    checking.value = false
  }
}

async function begin() {
  busy.value = true
  errorText.value = ''
  hint.value = '正在连接 Studio 会话（必要时会在后台启动浏览器）…'
  try {
    applyState(await invoke<AuthState>('auth.begin', {}, { jobTimeoutMs: 60000 }))
  } catch (err) {
    errorText.value = explain(err)
    hint.value = ''
  } finally {
    busy.value = false
  }
}

async function sendCode() {
  if (!canResend.value) return
  busy.value = true
  errorText.value = ''
  try {
    applyState(
      await invoke<AuthState>(
        'auth.send_code',
        { phone: phone.value.trim() },
        { jobTimeoutMs: 60000 },
      ),
    )
  } catch (err) {
    errorText.value = explain(err)
  } finally {
    busy.value = false
  }
}

async function verify() {
  busy.value = true
  errorText.value = ''
  hint.value = '已提交，正在确认登录态…'
  try {
    applyState(
      await invoke<AuthState>('auth.verify', { code: code.value.trim() }, { jobTimeoutMs: 60000 }),
    )
  } catch (err) {
    errorText.value = explain(err)
  } finally {
    busy.value = false
  }
}

async function openWindow() {
  try {
    const res = await invoke<{ revealed: boolean }>('auth.reveal', {})
    hint.value = res?.revealed
      ? '已把 Studio 窗口切到前台，登录完成后点「我已登录，重新检测」'
      : '没有插件自己启动的窗口可显示：点「我已登录，重新检测」，插件会回到工作台自动检测'
  } catch (err) {
    errorText.value = explain(err)
  }
}

onMounted(() => {
  void check()
})

onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<template>
  <div class="gate">
    <n-card size="small" class="gate__card">
      <div class="gate__head">
        <span class="gate__title">{{ stageTitle }}</span>
        <n-tag size="small" :bordered="false">{{ regionLabel }}</n-tag>
      </div>

      <p v-if="checking" class="gate__muted">正在检查登录状态…</p>

      <template v-else>
        <p v-if="stage === 'need_browser'" class="gate__body">
          插件会在后台打开一个属于自己的 Studio 会话，不用你切到浏览器。登录一次后长期有效。
        </p>
        <n-space v-if="stage === 'need_browser'" :size="6" class="gate__row">
          <n-button type="primary" size="small" :loading="busy" @click="begin">开始</n-button>
        </n-space>

        <template v-if="stage === 'need_phone' && auto">
          <p class="gate__body">用 Tripo 账号的手机号登录，验证码由官网页面发送。</p>
          <n-input
            v-model:value="phone"
            placeholder="手机号"
            :maxlength="11"
            inputmode="numeric"
            :disabled="busy"
          />
          <n-space :size="6" class="gate__row">
            <n-button
              type="primary"
              size="small"
              :loading="busy"
              :disabled="phone.trim().length !== 11"
              @click="sendCode"
            >
              发送验证码
            </n-button>
          </n-space>
        </template>

        <template v-if="stage === 'code_sent'">
          <p class="gate__body">验证码已由官网发送，5 分钟内有效。</p>
          <n-input
            v-model:value="code"
            placeholder="6 位验证码"
            :maxlength="6"
            inputmode="numeric"
            :disabled="busy"
            @keyup.enter="verify"
          />
          <n-space :size="6" class="gate__row">
            <n-button
              type="primary"
              size="small"
              :loading="busy"
              :disabled="code.trim().length !== 6"
              @click="verify"
            >
              登录
            </n-button>
            <n-button size="small" :disabled="!canResend" @click="sendCode">
              重新发送{{ cooldown > 0 ? ` (${cooldown}s)` : '' }}
            </n-button>
          </n-space>
        </template>

        <template v-if="needWindow">
          <p class="gate__body">
            {{ hint || '请在 Tripo 官方窗口中完成登录，插件不会代填这一步。' }}
          </p>
          <n-space :size="6" class="gate__row">
            <n-button size="small" type="primary" @click="openWindow">打开官方窗口</n-button>
            <n-button size="small" @click="begin">我已登录，重新检测</n-button>
          </n-space>
        </template>

        <p v-if="hint && !needWindow" class="gate__muted">{{ hint }}</p>

        <n-alert v-if="errorText" type="error" :bordered="false" class="gate__alert">
          {{ errorText }}
        </n-alert>

        <p class="gate__foot">
          登录由 Tripo 官网页面完成，插件只代为填写；手机号与验证码不保存到本地。
        </p>
      </template>
    </n-card>
  </div>
</template>

<style scoped>
.gate {
  padding: 4px 2px;
}

.gate__card {
  border: 1px solid #e6e8eb;
}

.gate__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.gate__title {
  font-size: 13px;
  font-weight: 500;
  color: #1f2329;
}

.gate__body {
  margin: 0 0 8px;
  font-size: 12px;
  line-height: 1.7;
  color: #4b5563;
}

.gate__row {
  margin-top: 8px;
}

.gate__muted {
  margin: 8px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: #8a9099;
}

.gate__alert {
  margin-top: 8px;
  font-size: 12px;
}

.gate__foot {
  margin: 10px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: #9aa1ab;
}
</style>
