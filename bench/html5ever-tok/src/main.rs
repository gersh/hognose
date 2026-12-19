//! Baseline for the benchmark: html5ever's tokenizer alone (no tree builder), reading stdin and writing
//! one short line per token to stdout, like html5tok does.

use std::cell::RefCell;
use std::io::{Read, Write};

use html5ever::tendril::StrTendril;
use html5ever::tokenizer::{
    BufferQueue, Tag, TagKind, Token, TokenSink, TokenSinkResult, Tokenizer, TokenizerOpts,
};

struct Sink {
    out: RefCell<Vec<u8>>,
    /// Hex-encode strings, in html5tok's format, for the differential test.
    hex: bool,
}

fn put(out: &mut Vec<u8>, hex: bool, bytes: &[u8]) {
    if !hex {
        out.extend_from_slice(bytes);
    } else if bytes.is_empty() {
        out.push(b'-');
    } else {
        for b in bytes {
            out.extend_from_slice(format!("{b:02x}").as_bytes());
        }
    }
}

impl TokenSink for Sink {
    type Handle = ();

    fn process_token(&self, token: Token, _line: u64) -> TokenSinkResult<()> {
        let mut out = self.out.borrow_mut();
        match token {
            Token::TagToken(Tag { kind, name, attrs, .. }) => {
                out.extend_from_slice(if kind == TagKind::StartTag { b"S " } else { b"E " });
                put(&mut out, self.hex, name.as_bytes());
                out.push(b'\n');
                if kind == TagKind::StartTag {
                    for a in attrs {
                        out.extend_from_slice(b"A ");
                        put(&mut out, self.hex, a.name.local.as_bytes());
                        out.push(b' ');
                        put(&mut out, self.hex, a.value.as_bytes());
                        out.push(b'\n');
                    }
                }
            }
            Token::CharacterTokens(s) => {
                out.extend_from_slice(b"C ");
                put(&mut out, self.hex, s.as_bytes());
                out.push(b'\n');
            }
            Token::CommentToken(s) => {
                out.extend_from_slice(b"M ");
                put(&mut out, self.hex, s.as_bytes());
                out.push(b'\n');
            }
            Token::DoctypeToken(d) => {
                out.extend_from_slice(b"D ");
                match &d.name {
                    Some(n) => put(&mut out, self.hex, n.as_bytes()),
                    None => out.push(b'~'),
                }
                out.push(b'\n');
            }
            Token::NullCharacterToken => out.extend_from_slice(if self.hex { b"C 00\n" } else { b"C \0\n" }),
            Token::ParseError(_) => out.extend_from_slice(b"!\n"),
            Token::EOFToken => {}
        }
        TokenSinkResult::Continue
    }
}

fn main() {
    let mut input = Vec::new();
    std::io::stdin().read_to_end(&mut input).unwrap();
    let text = String::from_utf8_lossy(&input).into_owned();
    // exact_errors makes it describe every parse error, as html5tok does. The argument "fast" turns it
    // off; "hex" prints strings hex-encoded, in html5tok's format, for tests/differential.py.
    let mode = std::env::args().nth(1);
    let exact_errors = mode.as_deref() != Some("fast");
    let hex = mode.as_deref() == Some("hex");
    let opts = TokenizerOpts { exact_errors, ..Default::default() };
    let sink = Sink { out: RefCell::new(Vec::new()), hex };
    let tokenizer = Tokenizer::new(sink, opts);
    let queue = BufferQueue::default();
    queue.push_back(StrTendril::from(text));
    let _ = tokenizer.feed(&queue);
    tokenizer.end();
    std::io::stdout().write_all(&tokenizer.sink.out.borrow()).unwrap();
}
