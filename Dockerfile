# check=skip=FromPlatformFlagConstDisallowed
# hognose in a container: builds Rattle's compiler, then the browser, then keeps only the browser.
#
#     docker build --platform linux/amd64 -t hognose .
#     docker run --rm -it hognose https://news.ycombinator.com/
#     docker run --rm -p 127.0.0.1:5900:5900 -e HOGNOSE_VNC_PASSWORD=pick-one hognose gui https://example.com/
#
# Rattle needs x86-64 Linux with AVX2, and building its compiler needs 32 GiB of memory and takes
# hours; see "Docker" in README.md, which covers Macs.
#
# The base image, Bazelisk, Bazel, rustup and Rattle are pinned. Ubuntu's packages are not: apt
# checks their signatures. THIRD_PARTY.md says what was read of each.

FROM --platform=linux/amd64 ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS build

RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential ca-certificates curl git python3 \
 && rm -rf /var/lib/apt/lists/*

# Bazelisk 1.27.0 as `bazel`: it fetches the Bazel version each repository pins (9.3.1, both), and
# refuses one with another SHA-256.
ENV BAZELISK_VERIFY_SHA256=7f775b54bbec487efaf0f49ccda1d2ed02cd34f582edfdd6aeeec76e39ef585c
RUN curl -fsSL -o /usr/local/bin/bazel \
      https://github.com/bazelbuild/bazelisk/releases/download/v1.27.0/bazelisk-linux-amd64 \
 && echo "e1508323f347ad1465a887bc5d2bfb91cffc232d11e8e997b623227c6b32fb76  /usr/local/bin/bazel" | sha256sum -c \
 && chmod +x /usr/local/bin/bazel

# rustup 1.29.4, with no toolchain: AnTT's rust-toolchain.toml names the one it needs.
ENV PATH=/root/.cargo/bin:$PATH
RUN curl -fsSL -o /tmp/rustup-init \
      https://static.rust-lang.org/rustup/archive/1.29.4/x86_64-unknown-linux-gnu/rustup-init \
 && echo "dd881cd289f588cae10e098b675fe77e2dc66cba7246a2ef2381f33a0f363c13  /tmp/rustup-init" | sha256sum -c \
 && chmod +x /tmp/rustup-init \
 && /tmp/rustup-init -y --profile minimal --default-toolchain none \
 && rm /tmp/rustup-init

# Rattle, at the commit this project uses, and its compiler (the slow step).
ARG RATTLE_COMMIT=3237c1496bb7566637d2bacf51c67d8c984d4e56
WORKDIR /src
RUN git clone https://github.com/anthropics/rattle rattle && git -C rattle checkout "$RATTLE_COMMIT"
RUN cd rattle/antt && rustup target add x86_64-unknown-linux-musl
# Only build/rattle is needed afterwards; the bootstrap stages are about 7 GB.
RUN cd rattle/rattle && ./bootstrap.sh \
 && mv build/rattle /tmp/rattle && rm -rf build && mkdir build && mv /tmp/rattle build/rattle

# hognose beside it, so that ../rattle/rattle is Rattle's Bazel module. The first build checks
# Rattle's standard library and every proof in this project.
COPY . /src/hognose
WORKDIR /src/hognose
# Bazel's cache is dropped in the same step, so the layer stays small.
# The page engine is saved after its prelude (jsdom/src/snapshot.rt), so that pages start faster.
RUN bazel build -c opt //browse //gui //jspage && cp bazel-bin/browse/browse /browse && cp bazel-bin/gui/gui /gui \
 && bazel-bin/jspage/jspage --snapshot jsdom/engine/engine.wasm && cp jsdom/engine/engine.wasm.snap /engine.wasm.snap \
 && bazel shutdown && rm -rf /root/.cache/bazel

# The browsers are static binaries, with TLS and the roots they trust compiled in. The page
# engine (JavaScript) and the fonts are data files beside them.
FROM --platform=linux/amd64 ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09
COPY --from=build /browse /usr/local/bin/browse
COPY --from=build /gui /usr/local/bin/gui
COPY jsdom/engine/engine.wasm /usr/local/share/hognose/engine.wasm
COPY --from=build /engine.wasm.snap /usr/local/share/hognose/engine.wasm.snap
COPY third_party/dejavu /usr/local/share/hognose/fonts
COPY third_party/freefont/FreeSans.ttf third_party/freefont/FreeSerif.ttf /usr/local/share/hognose/fonts/
COPY third_party/freefont/LICENSE /usr/local/share/hognose/fonts/LICENSE.freefont
# WenQuanYi Zen Hei, for Chinese, Japanese and Korean (GPL 2 with the font embedding exception);
# Loma for Thai and Unifont for Khmer, Myanmar, Telugu and more (both GPL 2 with a font exception);
# Noto Color Emoji (OFL 1.1).
RUN apt-get update -q && apt-get install -y -q --no-install-recommends fonts-wqy-zenhei \
    fonts-tlwg-loma-otf fonts-unifont fonts-noto-color-emoji \
 && rm -rf /var/lib/apt/lists/*
ENV HOGNOSE_ENGINE=/usr/local/share/hognose/engine.wasm
# The graphical browser's VNC port (`gui`).
EXPOSE 5900
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh
ENV TERM=xterm-256color
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
