import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import zlib from 'node:zlib';
import ts from 'typescript';

const source = fs.readFileSync(new URL('../app/collections/xlsx.ts', import.meta.url), 'utf8');
const context = { exports: {}, TextEncoder };
vm.runInNewContext(ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText, context);

// Reads the ZIP through its directory, as Excel does, and checks each checksum.
function unzip(bytes) {
  const zip = Buffer.from(bytes);
  const end = zip.length - 22;
  assert.equal(zip.readUInt32LE(end), 0x06054b50);
  const files = {};
  let at = zip.readUInt32LE(end + 16);
  for (let i = 0; i < zip.readUInt16LE(end + 10); i += 1) {
    assert.equal(zip.readUInt32LE(at), 0x02014b50);
    const size = zip.readUInt32LE(at + 24);
    const nameLength = zip.readUInt16LE(at + 28);
    const local = zip.readUInt32LE(at + 42);
    assert.equal(zip.readUInt32LE(local), 0x04034b50);
    const data = zip.subarray(local + 30 + nameLength, local + 30 + nameLength + size);
    assert.equal(zlib.crc32(data), zip.readUInt32LE(at + 16));
    files[zip.toString('utf8', at + 46, at + 46 + nameLength)] = data.toString('utf8');
    at += 46 + nameLength;
  }
  assert.equal(at, end);
  return files;
}
const sheet = rows => unzip(context.exports.xlsxFile(rows))['xl/worksheets/sheet1.xml'];

test('the file is a valid ZIP with every workbook part', () => {
  assert.deepEqual(Object.keys(unzip(context.exports.xlsxFile([['Paper'], ['é.pdf']]))), [
    '[Content_Types].xml', '_rels/.rels', 'xl/workbook.xml',
    'xl/_rels/workbook.xml.rels', 'xl/styles.xml', 'xl/worksheets/sheet1.xml',
  ]);
});

test('text is escaped, never a formula, and kept within the cell limit', () => {
  const xml = sheet([['Paper'], ['=1+1'], ['a < b & c\u0001'], ['x'.repeat(40000)]]);
  assert.match(xml, /t="inlineStr"><is><t xml:space="preserve">=1\+1</);
  assert.ok(!xml.includes('<f>'));
  assert.ok(xml.includes('>a &lt; b &amp; c<'));
  assert.equal(xml.match(/x{100,}/)[0].length, 32767);
});

test('whole numbers are numbers and long columns stop at a readable width', () => {
  const xml = sheet([['Experiment', 'evidence'], ['2', 'q'.repeat(300)], ['007', '']]);
  assert.ok(xml.includes('<v>2</v>'));
  assert.ok(xml.includes('>007</t>'));
  assert.match(xml, /max="1" width="13".*max="2" width="60"/);
});
