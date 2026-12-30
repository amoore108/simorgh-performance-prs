// Puts data.json and the font into index.html, so the page doesn't have to wait for them. Vercel runs this for each deployment.
import {cpSync, readFileSync, rmSync, writeFileSync} from 'node:fs';

const SLOT = '<script type="application/json" id="data"></script>';
const html = readFileSync('index.html', 'utf8');
const FONT = '/fonts/geist.woff2';
if (!html.includes(SLOT) || !html.includes(FONT)) throw new Error('index.html has nowhere to put the data or the font');

// Escaping < stops a title containing </script> ending the script early.
const data = JSON.stringify(JSON.parse(readFileSync('data.json', 'utf8'))).replaceAll('<', '\\u003c');

const font = `data:font/woff2;base64,${readFileSync(`.${FONT}`, 'base64')}`;

rmSync('public', {recursive: true, force: true});
cpSync('favicon.svg', 'public/favicon.svg');
cpSync('og.png', 'public/og.png');
cpSync('fonts/LICENSE', 'public/fonts/LICENSE');
writeFileSync('public/index.html', html.replace(FONT, font).replace(SLOT, () => SLOT.replace('></', `>${data}</`)));
