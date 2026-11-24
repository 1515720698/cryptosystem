#include "lab_internal.h"
#include <gmssl/mem.h>
#include <gmssl/rand.h>
#include <stdlib.h>

LAB_SESSION *lab_open(void)
{
    return calloc(1, sizeof(LAB_SESSION));
}

void lab_close(LAB_SESSION *s)
{
    if (!s) return;
    gmssl_secure_clear(s, sizeof(*s));
    free(s);
}

int lab_random(const LAB_SESSION *s, uint8_t *out, size_t len)
{
    if (!s || !out || !len || len > RAND_BYTES_MAX_SIZE) return LAB_ARG;
    if (rand_bytes(out, len) != 1) {
        gmssl_secure_clear(out, len);
        return LAB_CRYPTO;
    }
    return LAB_OK;
}
