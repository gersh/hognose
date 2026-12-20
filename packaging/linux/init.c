/* The VM's first process, for the macOS app (and the boot test). Built static for the VM's own
 * architecture, while everything after it is x86_64, the only target Rattle has:
 *
 *   - mounts /dev, /proc, /sys, /tmp and /run;
 *   - on an arm64 VM, registers a translator for x86_64 executables with binfmt_misc: Rosetta
 *     (virtiofs tag `rosetta`, which the app shares) if it can run x86-64-v3 code, else the
 *     QEMU user-mode emulator in the initramfs (see choose_translator);
 *   - checks with the probe that x86_64 code has x86-64-v3, and says on the console if not;
 *   - sets the clock from `hognose.time=SECONDS` (the VM has no clock the host keeps right, and
 *     https certificates need the date);
 *   - runs /usr/local/bin/hognose-boot with /bin/sh, and powers off if that fails.
 *
 * It is not part of what is proved: like the kernel and the VNC viewer, it is outside the
 * browser. It reads only the kernel command line, which the app writes. */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <unistd.h>

#define PROBE "/usr/local/libexec/hognose-probe"
#define QEMU "/usr/local/libexec/qemu-x86_64"
/* QEMU emulates an old processor unless told otherwise; Rosetta ignores this. */
#define QEMU_CPU "QEMU_CPU=max"

static void say(const char *s) {
    if (write(2, s, strlen(s)) < 0) { /* nothing to do */ }
}

static void fail(const char *what) {
    say("hognose init: ");
    say(what);
    say(": ");
    say(strerror(errno));
    say("\n");
}

/* The value of `name=` on the kernel command line, copied into out, or 0 if it isn't there. */
static int param(const char *cmdline, const char *name, char *out, size_t size) {
    size_t n = strlen(name);
    const char *p = cmdline;
    while (*p) {
        while (*p == ' ' || *p == '\n') p++;
        if (strncmp(p, name, n) == 0 && p[n] == '=') {
            p += n + 1;
            size_t k = 0;
            while (*p && *p != ' ' && *p != '\n' && k + 1 < size) out[k++] = *p++;
            out[k] = 0;
            return 1;
        }
        while (*p && *p != ' ' && *p != '\n') p++;
    }
    return 0;
}

#if defined(__aarch64__)
static void write_file(const char *path, const char *text, size_t len) {
    int fd = open(path, O_WRONLY);
    if (fd < 0) { fail(path); return; }
    if (write(fd, text, len) != (ssize_t)len) fail(path);
    close(fd);
}
#endif

/* Whether x86_64 code here has x86-64-v3: the probe exits 0 only if it does. */
static int probe(void) {
    pid_t pid = fork();
    if (pid < 0) return 0;
    if (pid == 0) {
        char *argv[] = { PROBE, 0 };
        char *envp[] = { QEMU_CPU, 0 };
        execve(PROBE, argv, envp);
        _exit(127);
    }
    int status = 0;
    if (waitpid(pid, &status, 0) != pid) return 0;
    return WIFEXITED(status) && WEXITSTATUS(status) == 0;
}

#if defined(__aarch64__)
/* x86_64 ELF executables (and shared objects), by their header's first 20 bytes. */
static const char MAGIC[] = "\\x7fELF\\x02\\x01\\x01\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x02\\x00\\x3e\\x00";
static const char MASK[] = "\\xff\\xff\\xff\\xff\\xff\\xfe\\xfe\\x00\\xff\\xff\\xff\\xff\\xff\\xff\\xff\\xff\\xfe\\xff\\xff\\xff";

static int register_x86_64(const char *interpreter) {
    char rule[512];
    int n = snprintf(rule, sizeof rule, ":x86_64:M::%s:%s:%s:CF", MAGIC, MASK, interpreter);
    if (n <= 0 || (size_t)n >= sizeof rule) { say("hognose init: interpreter path too long\n"); return 0; }
    int fd = open("/proc/sys/fs/binfmt_misc/register", O_WRONLY);
    if (fd < 0) { fail("binfmt_misc"); return 0; }
    int ok = write(fd, rule, (size_t)n) == (ssize_t)n;
    if (!ok) fail("register x86_64");
    close(fd);
    return ok;
}

static void unregister_x86_64(void) {
    write_file("/proc/sys/fs/binfmt_misc/x86_64", "-1", 2);
}

/* Runs x86_64 programs with Rosetta, as Apple documents, if the app shares it and it can run
 * x86-64-v3 code (older Rosetta has no AVX2), else with QEMU's user-mode emulator, which the
 * initramfs carries, more slowly. `hognose.emulator=PATH` names one to use instead. */
static void choose_translator(const char *cmdline) {
    char value[1024];
    if (mount("binfmt_misc", "/proc/sys/fs/binfmt_misc", "binfmt_misc", 0, 0)) fail("mount binfmt_misc");
    if (param(cmdline, "hognose.emulator", value, sizeof value)) {
        if (register_x86_64(value) && probe()) { say("HOGNOSE-X86 emulator\n"); return; }
        say("HOGNOSE-ERROR the emulator cannot run x86-64-v3 code\n");
        return;
    }
    mkdir("/run/rosetta", 0755);
    if (mount("rosetta", "/run/rosetta", "virtiofs", MS_RDONLY, 0) == 0) {
        if (register_x86_64("/run/rosetta/rosetta") && probe()) { say("HOGNOSE-X86 rosetta\n"); return; }
        unregister_x86_64();
        say("hognose init: Rosetta cannot run x86-64-v3 code here, so using QEMU, which is slower\n");
    } else {
        say("hognose init: no Rosetta share, so using QEMU, which is slower\n");
    }
    if (register_x86_64(QEMU) && probe()) { say("HOGNOSE-X86 qemu\n"); return; }
    say("HOGNOSE-ERROR no way to run x86-64-v3 code\n");
}
#endif

int main(void) {
    mkdir("/dev", 0755);
    mkdir("/proc", 0755);
    mkdir("/sys", 0755);
    mkdir("/tmp", 01777);
    mkdir("/run", 0755);
    if (mount("devtmpfs", "/dev", "devtmpfs", 0, 0) && errno != EBUSY) fail("mount /dev");
    if (mount("proc", "/proc", "proc", 0, 0)) fail("mount /proc");
    if (mount("sysfs", "/sys", "sysfs", 0, 0)) fail("mount /sys");
    if (mount("tmpfs", "/tmp", "tmpfs", 0, "mode=1777")) fail("mount /tmp");
    if (mount("tmpfs", "/run", "tmpfs", 0, "mode=0755")) fail("mount /run");
    mkdir("/dev/pts", 0755);
    mount("devpts", "/dev/pts", "devpts", 0, 0);

    char cmdline[4096] = {0};
    int fd = open("/proc/cmdline", O_RDONLY);
    if (fd >= 0) {
        ssize_t got = read(fd, cmdline, sizeof cmdline - 1);
        if (got > 0) cmdline[got] = 0;
        close(fd);
    }

    char value[1024];
    if (param(cmdline, "hognose.time", value, sizeof value)) {
        struct timeval tv = { .tv_sec = strtoll(value, 0, 10), .tv_usec = 0 };
        if (settimeofday(&tv, 0)) fail("settimeofday");
    }

#if defined(__aarch64__)
    choose_translator(cmdline);
#else
    if (probe()) say("HOGNOSE-X86 native\n");
    else say("HOGNOSE-ERROR this processor lacks x86-64-v3 (AVX2), which Rattle's code needs\n");
#endif

    char *argv[] = { "/bin/sh", "/usr/local/bin/hognose-boot", 0 };
    char *envp[] = { "PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin", "HOME=/root", "TERM=linux", QEMU_CPU, 0 };
    execve(argv[0], argv, envp);
    fail("run /usr/local/bin/hognose-boot");
    sync();
    reboot(RB_POWER_OFF);
    for (;;) pause();
}
