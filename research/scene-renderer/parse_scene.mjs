// Parse inert text only. Never import or execute the supplied ES module.
import { readFileSync } from 'node:fs';
import { parseAst } from 'rolldown/parseAst';

try {
  const source = readFileSync(0, 'utf8');
  if (Buffer.byteLength(source) > 32 * 1024) throw new Error('source limit');
  const tree = parseAst(source);
  process.stdout.write(JSON.stringify(tree, (key, value) =>
    ['start', 'end', 'raw'].includes(key) ? undefined : value));
} catch {
  process.stderr.write('Invalid or unsupported JavaScript source.\n');
  process.exitCode = 1;
}
