import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const output=path.join(root,'release');
await fs.mkdir(output,{recursive:true});
for(const platform of ['browser','tizen','webos']) {
  const stage=path.join(output,platform);
  await fs.rm(stage,{recursive:true,force:true});
  await fs.cp(path.join(root,'web/dist'),stage,{recursive:true});
  if(platform!=='browser') await fs.cp(path.join(root,'platforms',platform),stage,{recursive:true});
  if(platform==='webos') {
    const cli=path.join(root,'web/node_modules/@webos-tools/cli/bin/ares-package.js');
    execFileSync(process.execPath,[cli,'--no-minify','--outdir',output,stage],{stdio:'inherit'});
  }
  const archive=path.join(output,`TEA-VPN-TV-0.1.0-${platform}${platform==='tizen'?'-unsigned-source':''}.zip`);
  await fs.rm(archive,{force:true});
  // Python's zipfile is available on this development host; it preserves relative paths.
  execFileSync('python3',['-c',"import pathlib,sys,zipfile; p=pathlib.Path(sys.argv[1]); z=zipfile.ZipFile(sys.argv[2],'w',zipfile.ZIP_DEFLATED); [(z.write(f,f.relative_to(p))) for f in sorted(p.rglob('*')) if f.is_file()]; z.close()",stage,archive]);
}
const archives=(await fs.readdir(output)).filter(name=>/\.(zip|ipk|apk)$/.test(name)).sort();
const checksums=await Promise.all(archives.map(async name=>`${createHash('sha256').update(await fs.readFile(path.join(output,name))).digest('hex')}  ${name}`));
await fs.writeFile(path.join(output,'SHA256SUMS'),checksums.join('\n')+'\n');
console.log('TV artifacts ready. Tizen source is unsigned; physical TV compatibility is not verified.');
