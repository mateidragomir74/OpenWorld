// How long does the standard surge (front 224 -> 560, back 606 -> 472) take with a given rush factor and transfer time?
import { Crowd } from '../src/crowd.js';
const rush = Number(process.argv[2] || 1), tt = Number(process.argv[3] || 6);
const c = new Crowd({ seed: 7 });
c.step(); c.reset(7, { ...c.params, front: 224, back: 606, total: 1294, transferTime: tt, rush });
const B1 = Number(process.argv[4] || 472);
c.set({ front: 560, back: B1 });
const rows = [];
for (let i = 0; i < 30 * 30; i++) { c.step(); if (i % 60 === 59) rows.push(((i + 1) / 30) + ':' + c.countsInPolygons()[1]); }
console.log('rush', rush, 'tt', tt, rows.join(' '));
