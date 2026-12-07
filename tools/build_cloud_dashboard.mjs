import {copyFile, mkdir, readdir, readFile, unlink, writeFile} from 'node:fs/promises';
const root = new URL('../', import.meta.url);
const dist = new URL('dist/', root);
await mkdir(dist,{recursive:true});
// Remove only the known obsolete generated controller from an earlier build.
await unlink(new URL('operator.js',dist)).catch(error=>{if(error.code!=='ENOENT')throw error;});
const allowed = ['index.html','app.js','stream-controls.js','style.css'];
for (const entry of await readdir(dist,{withFileTypes:true})) {
  if (!entry.isFile() || !allowed.includes(entry.name)) throw Error('Unexpected entry in dist; use a clean build directory.');
}
for (const name of ['index.html','app.js','stream-controls.js']) await copyFile(new URL('cloud/'+name,root),new URL(name,dist));
const styles = await Promise.all(['dashboard','cloud'].map(dir=>readFile(new URL(dir+'/style.css',root),'utf8')));
await writeFile(new URL('style.css',dist),styles.join('\n'));
