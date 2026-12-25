// Loaded by framescripts.doc: its top-level names become the frame window's.
var counter = 0, label = "lib",
    other = { list: [1, 2] };
function bump() { counter++; return counter + ':' + document.title; }
const re = /[}{]/g, tpl = `x ${ { a: 1 }.a } y`;
