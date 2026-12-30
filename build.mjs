// Puts data.json into index.html, so the page doesn't have to wait for it. Vercel runs this for each deployment.
import {cpSync, existsSync, readFileSync, rmSync, writeFileSync} from 'node:fs';

const SLOT = '<script type="application/json" id="data"></script>';
const html = readFileSync('index.html', 'utf8');
if (!html.includes(SLOT)) throw new Error('index.html has nowhere to put the data');

// Escaping < stops a title containing </script> ending the script early.
const data = JSON.stringify(JSON.parse(readFileSync('data.json', 'utf8'))).replaceAll('<', '\\u003c');

rmSync('public', {recursive: true, force: true});
for (const path of ['favicon.svg', 'fonts']) if (existsSync(path)) cpSync(path, `public/${path}`, {recursive: true});
writeFileSync('public/index.html', html.replace(SLOT, () => SLOT.replace('></', `>${data}</`)));
