"""Native code for Wasm modules: a repository of the Rattle crates that `translate.py` writes for each one.

In MODULE.bazel, `native.module(name = "engine", wasm = "//jsdom:engine/engine.wasm")` makes the repository
`@engine_native`, whose crate `//engine` has `engine::Translated`, the module's functions for `wasm::native::run`.
Bazel writes the crates when a build first needs them, and again when the module or the translator changes, so they
can't be older than either. They are proved as they are built, as any crate is. The large ones reserve so much memory
that Bazel proves one or two at once on a machine with 16 GB.
"""

def _native_repository_impl(ctx):
    # All that the crates are made from: Bazel records only what is watched, and would keep crates of an older module.
    for file in [ctx.attr.wasm, ctx.attr._cost, ctx.attr._exact, ctx.attr._reader, ctx.attr._translate]:
        ctx.watch(file)
    command = ["python3", "-B", ctx.path(ctx.attr._translate), ctx.path(ctx.attr.wasm), ctx.path("."), "--name", ctx.attr.crate]
    command += ["--bytes", str(ctx.attr.bytes)] if ctx.attr.bytes else []
    done = ctx.execute(command, timeout = 1200)
    if done.return_code != 0:
        fail("%s can't be translated: %s" % (ctx.attr.wasm, done.stderr))
    ctx.file("BUILD.bazel", "")
    return ctx.repo_metadata(reproducible = True)

_native_repository = repository_rule(
    implementation = _native_repository_impl,
    attrs = {
        "bytes": attr.int(doc = "About how much Wasm goes in each crate, or 0 for the translator's default."),
        "crate": attr.string(doc = "The crate's name, and with a number after it that of each part."),
        "wasm": attr.label(doc = "The module."),
        "_cost": attr.label(default = "//wasm/aot:cost.py"),
        "_exact": attr.label(default = "//wasm/aot:exact.py"),
        "_reader": attr.label(default = "//wasm/aot:reader.py"),
        "_translate": attr.label(default = "//wasm/aot:translate.py"),
    },
)

def _native_impl(ctx):
    for module in ctx.modules:
        for tag in module.tags.module:
            _native_repository(name = tag.name + "_native", crate = tag.name, wasm = tag.wasm, bytes = tag.bytes)
    return ctx.extension_metadata(reproducible = True)

native = module_extension(
    implementation = _native_impl,
    tag_classes = {
        "module": tag_class(attrs = {
            "bytes": attr.int(),
            "name": attr.string(mandatory = True),
            "wasm": attr.label(mandatory = True),
        }),
    },
)
