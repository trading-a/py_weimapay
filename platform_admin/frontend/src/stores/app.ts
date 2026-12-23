import { ref } from 'vue'
import { defineStore } from 'pinia'

const SIDEBAR_KEY = 'pyadmin_sidebar_collapsed'
const THEME_KEY = 'pyadmin_dark'

export const useAppStore = defineStore('app', () => {
  const collapsed = ref(localStorage.getItem(SIDEBAR_KEY) === '1')
  const dark = ref(localStorage.getItem(THEME_KEY) === '1')

  function applyTheme() {
    document.documentElement.classList.toggle('dark', dark.value)
  }

  function toggleSidebar() {
    collapsed.value = !collapsed.value
    localStorage.setItem(SIDEBAR_KEY, collapsed.value ? '1' : '0')
  }

  function toggleDark() {
    dark.value = !dark.value
    localStorage.setItem(THEME_KEY, dark.value ? '1' : '0')
    applyTheme()
  }

  return { collapsed, dark, toggleSidebar, toggleDark, applyTheme }
})
