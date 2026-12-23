export const money = (cents: number | null | undefined) =>
  `¥${((cents || 0) / 100).toFixed(2)}`

export const dateTime = (value: string | null | undefined) => {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? '—'
    : date.toLocaleString('zh-CN', { hour12: false })
}

export const merchantStatus: Record<string, string> = {
  pending: '待审核',
  active: '已启用',
  suspended: '已暂停',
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
  delivering: '发送中',
  retrying: '待重试',
  delivered: '已送达',
  failed: '发送失败',
}

export const channelLabel = (code: string | null | undefined, fallback?: string) => {
  if (fallback) return fallback
  return ({ wechat_qr: '微信支付', alipay_qr: '支付宝' } as Record<string, string>)[code || ''] || code || '—'
}

export const tagType = (status: string) =>
  ({ active: 'success', pending: 'warning', suspended: 'danger', succeeded: 'success', failed: 'danger', expired: 'info', canceled: 'info', delivered: 'success', retrying: 'warning', processing: 'warning' } as Record<string, string>)[status] || 'info'

