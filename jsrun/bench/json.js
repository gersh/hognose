const records = [];
for (let i = 0; i < 5000; i++) records.push({ id: i, name: 'item ' + i, tags: ['a', 'b', 'c'], price: i * 1.25, ok: i % 3 == 0 });
const text = JSON.stringify(records);
const back = JSON.parse(text);
console.log(text.length, back.length, back[4999].name);
