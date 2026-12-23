import type { FormItemRule } from 'element-plus'

const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/

export function optionalEmailRule(): FormItemRule {
  return {
    validator: (_rule, value, callback) => {
      const normalized = String(value || '').trim()
      if (!normalized) {
        callback()
        return
      }
      if (normalized.length > 100 || !EMAIL_PATTERN.test(normalized)) {
        callback(new Error('邮箱格式不正确'))
        return
      }
      callback()
    },
    trigger: 'blur',
  }
}
