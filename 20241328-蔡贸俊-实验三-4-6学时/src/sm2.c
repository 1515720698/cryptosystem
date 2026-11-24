#include "lab_internal.h"
#include <gmssl/mem.h>
#include <string.h>

_Static_assert(LAB_SM2_SIG_MAX == SM2_MAX_SIGNATURE_SIZE, "signature size mismatch");
_Static_assert(LAB_SM2_PLAIN_MAX == SM2_MAX_PLAINTEXT_SIZE, "plaintext size mismatch");
_Static_assert(LAB_SM2_CIPHER_MAX == SM2_MAX_CIPHERTEXT_SIZE, "ciphertext size mismatch");

static int parse_public(SM2_KEY *key, const uint8_t *der, size_t len)
{
    if (!der || !len || len > LAB_SM2_PUBLIC_MAX) return LAB_ARG;
    return sm2_public_key_info_from_der(key, &der, &len) == 1 && !len
        ? LAB_OK : LAB_ARG;
}

int lab_sm2_sign(const LAB_SESSION *s, unsigned slot, const uint8_t *msg,
                 size_t n, uint8_t *sig, size_t cap, size_t *siglen)
{
    SM2_SIGN_CTX ctx;
    uint8_t tmp[LAB_SM2_SIG_MAX];
    size_t len = 0;
    if (!lab_valid_slot(s, slot) || (!msg && n) || !sig || !siglen) return LAB_ARG;
    *siglen = 0;
    if (!s->sm2[slot].used) return LAB_NO_KEY;
    if (cap < sizeof(tmp)) return LAB_BUFFER;
    int ok = sm2_sign_init(&ctx, &s->sm2[slot].key, SM2_DEFAULT_ID, SM2_DEFAULT_ID_LENGTH) == 1
        && (!n || sm2_sign_update(&ctx, msg, n) == 1)
        && sm2_sign_finish(&ctx, tmp, &len) == 1;
    gmssl_secure_clear(&ctx, sizeof(ctx));
    if (!ok || len > sizeof(tmp)) return LAB_CRYPTO;
    memcpy(sig, tmp, len);
    *siglen = len;
    return LAB_OK;
}

int lab_sm2_verify(const uint8_t *der, size_t derlen, const uint8_t *msg,
                   size_t n, const uint8_t *sig, size_t siglen)
{
    SM2_VERIFY_CTX ctx;
    SM2_KEY key = {0};
    if ((!msg && n) || !sig || !siglen || siglen > LAB_SM2_SIG_MAX) return LAB_ARG;
    if (parse_public(&key, der, derlen) != LAB_OK) return LAB_ARG;
    if (sm2_verify_init(&ctx, &key, SM2_DEFAULT_ID, SM2_DEFAULT_ID_LENGTH) != 1 ||
        (n && sm2_verify_update(&ctx, msg, n) != 1)) return LAB_CRYPTO;
    return sm2_verify_finish(&ctx, sig, siglen) == 1 ? LAB_OK : LAB_VERIFY;
}

int lab_sm2_encrypt(const uint8_t *der, size_t derlen, const uint8_t *in,
                    size_t n, uint8_t *out, size_t cap, size_t *len)
{
    SM2_KEY key = {0};
    uint8_t tmp[LAB_SM2_CIPHER_MAX];
    size_t used = 0;
    if (!in || !n || n > LAB_SM2_PLAIN_MAX || !out || !len) return LAB_ARG;
    *len = 0;
    if (cap < sizeof(tmp)) return LAB_BUFFER;
    if (parse_public(&key, der, derlen) != LAB_OK) return LAB_ARG;
    if (sm2_encrypt(&key, in, n, tmp, &used) != 1 || used > sizeof(tmp)) return LAB_CRYPTO;
    memcpy(out, tmp, used);
    *len = used;
    return LAB_OK;
}

int lab_sm2_decrypt(const LAB_SESSION *s, unsigned slot, const uint8_t *in,
                    size_t n, uint8_t *out, size_t cap, size_t *len)
{
    uint8_t tmp[LAB_SM2_PLAIN_MAX];
    size_t used = 0;
    if (!lab_valid_slot(s, slot) || !in || !n || n > LAB_SM2_CIPHER_MAX ||
        !out || !len) return LAB_ARG;
    *len = 0;
    if (!s->sm2[slot].used) return LAB_NO_KEY;
    int rc = LAB_CRYPTO;
    if (sm2_decrypt(&s->sm2[slot].key, in, n, tmp, &used) == 1 && used <= sizeof(tmp)) {
        if (used > cap) rc = LAB_BUFFER;
        else {
            memcpy(out, tmp, used);
            *len = used;
            rc = LAB_OK;
        }
    }
    gmssl_secure_clear(tmp, sizeof(tmp));
    return rc;
}
