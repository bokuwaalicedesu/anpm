// Decode the final PNG with pinned pngjs from the tools installation, outside Chromium.
const fs = require('node:fs');
const path = require('node:path');
const absolute = path.resolve(__dirname, '../../../research/scene-renderer/node_modules/playwright-core/lib/utilsBundle.js');
const {PNG} = require(absolute);
const encoded = fs.readFileSync(process.argv[2]);
if (encoded.length > 16 * 1024 * 1024 || encoded.length < 33 || encoded.readUInt32BE(16) !== 1024 || encoded.readUInt32BE(20) !== 768) {
  throw new Error('Expected a 1024 by 768 PNG within the artifact size budget');
}
const decoded = PNG.sync.read(encoded, {checkCRC: true});
if (decoded.width !== 1024 || decoded.height !== 768) throw new Error('Invalid dimensions');
process.stdout.write(decoded.data);
