#include "lab_internal.h"
#include <gmssl/mem.h>

int lab_sm2_generate(LAB_SESSION *s, unsigned slot)
{
    if (!lab_valid_slot(s, slot)) return LAB_ARG;
    if (s->sm2[slot].used) return LAB_EXISTS;
    if (sm2_key_generate(&s->sm2[slot].key) != 1) {
        gmssl_secure_clear(&s->sm2[slot].key, sizeof(s->sm2[slot].key));
        return LAB_CRYPTO;
    }
    s->sm2[slot].used = 1;
    return LAB_OK;
}

int lab_sm2_export_public(const LAB_SESSION *s, unsigned slot, uint8_t *out,
                          size_t cap, size_t *len)
{
    uint8_t *p = out;
    size_t need = 0, written = 0;
    if (!lab_valid_slot(s, slot) || !len) return LAB_ARG;
    if (!s->sm2[slot].used) return LAB_NO_KEY;
    if (sm2_public_key_info_to_der(&s->sm2[slot].key, NULL, &need) != 1) return LAB_CRYPTO;
    *len = need;
    if (!out || cap < need) return LAB_BUFFER;
    if (sm2_public_key_info_to_der(&s->sm2[slot].key, &p, &written) != 1 ||
        written != need) return LAB_CRYPTO;
    return LAB_OK;
}

int lab_sm2_destroy(LAB_SESSION *s, unsigned slot)
{
    if (!lab_valid_slot(s, slot)) return LAB_ARG;
    if (!s->sm2[slot].used) return LAB_NO_KEY;
    gmssl_secure_clear(&s->sm2[slot], sizeof(s->sm2[slot]));
    return LAB_OK;
}
