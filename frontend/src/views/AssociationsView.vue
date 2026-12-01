<template>
  <section class="page" data-testid="associations-page">
    <header class="page-head">
      <div>
        <h2>关联依据明细</h2>
        <p class="page-desc">按记录回查原位置，凭关联依据继续办理，不按名称猜对象。</p>
      </div>
      <div class="page-actions">
        <RouterLink :to="`/${moduleKey}?focus=${entryId}`" class="btn" data-testid="back-to-list">
          回到{{ moduleLabel }}列表并定位 #{{ entryId }}
        </RouterLink>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="associations-error">{{ errorMessage }}</p>

    <template v-if="association">
      <section class="record-head">
        <div>
          <span class="record-module">{{ association.记录.模块 }}</span>
          <strong class="record-label">{{ association.记录.标识 ?? '—' }}</strong>
          <span class="record-id">#{{ association.记录.记录编号 }}</span>
        </div>
        <div class="record-status">
          当前状态：<strong>{{ association.记录.状态 }}</strong>
        </div>
      </section>

      <section class="panel">
        <h3>办理当前记录</h3>
        <p class="hint">
          先从关联依据里选择本次查看所依据的原记录，再执行动作；系统会先核对
          当前记录仍引用该对象。
        </p>
        <div v-if="association.上游关联.length" class="basis-picker">
          <label v-for="item in association.上游关联" :key="`${item.模块键}-${item.关联依据.引用字段}`" class="basis-option">
            <input
              v-model="selectedBasisKey"
              type="radio"
              :value="basisKey(item.关联依据)"
              :data-testid="`basis-option-${item.关联依据.引用字段}`"
            />
            <span>{{ item.关联依据.引用字段 }} → {{ item.模块 }} #{{ item.id }}（{{ item.标识 ?? '—' }}）</span>
          </label>
        </div>
        <p v-else class="hint" data-testid="no-upstream">该记录没有上游关联依据，可按原模块列表办理。</p>

        <div class="page-actions">
          <button
            v-for="action in currentActions"
            :key="action"
            class="btn primary"
            type="button"
            :data-testid="`basis-action-${action}`"
            :disabled="busy || !selectedBasis"
            @click="applyByBasis(action)"
          >
            {{ action }}
          </button>
        </div>
        <p v-if="actionMessage" class="action-message" data-testid="basis-action-message">{{ actionMessage }}</p>

        <div v-if="lastCheck" class="basis-check" :class="{ invalid: !lastCheck.有效 }" data-testid="basis-check">
          <p>{{ lastCheck.原因 }}</p>
          <dl>
            <dt>原位置</dt>
            <dd data-testid="original-position">
              {{ lastCheck.原位置.模块 }} #{{ lastCheck.原位置.记录编号 }}
            </dd>
            <dt>引用位置</dt>
            <dd>{{ lastCheck.引用位置.模块 }} #{{ lastCheck.引用位置.记录编号 }}</dd>
          </dl>
        </div>
      </section>

      <section class="panel">
        <h3>上游关联（本记录引用谁）</h3>
        <table class="data-table">
          <thead>
            <tr><th>模块</th><th>对象编号</th><th>标识</th><th>状态</th><th>关联依据</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in association.上游关联" :key="`${item.模块键}-${item.关联依据.引用字段}`">
              <td>{{ item.模块 }}</td>
              <td>#{{ item.id }}</td>
              <td>{{ item.标识 ?? '—' }}</td>
              <td>{{ item.状态 ?? '—' }}</td>
              <td class="basis-cell">
                {{ item.关联依据.引用字段 }}（{{ item.关联依据.模块 }} #{{ item.关联依据.记录编号 }}
                → {{ item.关联依据.目标模块 }} #{{ item.关联依据.引用编号 }}）
                <span v-if="!item.目标存在" class="error-text">目标不存在</span>
              </td>
            </tr>
            <tr v-if="!association.上游关联.length">
              <td colspan="5" class="empty-state">没有上游关联依据</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="panel">
        <h3>关联模块（谁引用本记录）<span class="count">共 {{ association.总关联记录数 }} 条</span></h3>
        <div v-for="mod in association.关联模块" :key="mod.module_key" class="module-block">
          <h4>{{ mod.module }}（{{ mod.count }}）</h4>
          <table class="data-table">
            <thead>
              <tr><th>对象编号</th><th>标识</th><th>状态</th><th>待处理</th><th>关联依据</th><th>办理</th></tr>
            </thead>
            <tbody>
              <tr v-for="entry in mod.entries" :key="entry.id" :data-testid="`related-${entry.模块键}-${entry.id}`">
                <td>#{{ entry.id }}</td>
                <td>{{ entry.标识 ?? '—' }}</td>
                <td>{{ entry.状态 }}</td>
                <td>{{ entry.待处理 ? '是' : '否' }}</td>
                <td class="basis-cell">
                  {{ entry.关联依据.引用字段 }}（{{ entry.关联依据.模块 }} #{{ entry.关联依据.记录编号 }}
                  → {{ entry.关联依据.目标模块 }} #{{ entry.关联依据.引用编号 }}）
                </td>
                <td>
                  <RouterLink :to="`/relations/${entry.模块键}/${entry.id}`">查看</RouterLink>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="!association.关联模块.length" class="empty-state" data-testid="no-downstream">
          暂无模块引用本记录；无引用的手工记录仍可独立使用。
        </p>
      </section>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import {
  getRecordAssociations,
  moduleMeta,
  runActionByBasis,
} from '@/api/backend-service'
import type { AssociationResult, BasisCheckResult, RelationBasis } from '@/data/types'

const props = defineProps<{ moduleKey: string; entryId: string }>()

const association = ref<AssociationResult | null>(null)
const errorMessage = ref('')
const actionMessage = ref('')
const lastCheck = ref<BasisCheckResult | null>(null)
const selectedBasisKey = ref('')
const busy = ref(false)

const moduleLabel = computed(() => {
  try {
    return moduleMeta(props.moduleKey).name
  } catch {
    return props.moduleKey
  }
})

const currentActions = computed(() => {
  try {
    return moduleMeta(props.moduleKey).actions
  } catch {
    return []
  }
})

const selectedBasis = computed<RelationBasis | null>(() => {
  if (!association.value || !selectedBasisKey.value) return null
  const found = association.value.上游关联.find(
    (item) => basisKey(item.关联依据) === selectedBasisKey.value,
  )
  return found ? found.关联依据 : null
})

function basisKey(basis: RelationBasis) {
  return `${basis.模块键}#${basis.记录编号}:${basis.引用字段}:${basis.引用编号}`
}

async function load() {
  errorMessage.value = ''
  actionMessage.value = ''
  lastCheck.value = null
  selectedBasisKey.value = ''
  try {
    const result = await getRecordAssociations(props.moduleKey, Number(props.entryId))
    association.value = result
    const first = result.上游关联[0]
    if (first) selectedBasisKey.value = basisKey(first.关联依据)
  } catch (error) {
    association.value = null
    errorMessage.value = error instanceof Error ? error.message : '关联依据读取失败'
  }
}

async function applyByBasis(action: string) {
  if (!selectedBasis.value) return
  busy.value = true
  actionMessage.value = ''
  try {
    const result = await runActionByBasis(
      props.moduleKey,
      Number(props.entryId),
      action,
      selectedBasis.value,
    )
    lastCheck.value = result.basis_check ?? null
    actionMessage.value = result.message
    if (result.ok) await load()
  } catch (error) {
    actionMessage.value = error instanceof Error ? error.message : '办理失败'
  } finally {
    busy.value = false
  }
}

watch(() => [props.moduleKey, props.entryId], load, { immediate: true })
</script>

<style scoped>
.record-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px 16px;
  margin-bottom: 12px;
}
.record-module {
  color: var(--muted);
  margin-right: 8px;
  font-size: 13px;
}
.record-label {
  font-size: 16px;
}
.record-id {
  color: var(--muted);
  margin-left: 8px;
}
.panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px 16px;
  margin-bottom: 12px;
}
.panel h3 {
  margin: 0 0 8px;
  font-size: 15px;
}
.count {
  color: var(--muted);
  font-size: 12px;
  margin-left: 8px;
  font-weight: normal;
}
.hint {
  color: var(--muted);
  font-size: 12px;
  margin: 0 0 8px;
}
.basis-picker {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 8px;
}
.basis-option {
  font-size: 13px;
  display: flex;
  gap: 6px;
  align-items: center;
}
.basis-cell {
  color: var(--muted);
  font-size: 12px;
}
.action-message {
  font-size: 13px;
  margin: 8px 0 0;
}
.basis-check {
  margin-top: 8px;
  padding: 8px 10px;
  border: 1px solid #bbf7d0;
  background: #f0fdf4;
  border-radius: 6px;
  font-size: 12px;
}
.basis-check.invalid {
  border-color: #fecaca;
  background: #fef2f2;
}
.basis-check dl {
  display: flex;
  gap: 8px;
  margin: 4px 0 0;
}
.basis-check dt {
  color: var(--muted);
}
.basis-check dd {
  margin: 0 12px 0 0;
}
.module-block + .module-block {
  margin-top: 12px;
}
</style>
