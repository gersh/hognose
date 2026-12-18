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
}

impl TokenSink for Sink {
    type Handle = ();

    fn process_token(&self, token: Token, _line: u64) -> TokenSinkResult<()> {
        let mut out = self.out.borrow_mut();
        match token {
            Token::TagToken(Tag { kind, name, attrs, .. }) => {
                out.push(if kind == TagKind::StartTag { b'S' } else { b'E' });
                out.extend_from_slice(name.as_bytes());
                out.push(b'\n');
                for a in attrs {
                    out.push(b'A');
                    out.extend_from_slice(a.name.local.as_bytes());
                    out.push(b' ');
                    out.extend_from_slice(a.value.as_bytes());
                    out.push(b'\n');
                }
            }
            Token::CharacterTokens(s) => {
                out.push(b'C');
                out.extend_from_slice(s.as_bytes());
                out.push(b'\n');
            }
            Token::CommentToken(s) => {
                out.push(b'M');
                out.extend_from_slice(s.as_bytes());
                out.push(b'\n');
            }
            Token::DoctypeToken(_) => out.extend_from_slice(b"D\n"),
            Token::NullCharacterToken => out.extend_from_slice(b"C\0\n"),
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
    let sink = Sink { out: RefCell::new(Vec::new()) };
    // exact_errors makes it describe every parse error, as html5tok does; the second argument "fast"
    // turns it off.
    let exact_errors = std::env::args().nth(1).as_deref() != Some("fast");
    let opts = TokenizerOpts { exact_errors, ..Default::default() };
    let tokenizer = Tokenizer::new(sink, opts);
    let queue = BufferQueue::default();
    queue.push_back(StrTendril::from(text));
    let _ = tokenizer.feed(&queue);
    tokenizer.end();
    std::io::stdout().write_all(&tokenizer.sink.out.borrow()).unwrap();
}
