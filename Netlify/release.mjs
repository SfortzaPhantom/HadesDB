import {copyFile, mkdir, readdir, readFile, writeFile} from 'node:fs/promises'
import {zipSync} from 'three/addons/libs/fflate.module.js'

const cdn = (process.env.HADES_CDN || '').trim().replace(/\/+$/, '')
if(cdn){
  const address = new URL(cdn)
  const local = ['127.0.0.1','localhost'].includes(address.hostname)
  if((address.protocol!=='https:'&&!(local&&address.protocol==='http:')) ||
     address.search || address.hash || address.password || address.username){
    throw Error('HADES_CDN must be an HTTPS content folder or a loopback URL.')
  }
}

const dest = 'dist/netlify'
await mkdir(dest,{recursive:true})
const names = ['index.html','app.js','app.css','logo.svg']
for(const name of await readdir('public'))if(name.endsWith('.woff2'))names.push(name)
for(const name of names)await copyFile('public/'+name,dest+'/'+name)
await writeFile(dest+'/config.js','window.HADES_CDN = '+JSON.stringify(cdn)+'\n')
await writeFile(dest+'/_headers',`/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  Cache-Control: public, max-age=0, must-revalidate
`)
const files={}
for(const name of [...names,'config.js','_headers'])files[name]=new Uint8Array(await readFile(dest+'/'+name))
await writeFile('dist/Hades-Netlify.zip',zipSync(files))
console.log('Hades · dist/netlify · dist/Hades-Netlify.zip')
if(!cdn)console.log('CDN is pending. Set window.HADES_CDN in dist/netlify/config.js or build with HADES_CDN.')
