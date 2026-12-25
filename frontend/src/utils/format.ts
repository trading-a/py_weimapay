export function money(value: number | null | undefined): string {
  return `¥${((value || 0) / 100).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

export function cents(value: number | string): number {
  return Math.round(Number(value || 0) * 100)
}

export function dt(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false })
}

export function fullDt(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })
}

export const paymentStatus: Record<string, string> = {
  pending: '待付款',
  requires_action: '待用户付款',
  processing: '处理中',
  closing: '关闭中',
  succeeded: '已支付',
  failed: '支付失败',
  canceled: '已取消',
  expired: '已过期',
}

export const refundStatus: Record<string, string> = {
  processing: '退款中',
  succeeded: '已退款',
  failed: '退款失败',
}

export const notifyStatus: Record<string, string> = {
  pending: '待发送',
  retrying: '等待重试',
  delivering: '发送中',
  delivered: '已送达',
  failed: '发送失败',
}

export const eventTypeLabel: Record<string, string> = {
  'payment.succeeded': '支付成功',
}

export function eventLabel(type: string | null | undefined): string {
  return eventTypeLabel[type || ''] || type || '—'
}

export const merchantStatus: Record<string, string> = {
  pending: '待审核',
  active: '已启用',
  suspended: '已暂停',
}

export function statusClass(status: string): string {
  if (['succeeded', 'active', 'delivered'].includes(status)) return 'ok'
  if (['failed', 'suspended'].includes(status)) return 'danger'
  if (['pending', 'processing', 'requires_action', 'retrying', 'closing', 'delivering'].includes(status)) return 'warn'
  return 'neutral'
}

export function statusTagType(status: string): 'success' | 'warning' | 'danger' | 'info' {
  const tone = statusClass(status)
  if (tone === 'ok') return 'success'
  if (tone === 'warn') return 'warning'
  if (tone === 'danger') return 'danger'
  return 'info'
}

export function channelName(code: string | null | undefined): string {
  return ({ wechat_qr: '微信支付', alipay_qr: '支付宝', wechat: '微信支付', alipay: '支付宝', unknown: '未知渠道' } as Record<string, string>)[code || ''] || code || '—'
}

export function timezoneLabel(value: string | null | undefined): string {
  if (!value || value === 'Asia/Shanghai') return '北京时间'
  if (value === 'UTC') return 'UTC'
  return value
}
