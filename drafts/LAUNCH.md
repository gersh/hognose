# Launch checklist

The files in `drafts/` aren't committed (`drafts/` is in `.gitignore`).

## 1. File the html5lib-tests issue

Post `html5lib-tests-issue.md` at https://github.com/html5lib/html5lib-tests/issues/new. Then put the
issue link in two places:

- the README's "Test results" section;
- `hn-post.md`, where it says `LINK`.

## 2. Publish the prebuilt binary (optional, recommended)

Many readers won't spend hours bootstrapping Rattle, but will try a binary.

- `html5tok-x86_64-linux` is the verified build of `main` at commit `9a8cc55`. It is static, needs Linux on
  an x86-64-v3 CPU (Haswell or later), and is 256 KB.
- Its SHA-256 is in `html5tok-x86_64-linux.sha256`. A rebuild here gave a byte-identical binary.

From a machine with `gh` logged in:

```bash
gh release create v0.1.0 drafts/html5tok-x86_64-linux drafts/html5tok-x86_64-linux.sha256 --repo gersh/hognose-tokenizer --title "v0.1.0" --notes "Verified build of html5tok for x86-64-v3 Linux (static). Built from 9a8cc55; see README for what is verified."
```

Then add one line under "Quick start" in the README: "Or download the prebuilt binary from Releases".

## 3. Post

- Title and first comment are in `hn-post.md`. Post the comment yourself, right after submitting.
- Weekday mornings, US time, are the usual advice.
- Be around for the first couple of hours to answer questions.
- Likely questions, and where the answers are:
  - "Isn't the cap a fuel counter?" There's no cap any more: the README's termination section.
  - "What's trusted?" The README's Assumptions section.
  - "Did an AI write this?" Yes, as the README says up front.
  - "Is it faster than X?" No. It's within 1.0–2.7× of html5ever's tokenizer.
