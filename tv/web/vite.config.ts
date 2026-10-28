import { defineConfig } from 'vite';
export default defineConfig({base:'./',build:{target:'es2017',lib:{entry:'src/main.ts',name:'TeaTV',formats:['iife'],fileName:()=> 'app.js',cssFileName:'app'},sourcemap:false}});
