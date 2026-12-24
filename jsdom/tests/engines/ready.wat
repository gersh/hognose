;; The same calls the other way round: READY (op 49), then the page's policy (op 48). It runs.
(module
  (import "dom" "call" (func $call (param i32 i32 i32 i32 i32 i32) (result i64)))
  (memory (export "memory") 1)
  (func (export "_start")
    (drop (call $call (i32.const 49) (i32.const 0) (i32.const 0) (i32.const 0) (i32.const 0) (i32.const 0)))
    (drop (call $call (i32.const 48) (i32.const 0) (i32.const 0) (i32.const 0) (i32.const 0) (i32.const 0)))))
