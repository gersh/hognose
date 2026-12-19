let s = '';
for (let i = 0; i < 1000; i++) s += 'The quick brown fox ' + i + ' jumps; ';
const out = s.replace(/(\w+) (\d+)/g, (m, w, d) => d + ':' + w.toUpperCase());
console.log(s.length, out.length, out.slice(0, 40));
