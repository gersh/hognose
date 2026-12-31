/* The JavaScript engine for pages: QuickJS-ng, with the DOM as host calls.
 *
 *     engine URL NODE:FILE...
 *
 * Runs the DOM prelude (dom.js, compiled in as bytecode), which asks the browser nothing, and
 * tells the browser it is READY: the browser may have saved the engine at that point once and
 * started this run from there, so the arguments are read afresh after it. Then it binds the
 * prelude to the page at URL, and runs each script FILE in order (NODE is
 * its script element, or -1), then fires DOMContentLoaded and load, then lives: it runs timers and
 * handles the browser's events, waiting for the browser in between. Every DOM operation is one
 * call of the imported function `dom.call`, answered by the browser (jsdom/src/lib.rt), which
 * owns the document. The engine holds no part of the document itself: a node is a number.
 *
 * console.log and friends write to standard output, uncaught errors to standard error.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <wasi/api.h>

#include "quickjs.h"

__attribute__((import_module("dom"), import_name("call")))
int64_t dom_call(int32_t op, int32_t a, int32_t b, int32_t c, const char *ptr, int32_t len);

/* Operation 0 copies the result of the last call (a string or a list) into memory. */
#define TAKE 0
/* Operation 36 waits for the browser: see main. */
#define WAIT 36
/* Operation 49: the prelude has run and nothing yet is the page's. */
#define READY 49

/* What a call returns when the browser has no room for what it would add (`room.rt`). */
#define FULL (-9)

extern const uint8_t qjsc_dom[];
extern const uint32_t qjsc_dom_size;

static int32_t to_i32(JSContext *ctx, JSValueConst v)
{
    int32_t x = 0;
    if (JS_IsUndefined(v) || JS_IsNull(v))
        return -1;
    JS_ToInt32(ctx, &x, v);
    return x;
}

/* Runs a call. Strings s1 and s2 (either may be missing) are sent together; with two strings
 * argument c is the length of the first. Returns the call's result, or sets *failed. */
static int64_t call(JSContext *ctx, int argc, JSValueConst *argv, int *failed)
{
    int32_t op = argc > 0 ? to_i32(ctx, argv[0]) : 0;
    int32_t a = argc > 1 ? to_i32(ctx, argv[1]) : -1;
    int32_t b = argc > 2 ? to_i32(ctx, argv[2]) : -1;
    int32_t c = argc > 3 ? to_i32(ctx, argv[3]) : -1;
    size_t n1 = 0, n2 = 0;
    const char *s1 = NULL, *s2 = NULL;
    char *buf = NULL;
    int64_t r;
    *failed = 0;
    if (argc > 4 && !JS_IsUndefined(argv[4])) {
        s1 = JS_ToCStringLen(ctx, &n1, argv[4]);
        if (!s1) {
            *failed = 1;
            return 0;
        }
    }
    if (argc > 5 && !JS_IsUndefined(argv[5])) {
        s2 = JS_ToCStringLen(ctx, &n2, argv[5]);
        if (!s2) {
            JS_FreeCString(ctx, s1);
            *failed = 1;
            return 0;
        }
    }
    if (s2) {
        buf = malloc(n1 + n2 + 1);
        if (!buf) {
            JS_FreeCString(ctx, s1);
            JS_FreeCString(ctx, s2);
            JS_ThrowOutOfMemory(ctx);
            *failed = 1;
            return 0;
        }
        memcpy(buf, s1 ? s1 : "", n1);
        memcpy(buf + n1, s2, n2);
        r = dom_call(op, a, b, (int32_t)n1, buf, (int32_t)(n1 + n2));
        free(buf);
    } else {
        r = dom_call(op, a, b, c, s1 ? s1 : "", (int32_t)n1);
    }
    JS_FreeCString(ctx, s1);
    JS_FreeCString(ctx, s2);
    if (r == FULL) {
        /* The browser has no room for what this would add to the page. The engine has memory
           still, so scripts may catch it (QuickJS-ng's own internal errors can't be caught). */
        JS_ThrowOutOfMemory(ctx);
        JS_ResetUncatchableError(ctx);
        *failed = 1;
        return 0;
    }
    return r;
}

/* __dom(op, a, b, c, s1, s2): a number (negative for "none" or an error code). */
static JSValue js_dom(JSContext *ctx, JSValueConst this_val, int argc, JSValueConst *argv)
{
    int failed;
    int64_t r = call(ctx, argc, argv, &failed);
    if (failed)
        return JS_EXCEPTION;
    return JS_NewFloat64(ctx, (double)r);
}

/* __doms(...): the call's result as a string, or null if it returned a negative number. */
static JSValue js_doms(JSContext *ctx, JSValueConst this_val, int argc, JSValueConst *argv)
{
    int failed;
    int64_t r = call(ctx, argc, argv, &failed);
    char *buf;
    JSValue s;
    if (failed)
        return JS_EXCEPTION;
    if (r < 0)
        return JS_NULL;
    if (r == 0)
        return JS_NewStringLen(ctx, "", 0);
    buf = malloc((size_t)r);
    if (!buf)
        return JS_ThrowOutOfMemory(ctx);
    dom_call(TAKE, 0, 0, 0, buf, (int32_t)r);
    s = JS_NewStringLen(ctx, buf, (size_t)r);
    free(buf);
    return s;
}

/* __doml(...): the call's result as an array of node numbers, or null. */
static JSValue js_doml(JSContext *ctx, JSValueConst this_val, int argc, JSValueConst *argv)
{
    int failed;
    int64_t r = call(ctx, argc, argv, &failed);
    uint32_t *ids;
    JSValue arr;
    int64_t i;
    if (failed)
        return JS_EXCEPTION;
    if (r < 0)
        return JS_NULL;
    arr = JS_NewArray(ctx);
    if (r == 0)
        return arr;
    ids = malloc((size_t)r * 4);
    if (!ids) {
        JS_FreeValue(ctx, arr);
        return JS_ThrowOutOfMemory(ctx);
    }
    dom_call(TAKE, 0, 0, 0, (const char *)ids, (int32_t)(r * 4));
    for (i = 0; i < r; i++)
        JS_SetPropertyUint32(ctx, arr, (uint32_t)i, JS_NewInt32(ctx, (int32_t)ids[i]));
    free(ids);
    return arr;
}

/* Realms for workers: each a context of its own in the page's runtime, with its own built-ins and
 * global object. The prelude makes the global a worker's (`workers.js`); objects pass between
 * realms as values do between frames, and messages are copied by the prelude. */
#define MAX_REALMS 64
static JSContext *realms[MAX_REALMS];
static JSValue realm_globals[MAX_REALMS];
static int nrealms;

/* __realm(): a new realm's global object, or null when there are too many. */
static JSValue js_realm(JSContext *ctx, JSValueConst this_val, int argc, JSValueConst *argv)
{
    JSContext *c;
    if (nrealms >= MAX_REALMS)
        return JS_NULL;
    c = JS_NewContext(JS_GetRuntime(ctx));
    if (!c)
        return JS_NULL;
    realms[nrealms] = c;
    realm_globals[nrealms] = JS_GetGlobalObject(c);
    return JS_DupValue(ctx, realm_globals[nrealms++]);
}

/* __evalIn(global, source, name): runs the script in the realm whose global object it is, and
 * throws what it throws; for a script that doesn't parse, returns the SyntaxError instead. */
static JSValue js_eval_in(JSContext *ctx, JSValueConst this_val, int argc, JSValueConst *argv)
{
    JSContext *c = NULL;
    const char *src, *name;
    size_t n;
    JSValue r;
    int i;
    if (argc < 3 || !JS_IsObject(argv[0]))
        return JS_ThrowTypeError(ctx, "__evalIn: no realm");
    for (i = 0; i < nrealms; i++)
        if (JS_VALUE_GET_PTR(realm_globals[i]) == JS_VALUE_GET_PTR(argv[0]))
            c = realms[i];
    if (!c)
        return JS_ThrowTypeError(ctx, "__evalIn: no realm");
    src = JS_ToCStringLen(ctx, &n, argv[1]);
    if (!src)
        return JS_EXCEPTION;
    name = JS_ToCString(ctx, argv[2]);
    if (!name) {
        JS_FreeCString(ctx, src);
        return JS_EXCEPTION;
    }
    r = JS_Eval(c, src, n, name, JS_EVAL_TYPE_GLOBAL | JS_EVAL_FLAG_COMPILE_ONLY);
    JS_FreeCString(ctx, src);
    JS_FreeCString(ctx, name);
    if (JS_IsException(r)) {
        /* A script that doesn't parse: its error, not thrown (HTML tells it from one thrown). */
        return JS_GetException(c);
    }
    r = JS_EvalFunction(c, r);
    if (JS_IsException(r))
        return JS_Throw(ctx, JS_GetException(c));
    JS_FreeValue(c, r);
    return JS_UNDEFINED;
}

/* __print(fd, string) */
static void drain(JSRuntime *rt);
/* __drain(): runs the queued promise jobs now (a microtask checkpoint, HTML "clean up after
 * running script"), for the prelude to call after a listener the browser itself called. */
static JSValue js_drain(JSContext *ctx, JSValueConst this_val, int argc, JSValueConst *argv)
{
    drain(JS_GetRuntime(ctx));
    return JS_UNDEFINED;
}

static JSValue js_print(JSContext *ctx, JSValueConst this_val, int argc, JSValueConst *argv)
{
    size_t n;
    const char *s;
    FILE *f = (argc > 0 && to_i32(ctx, argv[0]) == 2) ? stderr : stdout;
    if (argc < 2)
        return JS_UNDEFINED;
    s = JS_ToCStringLen(ctx, &n, argv[1]);
    if (!s)
        return JS_EXCEPTION;
    fwrite(s, 1, n, f);
    fputc('\n', f);
    JS_FreeCString(ctx, s);
    return JS_UNDEFINED;
}

/* __read(path): a file's contents as a string, or null. */
static char *slurp(const char *path, size_t *len)
{
    FILE *f = fopen(path, "rb");
    char *buf = NULL;
    size_t cap = 0, n = 0, got;
    if (!f)
        return NULL;
    for (;;) {
        if (n == cap) {
            char *nb;
            cap = cap ? cap * 2 : 65536;
            nb = realloc(buf, cap + 1);
            if (!nb) {
                free(buf);
                fclose(f);
                return NULL;
            }
            buf = nb;
        }
        got = fread(buf + n, 1, cap - n, f);
        if (got == 0)
            break;
        n += got;
    }
    fclose(f);
    buf[n] = 0;
    *len = n;
    return buf;
}

static void report(JSContext *ctx)
{
    JSValue e = JS_GetException(ctx);
    JSValue stack;
    const char *s = JS_ToCString(ctx, e);
    fprintf(stderr, "Uncaught %s\n", s ? s : "exception");
    JS_FreeCString(ctx, s);
    if (JS_IsObject(e)) {
        stack = JS_GetPropertyStr(ctx, e, "stack");
        if (JS_IsString(stack)) {
            s = JS_ToCString(ctx, stack);
            if (s && *s)
                fprintf(stderr, "%s", s);
            JS_FreeCString(ctx, s);
        }
        JS_FreeValue(ctx, stack);
    }
    JS_FreeValue(ctx, e);
}

/* Runs the jobs (promise reactions) that are queued. */
static void drain(JSRuntime *rt)
{
    JSContext *c;
    int r;
    for (;;) {
        r = JS_ExecutePendingJob(rt, &c);
        if (r == 0)
            break;
        if (r < 0)
            report(c);
    }
}

/* Calls the prelude's hook globalThis[name](arg). */
static void hook(JSContext *ctx, const char *name, JSValueConst arg)
{
    JSValue g = JS_GetGlobalObject(ctx);
    JSValue f = JS_GetPropertyStr(ctx, g, name);
    if (JS_IsFunction(ctx, f)) {
        JSValue r = JS_Call(ctx, f, g, 1, &arg);
        if (JS_IsException(r))
            report(ctx);
        JS_FreeValue(ctx, r);
    }
    JS_FreeValue(ctx, f);
    JS_FreeValue(ctx, g);
}

/* Calls globalThis[name](arg) and returns its result (undefined if there is no such function). */
static JSValue global_call(JSContext *ctx, const char *name, JSValue arg)
{
    JSValue g = JS_GetGlobalObject(ctx);
    JSValue f = JS_GetPropertyStr(ctx, g, name);
    JSValue r = JS_UNDEFINED;
    if (JS_IsFunction(ctx, f)) {
        r = JS_Call(ctx, f, g, 1, &arg);
        if (JS_IsException(r)) {
            report(ctx);
            r = JS_UNDEFINED;
        }
    }
    JS_FreeValue(ctx, arg);
    JS_FreeValue(ctx, f);
    JS_FreeValue(ctx, g);
    return r;
}

static int global_bool(JSContext *ctx, const char *name)
{
    JSValue r = global_call(ctx, name, JS_UNDEFINED);
    int b = JS_ToBool(ctx, r);
    JS_FreeValue(ctx, r);
    return b;
}

static int32_t global_int(JSContext *ctx, const char *name)
{
    JSValue r = global_call(ctx, name, JS_UNDEFINED);
    int32_t x = -1;
    if (JS_IsNumber(r))
        JS_ToInt32(ctx, &x, r);
    JS_FreeValue(ctx, r);
    return x;
}

/* The program's arguments, read from WASI now rather than as libc read them at the start. */
static char **fresh_args(int *argc)
{
    __wasi_size_t n, size;
    char **v, *buf;
    if (__wasi_args_sizes_get(&n, &size) != 0)
        return NULL;
    v = calloc(n + 1, sizeof(char *));
    buf = malloc(size ? size : 1);
    if (!v || !buf || __wasi_args_get((uint8_t **)v, (uint8_t *)buf) != 0)
        return NULL;
    *argc = (int)n;
    return v;
}

int main(int argc, char **argv)
{
    JSRuntime *rt = JS_NewRuntime();
    JSContext *ctx;
    JSValue g, fn, r;
    int i;
    if (!rt)
        return 1;
    JS_SetMemoryLimit(rt, (size_t)352 << 20);
    JS_SetMaxStackSize(rt, (size_t)1 << 20);
    ctx = JS_NewContext(rt);
    if (!ctx)
        return 1;
    g = JS_GetGlobalObject(ctx);
    JS_SetPropertyStr(ctx, g, "__dom", JS_NewCFunction(ctx, js_dom, "__dom", 6));
    JS_SetPropertyStr(ctx, g, "__doms", JS_NewCFunction(ctx, js_doms, "__doms", 6));
    JS_SetPropertyStr(ctx, g, "__doml", JS_NewCFunction(ctx, js_doml, "__doml", 6));
    JS_SetPropertyStr(ctx, g, "__print", JS_NewCFunction(ctx, js_print, "__print", 2));
    JS_SetPropertyStr(ctx, g, "__drain", JS_NewCFunction(ctx, js_drain, "__drain", 0));
    JS_SetPropertyStr(ctx, g, "__realm", JS_NewCFunction(ctx, js_realm, "__realm", 0));
    JS_SetPropertyStr(ctx, g, "__evalIn", JS_NewCFunction(ctx, js_eval_in, "__evalIn", 3));
    JS_FreeValue(ctx, g);

    fn = JS_ReadObject(ctx, qjsc_dom, qjsc_dom_size, JS_READ_OBJ_BYTECODE);
    if (JS_IsException(fn)) {
        report(ctx);
        return 1;
    }
    r = JS_EvalFunction(ctx, fn);
    if (JS_IsException(r)) {
        report(ctx);
        return 1;
    }
    JS_FreeValue(ctx, r);

    dom_call(READY, 0, 0, 0, "", 0);
    argv = fresh_args(&argc);
    if (!argv)
        return 1;
    r = global_call(ctx, "__bind", JS_NewString(ctx, argc > 1 ? argv[1] : "about:blank"));
    JS_FreeValue(ctx, r);
    drain(rt);

    for (i = 2; i < argc; i++) {
        size_t len;
        char *path = strchr(argv[i], ':');
        char *src;
        JSValue n;
        if (!path)
            continue;
        *path++ = 0;
        src = slurp(path, &len);
        if (!src) {
            fprintf(stderr, "can't read %s\n", path);
            continue;
        }
        n = JS_NewInt32(ctx, atoi(argv[i]));
        hook(ctx, "__before_script", n);
        r = JS_Eval(ctx, src, len, path, JS_EVAL_TYPE_GLOBAL);
        free(src);
        if (JS_IsException(r))
            report(ctx);
        JS_FreeValue(ctx, r);
        drain(rt);
        hook(ctx, "__after_script", n);
    }
    hook(ctx, "__loaded", JS_UNDEFINED);
    drain(rt);
    /* The page's life: run every timer that is due, one at a time, with promise jobs between
     * them; then tell the browser when the next one is due and wait. The browser answers with
     * the time (milliseconds since the page started), or -1 to end the page; then come the
     * events that happened meanwhile (clicks, typing, responses), one at a time. */
    for (;;) {
        int64_t t;
        int32_t due;
        while (global_bool(ctx, "__timer"))
            drain(rt);
        due = global_int(ctx, "__due");
        fflush(stdout);
        fflush(stderr);
        t = dom_call(WAIT, due, 0, 0, "", 0);
        if (t < 0)
            break;
        global_call(ctx, "__wake", JS_NewFloat64(ctx, (double)t));
        drain(rt);
        while (global_bool(ctx, "__event"))
            drain(rt);
    }
    fflush(stdout);
    fflush(stderr);
    return 0;
}
