import { computed, ref, watch, type Ref } from 'vue'

/** Paginate an in-memory list without changing the API contract. */
export function useClientPagination<T>(source: Ref<T[]>, defaultPageSize = 20) {
  const page = ref(1)
  const pageSize = ref(defaultPageSize)
  const total = computed(() => source.value.length)
  const pageCount = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
  const items = computed(() => {
    const start = (page.value - 1) * pageSize.value
    return source.value.slice(start, start + pageSize.value)
  })

  watch([total, pageSize], () => {
    if (page.value > pageCount.value) page.value = pageCount.value
    if (page.value < 1) page.value = 1
  })

  function resetPage() {
    page.value = 1
  }

  return { page, pageSize, total, items, pageCount, resetPage }
}
