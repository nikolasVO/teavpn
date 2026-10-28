import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir:'tests/ui',workers:1,timeout:30000,
  use:{baseURL:'http://127.0.0.1:4174',viewport:{width:1920,height:1080},channel:'chrome'},
  webServer:{command:'python3 -m http.server 4174 --bind 127.0.0.1 --directory dist',url:'http://127.0.0.1:4174',reuseExistingServer:false},
});
