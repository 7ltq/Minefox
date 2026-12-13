const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const crypto = require('node:crypto');
const {publicKey, privateKey} = crypto.generateKeyPairSync('rsa',{modulusLength:2048});
const source = fs.readFileSync(path.join(__dirname,'../frontend/updater.js'),'utf8').split('  const ready =')[0]
  .replace('__MINEFOX_UPDATE_KEY__',JSON.stringify(publicKey.export({format:'jwk'}))) + 'globalThis.verify = verifyEnvelope;})();';
const context = {crypto:crypto.webcrypto,atob,Uint8Array,TextDecoder,Date};
vm.runInNewContext(source, context);
const valid = {schema:1,version:'0.19.0',url:'https://github.com/7ltq/Minefox/releases/download/v0.19.0/Minefox-Setup-0.19.0-windows-x64.exe',size:123,sha256:'a'.repeat(64),expires:new Date(Date.now()+3600000).toISOString()};
function signed(data) {
  const bytes = Buffer.from(JSON.stringify(data));
  return {payload:bytes.toString('base64'),signature:crypto.sign('sha256',bytes,privateKey).toString('base64')};
}
test('accepts authenticated release metadata',async()=>assert.equal((await context.verify(signed(valid))).version,'0.19.0'));
test('rejects altered metadata and wrong signatures',async()=>{
  const envelope = signed(valid); envelope.payload = Buffer.from(JSON.stringify({...valid,size:9})).toString('base64');
  await assert.rejects(context.verify(envelope));
  await assert.rejects(context.verify({...signed(valid),signature:Buffer.alloc(256).toString('base64')}));
});
for (const [name,changes] of Object.entries({expired:{expires:'2000-01-01'},host:{url:'https://example.com/update.exe'},version:{version:'../test'},size:{size:700*1024*1024},hash:{sha256:'invalid'},schema:{schema:2}})) {
  test('rejects signed but invalid '+name,async()=>assert.rejects(context.verify(signed({...valid,...changes}))));
}
test('rejects missing and oversized envelopes',async()=>{
  await assert.rejects(context.verify(null));
  await assert.rejects(context.verify({payload:'a'.repeat(20000),signature:'a'}));
});
