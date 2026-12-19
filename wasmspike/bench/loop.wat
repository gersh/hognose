;; Ten million turns of a loop of local, arithmetic, memory and branch instructions.
(module
  (memory 1)
  (func (export "run") (result i32) (local $i i32) (local $acc i32) (local $p i32)
    (local.set $i (i32.const 10000000))
    (block $done
      (loop $top
        (local.set $acc (i32.add (i32.mul (local.get $acc) (i32.const 31)) (local.get $i)))
        (local.set $p (i32.shl (i32.and (local.get $i) (i32.const 1023)) (i32.const 2)))
        (i32.store (local.get $p) (i32.xor (i32.load (local.get $p)) (local.get $acc)))
        (if (i32.lt_u (i32.and (local.get $acc) (i32.const 255)) (i32.const 128))
          (then (local.set $acc (i32.rotl (local.get $acc) (i32.const 5)))))
        (local.set $i (i32.sub (local.get $i) (i32.const 1)))
        (br_if $done (i32.eqz (local.get $i)))
        (br $top)))
    (i32.add (local.get $acc) (i32.load (i32.const 400)))))
