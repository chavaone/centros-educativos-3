import { defineConfig } from '@playwright/test'
export default defineConfig({
  testDir:'./tests',testMatch:'*.spec.js',fullyParallel:true,workers:2,
  use:{baseURL:'http://127.0.0.1:4173',headless:true,
    launchOptions:process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']}:{}},
  webServer:{command:'npx vite preview --host 127.0.0.1 --port 4173 --strictPort',url:'http://127.0.0.1:4173',reuseExistingServer:!process.env.CI,timeout:30000}
})
