/* Drives the REAL ai_ui/src/motion.ts elapsed rule without a browser.

   The waiting indicator may only print a number it measured. This pins the rule at both ends:
   a short wait stays silent, a long one is minutes and seconds, and a non-number prints nothing
   rather than NaN. */
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const require = createRequire(path.join(root, 'ai_ui', 'package.json'));
const esbuild = require('esbuild');

const failures = [];
let checks = 0;
const check = (condition, message) => {
    checks += 1;
    if (!condition) failures.push(message);
};

const built = await esbuild.build({
    entryPoints: [path.join(root, 'ai_ui/src/motion.ts')],
    bundle: true,
    write: false,
    format: 'esm',
    platform: 'neutral',
    logLevel: 'silent',
});
const moduleUrl = 'data:text/javascript;base64,' + Buffer.from(built.outputFiles[0].text).toString('base64');
const { elapsedLabel } = await import(moduleUrl);

check(elapsedLabel(0) === '', 'a zero-second wait says nothing');
check(elapsedLabel(1) === '', 'a one-second wait is still quiet');
check(elapsedLabel(1.99) === '', 'a sub-two-second wait is quiet');
check(elapsedLabel(2) === '2s', 'two seconds is named');
check(elapsedLabel(2.9) === '2s', 'the number is whole seconds, not a fraction');
check(elapsedLabel(59) === '59s', 'under a minute stays in seconds');
check(elapsedLabel(60) === '1:00', 'a minute switches to m:ss');
check(elapsedLabel(65) === '1:05', 'the seconds part is padded');
check(elapsedLabel(3600) === '60:00', 'an hour is still a count of minutes');
check(elapsedLabel(-5) === '', 'a negative value cannot invent a wait');
check(elapsedLabel(Number.NaN) === '', 'a non-number cannot print NaN');
check(elapsedLabel(Number.POSITIVE_INFINITY) === '', 'an infinite value cannot print a sentence');

if (failures.length) {
    console.error(JSON.stringify({ ok: false, failures }, null, 2));
    process.exit(1);
}
console.log(JSON.stringify({ ok: true, checks }));
