/* Checks that x86_64 code here can use what Rattle's compiler emits (x86-64-v3: AVX2, BMI1,
 * BMI2, LZCNT, POPCNT), by running one instruction of each and checking its result. On an arm64
 * VM, init runs it to choose between Rosetta and QEMU; a processor or translator without them
 * kills it with SIGILL. Built static for x86_64; outside what is proved, like init. */
#include <stdint.h>

int main(void) {
    uint64_t x = 0xF0, r;
    __asm__ volatile("andn %2, %1, %0" : "=r"(r) : "r"(x), "r"((uint64_t)0xFF));   /* BMI1 */
    if (r != 0x0F) return 1;
    __asm__ volatile("shlx %2, %1, %0" : "=r"(r) : "r"(x), "r"((uint64_t)4));      /* BMI2 */
    if (r != 0xF00) return 2;
    __asm__ volatile("lzcnt %1, %0" : "=r"(r) : "r"(x));                            /* LZCNT */
    if (r != 56) return 3;
    __asm__ volatile("popcnt %1, %0" : "=r"(r) : "r"(x));                           /* POPCNT */
    if (r != 4) return 4;
    uint8_t out[32];
    uint32_t b = 7;
    __asm__ volatile("vmovd %1, %%xmm0\n\tvpbroadcastb %%xmm0, %%ymm1\n\t"           /* AVX2 */
                     "vpaddb %%ymm1, %%ymm1, %%ymm1\n\tvmovdqu %%ymm1, %0\n\tvzeroupper"
                     : "=m"(out) : "r"(b) : "xmm0", "xmm1");
    for (int i = 0; i < 32; i++) if (out[i] != 14) return 5;
    return 0;
}
