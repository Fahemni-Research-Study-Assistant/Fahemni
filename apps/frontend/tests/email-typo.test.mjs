import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

const exports = {};
vm.runInNewContext(ts.transpileModule(fs.readFileSync(new URL('../components/account/emailTypo.ts', import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText, { exports });

test('a slip in a common email provider is noticed, and real addresses are left alone', () => {
  const cases = {
    'a@gmial.com': 'a@gmail.com', 'a@gmai.com': 'a@gmail.com', 'a@gmaill.com': 'a@gmail.com', 'a@gmail.co': 'a@gmail.com',
    'A.b@GNAIL.com': 'A.b@gmail.com', 'a@hotmial.com': 'a@hotmail.com', 'a@yaho.com': 'a@yahoo.com', 'a@outlok.com': 'a@outlook.com',
    'a@gmail.com': null, 'a@Gmail.com ': null, 'a@mail.com': null, 'a@ymail.com': null, 'a@university.edu.eg': null, 'a@yahoo.fr': null, 'gmial.com': null, '': null,
  };
  for (const [typed, meant] of Object.entries(cases)) assert.equal(exports.meantEmail(typed), meant, typed);
});
