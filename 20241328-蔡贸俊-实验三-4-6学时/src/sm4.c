#include "lab_internal.h"
#include <gmssl/mem.h>
#include <gmssl/sm4.h>
#include <string.h>

_Static_assert(LAB_SM4_IV_SIZE == SM4_BLOCK_SIZE, "block size mismatch");

int lab_sm4_encrypt(const LAB_SESSION *s, unsigned slot,
                    const uint8_t iv[LAB_SM4_IV_SIZE], const uint8_t *in,
                    size_t n, uint8_t *out, size_t cap, size_t *len)
{
    SM4_KEY key;
    size_t written = 0;
    static const uint8_t empty = 0;
    if (!lab_valid_slot(s, slot) || !iv || (!in && n) || !out || !len ||
        n > LAB_SM4_MAX_INPUT) return LAB_ARG;
    *len = 0;
    if (!s->sm4[slot].used) return LAB_NO_KEY;
    size_t need = n - n % SM4_BLOCK_SIZE + SM4_BLOCK_SIZE;
    if (cap < need) return LAB_BUFFER;
    sm4_set_encrypt_key(&key, s->sm4[slot].key);
    int rc = sm4_cbc_padding_encrypt(&key, iv, in ? in : &empty, n, out, &written);
    gmssl_secure_clear(&key, sizeof(key));
    if (rc != 1 || written != need) return LAB_CRYPTO;
    *len = written;
    return LAB_OK;
}

int lab_sm4_decrypt(const LAB_SESSION *s, unsigned slot,
                    const uint8_t iv[LAB_SM4_IV_SIZE], const uint8_t *in,
                    size_t n, uint8_t *out, size_t cap, size_t *len)
{
    SM4_KEY key;
    uint8_t tmp[LAB_SM4_MAX_INPUT + SM4_BLOCK_SIZE];
    size_t written = 0;
    if (!lab_valid_slot(s, slot) || !iv || !in || !out || !len || !n ||
        n % SM4_BLOCK_SIZE || n > sizeof(tmp)) return LAB_ARG;
    *len = 0;
    if (!s->sm4[slot].used) return LAB_NO_KEY;
    sm4_set_decrypt_key(&key, s->sm4[slot].key);
    int result = sm4_cbc_padding_decrypt(&key, iv, in, n, tmp, &written);
    gmssl_secure_clear(&key, sizeof(key));
    int rc = LAB_CRYPTO;
    if (result == 1 && written <= LAB_SM4_MAX_INPUT) {
        if (cap < written) rc = LAB_BUFFER;
        else {
            memcpy(out, tmp, written);
            *len = written;
            rc = LAB_OK;
        }
    }
    gmssl_secure_clear(tmp, sizeof(tmp));
    return rc;
}
