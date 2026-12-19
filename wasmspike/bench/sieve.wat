;; Primes below two million, by the sieve of Eratosthenes, a word per number.
(module
  (memory 123)
  (func (export "run") (result i32) (local $i i32) (local $j i32) (local $n i32) (local $count i32)
    (local.set $n (i32.const 2000000))
    (local.set $i (i32.const 2))
    (block $out
      (loop $outer
        (br_if $out (i32.ge_u (local.get $i) (local.get $n)))
        (if (i32.eqz (i32.load (i32.shl (local.get $i) (i32.const 2))))
          (then
            (local.set $count (i32.add (local.get $count) (i32.const 1)))
            (local.set $j (i32.add (local.get $i) (local.get $i)))
            (block $d (loop $inner
              (br_if $d (i32.ge_u (local.get $j) (local.get $n)))
              (i32.store (i32.shl (local.get $j) (i32.const 2)) (i32.const 1))
              (local.set $j (i32.add (local.get $j) (local.get $i)))
              (br $inner)))))
        (local.set $i (i32.add (local.get $i) (i32.const 1)))
        (br $outer)))
    (local.get $count)))
