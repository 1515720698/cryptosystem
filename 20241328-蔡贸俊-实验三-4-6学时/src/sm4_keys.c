#include "lab_internal.h"
#include <gmssl/mem.h>
#include <gmssl/rand.h>
#include <string.h>

int lab_sm4_generate(LAB_SESSION *s, unsigned slot)
{
    if (!lab_valid_slot(s, slot)) return LAB_ARG;
    if (s->sm4[slot].used) return LAB_EXISTS;
    if (rand_bytes(s->sm4[slot].key, LAB_SM4_KEY_SIZE) != 1) {
        gmssl_secure_clear(s->sm4[slot].key, LAB_SM4_KEY_SIZE);
        return LAB_CRYPTO;
    }
    s->sm4[slot].used = 1;
    return LAB_OK;
}

int lab_sm4_import(LAB_SESSION *s, unsigned slot, const uint8_t *key, size_t len)
{
    if (!lab_valid_slot(s, slot) || !key || len != LAB_SM4_KEY_SIZE) return LAB_ARG;
    if (s->sm4[slot].used) return LAB_EXISTS;
    memcpy(s->sm4[slot].key, key, LAB_SM4_KEY_SIZE);
    s->sm4[slot].used = 1;
    return LAB_OK;
}

int lab_sm4_destroy(LAB_SESSION *s, unsigned slot)
{
    if (!lab_valid_slot(s, slot)) return LAB_ARG;
    if (!s->sm4[slot].used) return LAB_NO_KEY;
    gmssl_secure_clear(&s->sm4[slot], sizeof(s->sm4[slot]));
    return LAB_OK;
}
