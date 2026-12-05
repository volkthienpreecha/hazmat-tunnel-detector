import {copyFile, mkdir, readdir, readFile, writeFile} from 'node:fs/promises';
const root = new URL('../', import.meta.url);
const dist = new URL('dist/', root);
await mkdir(dist,{recursive:true});
const allowed = ['index.html','app.js','operator.js','style.css'];
for (const entry of await readdir(dist,{withFileTypes:true})) {
  if (!entry.isFile() || !allowed.includes(entry.name)) throw Error('Unexpected entry in dist; use a clean build directory.');
}
for (const name of ['index.html','app.js','operator.js']) await copyFile(new URL('cloud/'+name,root),new URL(name,dist));
const styles = await Promise.all(['dashboard','cloud'].map(dir=>readFile(new URL(dir+'/style.css',root),'utf8')));
await writeFile(new URL('style.css',dist),styles.join('\n'));
