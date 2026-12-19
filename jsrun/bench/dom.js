const nodes = [];
for (let i = 0; i < 2000; i++) nodes.push({ tag: i % 5 ? 'li' : 'p', cls: 'c' + (i % 7), text: 'Item number ' + i, children: [] });
const html = nodes.filter(n => n.cls !== 'c3').map(n => '<' + n.tag + ' class="' + n.cls + '">' + n.text + '</' + n.tag + '>').join('\n');
console.log(nodes.length, html.length);
