// A worker for workers.html: answers each message, and shows what its global scope has.
var count = 0;
function describe() {
  return [typeof document, typeof window, self === globalThis, self instanceof WorkerGlobalScope,
    location.pathname, name, typeof postMessage, typeof importScripts].join(' ');
}
onmessage = (e) => {
  count++;
  const d = e.data;
  if (d === 'describe') postMessage(describe());
  else if (d === 'throw') throw new RangeError('thrown in the worker');
  else if (d === 'later') setTimeout(() => postMessage('timer ' + count), 5);
  else if (d === 'close') { close(); postMessage('posted while closing'); }
  else if (d && d.port) { d.port.onmessage = (m) => d.port.postMessage('port got ' + m.data); }
  else postMessage({ echo: d, sameRealm: d instanceof Object, isArray: Array.isArray(d && d.list), date: d && d.when instanceof Date, count });
};
postMessage('started');
