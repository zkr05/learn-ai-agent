import { defineConfig } from "vite"
import vue from "@vitejs/plugin-vue"

export default defineConfig({
  plugins: [vue()],
  // 开发时把笔记与模型连接请求转发给本机的 FastAPI。
  server: {
    // 保留浏览器原来的 Host，让后端能校验配置请求的 Origin 和 Host 一致。
    proxy: { "/notes/": { target: "http://127.0.0.1:8000", changeOrigin: false } },
  },
})
