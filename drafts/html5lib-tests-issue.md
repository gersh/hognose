**Title:** test3.test: eof-in-processing-instruction column doesn't follow the input length

Several `test3.test` cases that end inside a processing instruction expect the EOF error at column 4,
whatever the input's length:

| input | expected | end of input |
|---|---|---|
| `<?a` | col 4 | col 4 |
| `<?a a` | col 4 | col 6 |
| `<?Z Z?` | col 4 | col 7 |

(The same holds for the `a`, `b`, `y`, `z`, `A`, `B`, `Y`, `Z` variants; 16 cases in all.)

Following §13.2.5.73–76 for `<?a a`:
- the space ends the target, so the state reconsumes in "after processing instruction target", which
  ignores it;
- end of input then reaches "processing instruction data" via "anything else", which raises
  `eof-in-processing-instruction` at end of input, column 6.

Every other EOF error in the tokenizer tests is reported at end of input. For `<?a` the expected column 4
*is* end of input, which suggests the longer inputs were generated with the column of a shorter prefix.

Expected tokens (none) are fine in all 16 cases; only the error column is off. Found while testing a new
tokenizer against the suite at commit c5495c5.
