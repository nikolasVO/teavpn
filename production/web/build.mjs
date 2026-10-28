import {build} from 'esbuild';
import {cp,mkdir,rm} from 'node:fs/promises';
await rm('build',{recursive:true,force:true});await mkdir('build/assets',{recursive:true});
await build({entryPoints:['src/index.js'],bundle:true,outfile:'build/assets/app.js',minify:true,sourcemap:false,jsx:'automatic',loader:{'.js':'jsx','.jsx':'jsx','.png':'file','.svg':'file','.woff':'file','.woff2':'file'},alias:{'@':new URL('./src',import.meta.url).pathname},define:{'process.env.NODE_ENV':'"production"','process.env.REACT_APP_BACKEND_URL':'""'},drop:['console'],legalComments:'none'});
await cp('public','build',{recursive:true});
