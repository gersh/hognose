;; An engine that asks about the page (op 48, the page's policy) before it says it is READY
;; (op 49): the browser stops it there, so what an engine has done by READY never depends on
;; the page, and saving it there (jsdom/src/snapshot.rt) is the same for every page.
(module
  (import "dom" "call" (func $call (param i32 i32 i32 i32 i32 i32) (result i64)))
  (memory (export "memory") 1)
  (func (export "_start")
    (drop (call $call (i32.const 48) (i32.const 0) (i32.const 0) (i32.const 0) (i32.const 0) (i32.const 0)))
    (drop (call $call (i32.const 49) (i32.const 0) (i32.const 0) (i32.const 0) (i32.const 0) (i32.const 0)))))
