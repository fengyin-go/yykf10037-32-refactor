/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  basis_check?: BasisCheckResult
}

/** 关联依据：来自影响链/关联列表，说明一条记录为什么关联到另一条记录。 */
export type RelationBasis = {
  模块键: string
  模块: string
  记录编号: number
  引用字段: string
  引用模块键: string
  目标模块: string
  引用编号: number | null
  目标存在: boolean
}

export type BasisCheckResult = {
  有效: boolean
  原因: string
  依据: RelationBasis
  原位置: { 模块键: string; 模块: string; 记录编号: number }
  引用位置: { 模块键: string; 模块: string; 记录编号: number }
  当前记录: EntryRow | null
  被引用记录: EntryRow | null
}

export type AssociationEntry = {
  id: number
  模块: string
  模块键: string
  标识: string
  状态: string
  待处理: boolean
  异常: boolean
  原记录: { 模块键: string; 记录编号: number; 标识: string }
  关联依据: RelationBasis
}

export type AssociationResult = {
  记录: {
    模块键: string
    模块: string
    记录编号: number
    标识: string
    状态: string
    待处理: boolean
    异常: boolean
  }
  上游关联: Array<{
    模块: string
    模块键: string
    id: number
    标识: string
    状态: string | null
    目标存在: boolean
    原记录: { 模块键: string; 记录编号: number; 标识: string }
    关联依据: RelationBasis
  }>
  关联模块: Array<{
    module: string
    module_key: string
    count: number
    entries: AssociationEntry[]
  }>
  总关联记录数: number
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
