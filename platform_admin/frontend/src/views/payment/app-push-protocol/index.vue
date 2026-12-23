<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2>AppPush 协议说明</h2>
        <p>仅供具有平台管理员权限的员工查看。商户门户和公开接口文档不提供本协议。</p>
      </div>
      <el-button type="primary" plain :disabled="!content" @click="copyText">复制协议</el-button>
    </div>
    <el-alert
      type="warning"
      :closable="false"
      show-icon
      title="敏感接入协议：包含 appPush 验签和平台处理细节，请勿转发给商户、外部人员或公网。"
      style="margin-bottom: 14px"
    />
    <div class="document-panel" v-loading="loading">
      <div v-if="content" class="markdown-body" v-html="rendered"></div>
      <el-empty v-else-if="!loading" description="协议文档不可用" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import MarkdownIt from 'markdown-it'
import { http } from '@/api/request'

const md = new MarkdownIt({ html: false, linkify: true, breaks: false })
const loading = ref(false)
const content = ref('')
const title = ref('')
const rendered = computed(() => md.render(content.value))

async function load() {
  loading.value = true
  try {
    const res = await http.get<any>('/payment-admin/app-push/protocol')
    title.value = res.title || 'AppPush 协议说明'
    content.value = res.markdown || ''
  } catch (e) { ElMessage.error((e as Error).message) }
  finally { loading.value = false }
}
async function copyText() {
  try {
    await navigator.clipboard.writeText(content.value)
    ElMessage.success(`已复制《${title.value}》`)
  } catch {
    ElMessage.warning('复制失败，请手动选择文本复制')
  }
}
onMounted(load)
</script>

<style scoped>
.document-panel { background:#fff; border:1px solid var(--border); border-radius:8px; padding:22px 26px; min-height:360px; }
.markdown-body { color:#28372e; font-size:14px; line-height:1.85; word-break:break-word; }
.markdown-body :deep(h1) { margin:0 0 16px; padding-bottom:12px; border-bottom:1px solid var(--border); font-size:25px; line-height:1.4; color:#172d22; }
.markdown-body :deep(h2) { margin:28px 0 12px; padding-bottom:6px; border-bottom:1px solid #edf0eb; font-size:19px; color:#1c3b2d; }
.markdown-body :deep(h3) { margin:22px 0 10px; font-size:16px; color:#274738; }
.markdown-body :deep(p) { margin:10px 0; }
.markdown-body :deep(ul), .markdown-body :deep(ol) { padding-left:24px; margin:10px 0; }
.markdown-body :deep(li) { margin:5px 0; }
.markdown-body :deep(blockquote) { margin:14px 0; padding:10px 14px; border-left:3px solid #c38b60; background:#fbf6ef; color:#695a4d; border-radius:0 6px 6px 0; }
.markdown-body :deep(blockquote p) { margin:0; }
.markdown-body :deep(code) { padding:2px 5px; border-radius:4px; background:#f0f3ef; color:#32513f; font:12.5px/1.6 Consolas,"SFMono-Regular",monospace; }
.markdown-body :deep(pre) { margin:12px 0; padding:14px 16px; border-radius:6px; background:#f6f8f5; color:#26352c; overflow:auto; line-height:1.65; }
.markdown-body :deep(pre code) { padding:0; background:transparent; color:inherit; font-size:12.5px; }
.markdown-body :deep(table) { width:100%; margin:14px 0; border-collapse:collapse; font-size:13px; display:block; overflow-x:auto; }
.markdown-body :deep(th), .markdown-body :deep(td) { padding:8px 10px; border:1px solid #dfe5de; text-align:left; vertical-align:top; }
.markdown-body :deep(th) { background:#f4f7f3; color:#36513f; font-weight:600; }
.markdown-body :deep(a) { color:#27764d; text-decoration:underline; }
</style>
